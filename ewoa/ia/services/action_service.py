"""Resolucion y ejecucion de acciones soportadas por el ERP."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from django.contrib.auth.models import AbstractUser
from django.http import FileResponse, HttpResponse
from django.urls import resolve
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory, force_authenticate

from ewoa.ia.errors import (
    IaAccionNoEjecutableError,
    IaAccionNoRegistradaError,
    IaConfiguracionInvalidaError,
)
from ewoa.ia.services.dashboard_context_service import IaDashboardContextService

logger = logging.getLogger(__name__)

_CATALOG_PATH = Path(__file__).resolve().parent.parent / "data" / "report_catalog.yaml"


@lru_cache(maxsize=1)
def _read_catalog_file() -> dict[str, dict[str, Any]]:
    try:
        with _CATALOG_PATH.open(encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict) or not data:
            raise IaConfiguracionInvalidaError(
                motivo="el catálogo de acciones está vacío o no es un objeto JSON",
                field="report_catalog",
            )
        return data
    except FileNotFoundError as exc:
        raise IaConfiguracionInvalidaError(
            motivo=f"no existe report_catalog.yaml en {_CATALOG_PATH}",
            field="report_catalog",
        ) from exc
    except IaConfiguracionInvalidaError:
        raise
    except Exception as exc:
        raise IaConfiguracionInvalidaError(
            motivo=f"no se pudo cargar report_catalog.yaml: {exc}",
            field="report_catalog",
        ) from exc


@dataclass
class IaActionResolution:
    action_name: str
    description: str
    required_params: list[str]
    optional_params: list[str]
    provided_params: dict[str, Any]
    missing_params: list[str]
    execute_when_complete: bool
    endpoint: str = ""
    method: str = "GET"
    handler: str = ""
    category: str = "report"
    continue_with_microservice: bool = False
    requires_user_confirmation: bool = False
    executed: bool = False
    result: dict[str, Any] | None = None
    result_message: str = ""


class IaActionService:
    @staticmethod
    def _load_catalog() -> dict[str, dict[str, Any]]:
        return _read_catalog_file()

    @classmethod
    def clear_catalog_cache(cls) -> None:
        _read_catalog_file.cache_clear()

    @classmethod
    def resolve(
        cls,
        *,
        user: AbstractUser,
        action_name: str,
        params: dict[str, Any] | None = None,
        erp_confirmed: bool = False,
    ) -> IaActionResolution:
        """
        Resuelve y ejecuta una acción del catálogo.

        ``confirmado`` solo se acepta vía ``erp_confirmed=True`` (confirmación
        del usuario en el ERP). Nunca desde el microservicio/Nefer.
        """
        catalog = cls._load_catalog()
        config = catalog.get(action_name)
        if not config:
            raise IaAccionNoRegistradaError(action_name=action_name)

        required_params = list(config.get("required_params") or [])
        optional_params = list(config.get("optional_params") or [])
        allowed_param_keys = set(required_params + optional_params)
        raw_params = dict(params or {})
        # Nefer / callers externos no pueden forzar creación.
        raw_params.pop("confirmado", None)

        provided = {
            key: value
            for key, value in raw_params.items()
            if key in allowed_param_keys and value not in (None, "", [], {})
        }
        for key, value in (config.get("defaults") or {}).items():
            provided.setdefault(key, value)

        requires_user_confirmation = bool(
            config.get("requires_user_confirmation", False)
        )
        if requires_user_confirmation and erp_confirmed:
            provided["confirmado"] = True

        cls._validate_param_options(
            action_name=action_name,
            provided=provided,
            param_options=config.get("param_options") or {},
        )
        missing_params = [
            key
            for key in required_params
            if key not in provided or provided.get(key) in (None, "", [], {})
        ]

        resolution = IaActionResolution(
            action_name=action_name,
            description=str(config.get("description") or action_name),
            required_params=required_params,
            optional_params=optional_params,
            provided_params=provided,
            missing_params=missing_params,
            execute_when_complete=bool(config.get("execute_when_complete", True)),
            endpoint=str(config.get("endpoint") or ""),
            method=str(config.get("method") or "GET").upper(),
            handler=str(config.get("handler") or ""),
            category=str(config.get("category") or "report"),
            continue_with_microservice=bool(
                config.get("continue_with_microservice", False)
            ),
            requires_user_confirmation=requires_user_confirmation,
        )

        if not resolution.endpoint and not resolution.handler:
            raise IaAccionNoEjecutableError(
                motivo=f"la accion '{action_name}' no tiene endpoint ni handler configurado"
            )

        if resolution.missing_params or not resolution.execute_when_complete:
            return resolution

        if resolution.handler:
            result = cls._execute_handler(
                user=user,
                handler=resolution.handler,
                params=resolution.provided_params,
                action_name=resolution.action_name,
            )
        else:
            result = cls._execute_internal_action(
                user=user,
                endpoint=resolution.endpoint,
                method=resolution.method,
                params=resolution.provided_params,
            )
        resolution.executed = True
        resolution.result = result
        resolution.result_message = str(
            result.get("message")
            or result.get("detail")
            or f"Accion '{action_name}' ejecutada correctamente."
        )
        return resolution

    @classmethod
    def _validate_param_options(
        cls,
        *,
        action_name: str,
        provided: dict[str, Any],
        param_options: dict[str, Any],
    ) -> None:
        for key, options in param_options.items():
            if key not in provided:
                continue
            allowed_values = list((options or {}).get("allowed_values") or [])
            if not allowed_values:
                continue

            value = provided[key]
            if isinstance(value, (list, tuple, set)):
                invalid = [item for item in value if item not in allowed_values]
                if invalid:
                    raise IaAccionNoEjecutableError(
                        motivo=(
                            f"la accion '{action_name}' recibio valores no soportados "
                            f"para '{key}': {', '.join(map(str, invalid))}"
                        )
                    )
                continue

            if value not in allowed_values:
                raise IaAccionNoEjecutableError(
                    motivo=(
                        f"la accion '{action_name}' recibio un valor no soportado "
                        f"para '{key}': {value}"
                    )
                )

    @classmethod
    def _execute_handler(
        cls,
        *,
        user: AbstractUser,
        handler: str,
        params: dict[str, Any],
        action_name: str = "",
    ) -> dict[str, Any]:
        if handler == "dashboard_summary":
            return cls._execute_dashboard_summary(params=params)
        if handler == "crear_entidad":
            from ewoa.ia.services.entidad_creacion_service import (
                IaEntidadCreacionService,
            )

            return IaEntidadCreacionService.ejecutar(
                user=user,
                action_name=action_name,
                params=params,
            )
        raise IaAccionNoEjecutableError(
            motivo=f"handler de accion no soportado: {handler}"
        )

    @staticmethod
    def _execute_dashboard_summary(*, params: dict[str, Any]) -> dict[str, Any]:
        indicadores = params.get("indicadores")
        snapshot = IaDashboardContextService.build_snapshot(indicadores=indicadores)
        if snapshot.get("error"):
            raise IaAccionNoEjecutableError(motivo=str(snapshot["error"]))

        requested = IaDashboardContextService.normalize_indicators(indicadores)
        return {
            "message": "Contexto de dashboard obtenido correctamente.",
            "dashboard_snapshot": snapshot,
            "requested_indicators": requested,
            "available_indicators": IaDashboardContextService.available_indicators(),
            "modulo_activo": str(params.get("modulo_activo") or ""),
        }

    @classmethod
    def _execute_internal_action(
        cls,
        *,
        user: AbstractUser,
        endpoint: str,
        method: str,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        factory = APIRequestFactory()
        path = endpoint if endpoint.startswith("/") else f"/{endpoint}"
        method_upper = method.upper()

        if method_upper == "GET":
            query_string = urlencode(params, doseq=True)
            request = factory.get(
                f"{path}?{query_string}" if query_string else path,
                data=params,
            )
        elif method_upper == "POST":
            request = factory.post(path, data=params, format="json")
        else:
            raise IaAccionNoEjecutableError(
                motivo=f"metodo HTTP no soportado: {method_upper}"
            )

        force_authenticate(request, user=user)
        match = resolve(path)
        response = match.func(request, *match.args, **match.kwargs)
        return cls._serialize_response(response, user=user)

    @staticmethod
    def _serialize_response(response: Any, *, user: AbstractUser) -> dict[str, Any]:
        if isinstance(response, Response):
            try:
                response.render()
            except Exception as exc:
                raise IaAccionNoEjecutableError(
                    motivo=f"no se pudo renderizar la respuesta de la acción: {exc}"
                ) from exc
            if response.status_code >= 400:
                detail = response.data if isinstance(response.data, dict) else {}
                raise IaAccionNoEjecutableError(
                    motivo=str(
                        detail.get("message")
                        or detail.get("detail")
                        or detail.get("error")
                        or f"status {response.status_code}"
                    )
                )
            if isinstance(response.data, dict):
                return response.data
            return {"data": response.data}

        if isinstance(response, FileResponse):
            from ewoa.ia.services.pdf_enlace_service import (
                publicar_desde_file_response,
            )

            entrega = publicar_desde_file_response(user=user, response=response)
            return {
                "message": "Reporte generado y entregado.",
                "report_status": "generated_and_delivered",
                "file_response": True,
                "filename": entrega.get("filename"),
                "content_type": entrega.get("content_type"),
                "url_descarga": entrega.get("url_descarga"),
                "url_path": entrega.get("url_path"),
            }

        if isinstance(response, HttpResponse):
            if response.status_code >= 400:
                raise IaAccionNoEjecutableError(
                    motivo=f"la accion respondio con status {response.status_code}"
                )
            return {
                "message": "La accion retorno una respuesta HTTP.",
                "status_code": response.status_code,
                "content_type": response.headers.get("Content-Type"),
            }

        raise IaAccionNoEjecutableError(
            motivo="la accion devolvio un tipo de respuesta no soportado"
        )
