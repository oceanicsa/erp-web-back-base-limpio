"""Servicio genérico para eliminación masiva por IDs en una sola petición HTTP.

Evita N llamadas DELETE concurrentes que saturan conexiones al tenant y pueden marcar el
esquema como muerto en Redis.
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, List, Optional, Set, Type, cast

from django.contrib.auth.models import AbstractUser
from rest_framework.request import Request

from ewoa.audit.utils import create_log_manual

logger = logging.getLogger(__name__)

DeleteOneHandler = Callable[..., Any]


class DeleteManyService:
    """
    Eliminación masiva reutilizable para servicios con delete individual.
    """

    EXCLUDED_METHODS = frozenset({"delete_all", "delete_many"})

    @staticmethod
    def parse_ids(request: Request) -> List[int]:
        raw_ids = request.data.get("ids")
        if raw_ids is None:
            raw_ids = request.data.get("id_list", [])

        if not isinstance(raw_ids, (list, tuple)):
            raise ValueError("El campo 'ids' debe ser una lista de enteros.")

        parsed: List[int] = []
        seen: Set[int] = set()
        for raw_id in raw_ids:
            try:
                item_id = int(raw_id)
            except (TypeError, ValueError):
                continue
            if item_id <= 0 or item_id in seen:
                continue
            seen.add(item_id)
            parsed.append(item_id)

        if not parsed:
            raise ValueError("Debe enviar al menos un id válido en 'ids'.")

        return parsed

    @staticmethod
    def resolve_delete_one_method(service_class: Type) -> DeleteOneHandler:
        explicit = getattr(service_class, "bulk_delete_method", None)
        if explicit:
            handler = getattr(service_class, explicit, None)
            if callable(handler):
                return handler

        candidates: List[str] = []
        for name in dir(service_class):
            if name in DeleteManyService.EXCLUDED_METHODS:
                continue
            is_delete = name == "delete" or name.startswith("delete_")
            # Servicios en español (nómina, etc.) usan eliminar / eliminar_*.
            is_eliminar = name == "eliminar" or name.startswith("eliminar_")
            if not is_delete and not is_eliminar:
                continue
            if callable(getattr(service_class, name)):
                candidates.append(name)

        candidates = sorted(set(candidates))
        if len(candidates) == 1:
            return getattr(service_class, candidates[0])

        if not candidates:
            raise AttributeError(
                f"El servicio {service_class.__name__} no expone un método "
                f"delete/delete_* ni eliminar/eliminar_* para eliminación masiva. "
                f"Defina bulk_delete_method o delete_many()."
            )

        raise AttributeError(
            f"El servicio {service_class.__name__} tiene varios métodos de borrado "
            f"({', '.join(candidates)}). Defina bulk_delete_method o "
            f"implemente delete_many()."
        )

    @staticmethod
    def _coerce_text(value: Any) -> str:
        if value is None:
            return ""
        # DRF ErrorDetail u objetos con .string
        string_attr = getattr(value, "string", None)
        if isinstance(string_attr, str):
            return string_attr
        return str(value).strip()

    @staticmethod
    def _normalize_failure_detail(exc: Exception) -> Dict[str, Any]:
        """
        Convierte excepciones de negocio (NominaError, ProductoError, etc.) a envelope
        {message, errors[]} seguro para el sanitizador de API (dependencias / FK).
        """
        detail = getattr(exc, "detail", None)

        if isinstance(detail, dict):
            raw_errors = detail.get("errors")
            if isinstance(raw_errors, list) and raw_errors:
                normalized_errors: List[Dict[str, Any]] = []
                for item in raw_errors:
                    if isinstance(item, dict):
                        field = item.get("field")
                        if field is not None and not isinstance(field, str):
                            field = DeleteManyService._coerce_text(field) or None
                        normalized_errors.append(
                            {
                                "code": DeleteManyService._coerce_text(
                                    item.get("code") or "NOM_000"
                                )
                                or "NOM_000",
                                "message": DeleteManyService._coerce_text(
                                    item.get("message") or detail.get("message")
                                )
                                or "No se pudo eliminar el registro",
                                "solution": DeleteManyService._coerce_text(
                                    item.get("solution")
                                    or "Revise e intente nuevamente"
                                ),
                                "field": field,
                            }
                        )
                    else:
                        text = DeleteManyService._coerce_text(item)
                        normalized_errors.append(
                            {
                                "code": "NOM_000",
                                "message": text or "No se pudo eliminar el registro",
                                "solution": "Revise e intente nuevamente",
                                "field": None,
                            }
                        )
                message = (
                    DeleteManyService._coerce_text(detail.get("message"))
                    or normalized_errors[0]["message"]
                )
                # Mensaje principal: el de negocio del ítem (p. ej. "ya fue utilizado")
                if normalized_errors[0]["message"]:
                    message = normalized_errors[0]["message"]
                return {"message": message, "errors": normalized_errors}

        message = DeleteManyService._coerce_text(detail if detail is not None else exc)
        if not message or "ErrorDetail" in message:
            message = "No se pudieron eliminar los registros seleccionados"

        return {
            "message": message,
            "errors": [
                {
                    "code": "NOM_000",
                    "message": message,
                    "solution": "Revise las dependencias e intente nuevamente",
                    "field": None,
                }
            ],
        }

    @staticmethod
    def normalize_errors_for_payload(detail: Any) -> List[Dict[str, Any]]:
        """
        Convierte exc.detail del servicio (envelope anidado) al array errors[] que
        espera el API y el sanitizador de respuestas.
        """
        if detail is None:
            return []
        if isinstance(detail, list):
            return [item for item in detail if isinstance(item, dict)]
        if not isinstance(detail, dict):
            return []

        nested = detail.get("errors")
        if isinstance(nested, list):
            return [item for item in nested if isinstance(item, dict)]

        if detail.get("message") or detail.get("code"):
            return [cast(Dict[str, Any], detail)]

        return []

    @staticmethod
    def _invoke_delete_one(
        delete_one: DeleteOneHandler,
        user: AbstractUser,
        record_id: int,
        request: Optional[Request],
    ) -> Any:
        try:
            return delete_one(user, record_id, request)
        except TypeError:
            return delete_one(user, record_id)

    @staticmethod
    def delete_many_for_service(
        request: Request,
        service_class: Type,
        *,
        model_name_plural: Optional[str] = None,
    ) -> Dict[str, Any]:
        ids = DeleteManyService.parse_ids(request)
        delete_one = DeleteManyService.resolve_delete_one_method(service_class)

        if hasattr(service_class, "validate_permissions"):
            service_class.validate_permissions(request.user, "delete")

        eliminados = 0
        no_eliminados = 0
        ids_no_eliminados: List[int] = []
        first_business_error: Optional[Dict[str, Any]] = None
        failure_status_code = 400

        for record_id in ids:
            try:
                DeleteManyService._invoke_delete_one(
                    delete_one,
                    request.user,
                    record_id,
                    request,
                )
                eliminados += 1
            except Exception as exc:
                no_eliminados += 1
                ids_no_eliminados.append(record_id)
                if first_business_error is None:
                    first_business_error = DeleteManyService._normalize_failure_detail(
                        exc
                    )
                    status_from_exc = getattr(exc, "status_code", None)
                    if isinstance(status_from_exc, int) and status_from_exc >= 400:
                        failure_status_code = status_from_exc
                logger.info(
                    "No se eliminó id=%s con %s: %s",
                    record_id,
                    service_class.__name__,
                    exc,
                )

        label = model_name_plural or getattr(
            service_class, "bulk_delete_model_name_plural", "registros"
        )

        create_log_manual(
            request=request,
            action_description=f"Eliminación masiva de {label}",
            additional_data={
                "tipo_accion": f"eliminacion_masiva_{label}",
                "user_id": request.user.id,
                "username": request.user.username,
                "eliminados": eliminados,
                "no_eliminados": no_eliminados,
                "ids_solicitados": ids,
                "ids_no_eliminados": ids_no_eliminados,
            },
        )

        bulk_data = {
            "eliminados": eliminados,
            "no_eliminados": no_eliminados,
            "ids_no_eliminados": ids_no_eliminados,
        }

        payload: Dict[str, Any] = {
            "message": f"{label.capitalize()} procesados en eliminación masiva",
            "data": bulk_data,
        }

        client_errors = DeleteManyService.normalize_errors_for_payload(
            first_business_error
        )
        if client_errors:
            first_msg = client_errors[0].get("message")
            if isinstance(first_msg, str) and first_msg.strip():
                payload["message"] = first_msg

        if eliminados == 0 and no_eliminados > 0:
            default_fail_msg = "No se pudieron eliminar los registros seleccionados"
            business = first_business_error or {
                "message": default_fail_msg,
                "errors": [
                    {
                        "code": "NOM_000",
                        "message": default_fail_msg,
                        "solution": "Revise las dependencias e intente nuevamente",
                        "field": None,
                    }
                ],
            }
            errors_out = DeleteManyService.normalize_errors_for_payload(business)
            if not errors_out:
                errors_out = business.get("errors") or []
            fail_message = business["message"]
            if errors_out:
                err_msg = errors_out[0].get("message")
                if isinstance(err_msg, str) and err_msg.strip():
                    fail_message = err_msg
            raise DeleteManyFailedError(
                {
                    "message": fail_message,
                    "errors": errors_out,
                    "data": bulk_data,
                },
                status_code=failure_status_code,
            )

        if no_eliminados > 0:
            if client_errors:
                payload["partial_errors"] = client_errors
            elif first_business_error is not None:
                payload["partial_errors"] = first_business_error

        return payload


class DeleteManyFailedError(Exception):
    """
    Ningún registro pudo eliminarse en la operación masiva.
    """

    def __init__(self, payload: Dict[str, Any], status_code: int = 400):
        self.payload = payload
        self.detail = payload
        self.status_code = status_code
        super().__init__(payload.get("message", "Error en eliminación masiva"))
