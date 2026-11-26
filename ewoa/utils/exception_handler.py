"""
Exception handler personalizado para Django REST Framework.
Transforma PermissionDenied y NotAuthenticated en el formato estándar de errores.
Captura error de BD de empresa inexistente y devuelve mensaje claro (evita 500).
"""

import logging

from django.db.utils import OperationalError
from rest_framework import status
from rest_framework.exceptions import NotAuthenticated, PermissionDenied
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from ewoa.utils.api_error_sanitizer import (
    build_generic_error_payload,
    is_api_request_path,
    sanitize_api_error_payload,
    should_expose_technical_errors,
)

logger = logging.getLogger(__name__)


def _normalize_plan_detail(detail):
    """Convierte exc.detail a payload estándar del front (message, errors, is_plan_error)."""
    if not isinstance(detail, dict):
        return {
            "message": str(detail),
            "errors": [],
            "is_plan_error": True,
        }
    out = {}
    for k, v in detail.items():
        if hasattr(v, "string"):  # ErrorDetail de DRF
            out[k] = str(v)
        elif isinstance(v, list):
            out[k] = []
            for item in v:
                if isinstance(item, dict):
                    out[k].append(
                        {
                            kk: str(vv) if hasattr(vv, "string") else vv
                            for kk, vv in item.items()
                        }
                    )
                else:
                    out[k].append(str(item) if hasattr(item, "string") else item)
        else:
            out[k] = v

    if "message" not in out and "detail" in out:
        out["message"] = out.pop("detail")

    message = out.get("message") or "Restricción de plan."
    if "errors" not in out or not out["errors"]:
        out["errors"] = [
            {
                "code": out.get("code") or "PLAN_VALIDATION",
                "message": message,
                "field": None,
            }
        ]
    out.pop("code", None)
    out.pop("detail", None)
    out["is_plan_error"] = True
    return out


def exception_handler(exc, context):
    """
    Exception handler personalizado que transforma PermissionDenied y NotAuthenticated
    en el formato estándar de errores. Si la BD de la empresa no existe, devuelve 503
    con mensaje claro en lugar de 500.
    """
    # Errores de plan: 403 con is_plan_error para alerta naranja en el front
    try:
        from ewoa.core.exceptions import PlanValidationError

        if isinstance(exc, PlanValidationError):
            payload = _normalize_plan_detail(exc.detail)
            return Response(payload, status=status.HTTP_403_FORBIDDEN)
    except ImportError:
        pass

    # BD de la empresa no existe: usuario tiene empresa asignada pero la BD no se creó aún
    if isinstance(exc, OperationalError):
        msg = str(exc)
        if "does not exist" in msg and "database" in msg.lower():
            logger.warning("BD de empresa inexistente: %s", msg)
            return Response(
                {
                    "message": "La base de datos de su empresa aún no está disponible.",
                    "errors": [
                        {
                            "code": "COMPANY_DATABASE_NOT_READY",
                            "message": "La base de datos de su empresa no existe o aún no ha sido creada. Contacte al administrador para que active la empresa desde el panel de administración.",
                            "solution": "Solicite al administrador que cree o active la base de datos de la empresa desde el panel de administración.",
                            "field": None,
                        }
                    ],
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

    request = context.get("request")
    api_request = request is not None and is_api_request_path(
        getattr(request, "path", "")
    )

    # Obtener el handler por defecto de DRF
    response = drf_exception_handler(exc, context)

    if response is None:
        if api_request:
            logger.exception(
                "Excepción no manejada en API path=%s",
                getattr(request, "path", ""),
            )
            expose = should_expose_technical_errors(request)
            technical = f"{type(exc).__name__}: {exc}" if exc else None
            return Response(
                build_generic_error_payload(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    technical_error=technical,
                    expose_technical=expose,
                ),
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        return None

    # Si la respuesta ya tiene el formato incorrecto (solo "detail"), transformarlo
    if (
        response.data
        and isinstance(response.data, dict)
        and "detail" in response.data
        and "errors" not in response.data
        and response.status_code == status.HTTP_403_FORBIDDEN
    ):
        # Es un error de permisos con formato antiguo, transformarlo
        error_message = response.data.get(
            "detail", "No tiene permiso para realizar esta acción"
        )
        logger.info(
            f"[exception_handler] Detectado formato antiguo de error de permisos: {error_message}"
        )

        # Detectar si el mensaje menciona "usuarios" para usar el formato específico
        if "usuario" in error_message.lower() or "user" in error_message.lower():
            try:
                from ewoa.users.exceptions import UserPermissionError

                error_instance = UserPermissionError()
                return Response(
                    error_instance.detail, status=error_instance.status_code
                )
            except Exception as e:
                logger.warning(
                    f"[exception_handler] Error al crear UserPermissionError: {e}"
                )

    # Si la respuesta ya tiene el formato incorrecto (solo "detail"), transformarlo
    if (
        response.data
        and isinstance(response.data, dict)
        and "detail" in response.data
        and "errors" not in response.data
        and response.status_code == status.HTTP_403_FORBIDDEN
    ):
        # Es un error de permisos con formato antiguo, transformarlo
        error_message = response.data.get(
            "detail", "No tiene permiso para realizar esta acción"
        )
        logger.info(
            f"[exception_handler] Detectado formato antiguo de error de permisos: {error_message}"
        )

        # Detectar si el mensaje menciona "usuarios" para usar el formato específico
        if "usuario" in error_message.lower() or "user" in error_message.lower():
            try:
                from ewoa.users.exceptions import UserPermissionError

                error_instance = UserPermissionError()
                return Response(
                    error_instance.detail, status=error_instance.status_code
                )
            except Exception as e:
                logger.warning(
                    f"[exception_handler] Error al crear UserPermissionError: {e}"
                )

    # Si es un NotAuthenticated, transformarlo a 401 con mensaje personalizado
    if isinstance(exc, NotAuthenticated):
        response.data = {
            "detail": "Las credenciales de autenticación no se proporcionaron.",
            "code": "NOT_AUTHENTICATED",
            "status": 401,
        }
        response.status_code = status.HTTP_401_UNAUTHORIZED
        return response

    # Si es un PermissionDenied, transformarlo al formato estándar
    if isinstance(exc, PermissionDenied):
        view = context.get("view")

        logger.info(
            f"[exception_handler] PermissionDenied capturado, view: {view}, "
            f"view class: {view.__class__.__name__ if view else None}"
        )

        logger.info(
            f"[exception_handler] PermissionDenied capturado, view: {view}, "
            f"view class: {view.__class__.__name__ if view else None}"
        )

        # Intentar obtener el error personalizado del viewset
        permission_error_class = None
        if view and hasattr(view, "permission_error_class"):
            permission_error_class = view.permission_error_class
            logger.info(
                f"[exception_handler] permission_error_class desde viewset: {permission_error_class}"
            )
        elif view:
            # Intentar obtener el modelo desde el queryset
            try:
                # Primero intentar obtener el queryset como atributo de clase
                queryset = getattr(view, "queryset", None)
                # Si no existe como atributo, intentar obtenerlo del método get_queryset
                if queryset is None and hasattr(view, "get_queryset"):
                    try:
                        queryset = view.get_queryset()
                    except Exception:
                        pass
                # Si aún no tenemos queryset, intentar obtenerlo del serializer
                if queryset is None and hasattr(view, "get_serializer_class"):
                    try:
                        serializer_class = view.get_serializer_class()
                        logger.info(
                            f"[exception_handler] Serializer class: {serializer_class}"
                        )
                        if hasattr(serializer_class, "Meta") and hasattr(
                            serializer_class.Meta, "model"
                        ):
                            model = serializer_class.Meta.model
                            model_name = model.__name__
                            logger.info(
                                f"[exception_handler] Modelo detectado desde serializer: {model_name}"
                            )
                            # Mapeo de modelos a sus clases de error de permisos
                            error_mapping = {
                                "User": "ewoa.users.exceptions.UserPermissionError",
                                "UnidadDeMedida": "ewoa.core.errors.errores_unidad_medida.UnidadMedidaPermissionError",
                                "TipoTercero": "ewoa.common.errors.errores_tipo_tercero.TipoTerceroPermissionError",
                                "Tercero": "ewoa.common.errors.errores_tercero.TerceroPermissionError",
                                "Vendedor": "ewoa.common.errors.errores_vendedor.VendedorPermissionError",
                                "Pais": "ewoa.common.errors.errores_pais.PaisPermissionError",
                                "Region": "ewoa.common.errors.errores_region.RegionPermissionError",
                                "Ciudad": "ewoa.common.errors.errores_ciudad.CiudadPermissionError",
                                "Periodo": "ewoa.common.errors.errores_periodo.PeriodoPermissionError",
                                "TipoDeIdentificacion": "ewoa.common.errors.errores_tipo_identificacion.TipoIdentificacionPermissionError",
                                "Regimen": "ewoa.common.errors.errores_regimen_fiscal.RegimenFiscalPermissionError",
                                "CentroDeCosto": "ewoa.common.errors.errores_centro_costo.CentroCostoPermissionError",
                                "ActividadEconomica": "ewoa.common.errors.errores_actividad_economica.ActividadEconomicaPermissionError",
                                "Producto": "ewoa.inventory.errors.errores_producto.ProductoPermissionError",
                                "Documento": "ewoa.inventory.errors.errores_documento.DocumentoPermissionError",
                                "FormaDePago": "ewoa.inventory.errors.errores_forma_pago.FormaPagoPermissionError",
                                "Resolucion": "ewoa.inventory.errors.errores_resoluciones.ResolucionesPermissionError",
                                "TipoDeInventario": "ewoa.inventory.errors.errores_tipo_inventario.TipoInventarioPermissionError",
                                "Subgrupo": "ewoa.inventory.errors.errores_subgrupo.SubgrupoPermissionError",
                                "Grupo": "ewoa.inventory.errors.errores_grupo.GrupoPermissionError",
                                "TipoDocumento": "ewoa.inventory.errors.errores_tipo_documento.TipoDocumentoPermissionError",
                                "DianTarifaIva": "ewoa.inventory.errors.errores_tarifa_iva.TasaImpuestoPermissionError",
                                "DianTarifaInc": "ewoa.inventory.errors.errores_tarifa_inc.TarifaIncPermissionError",
                                "DianIbuaTarifa": "ewoa.inventory.errors.errores_ibua.IbuaPermissionError",
                                "Bodega": "ewoa.inventory.errors.errores_bodega.BodegaPermissionError",
                                "PlanDeCuentas": "ewoa.contabilidad.errors.errores_contabilidad.PlanDeCuentasPermissionError",
                                "TipoComprobante": "ewoa.contabilidad.errors.errores_tipo_comprobante.TipoComprobantePermissionError",
                                "TipoComprobanteConsecutivo": "ewoa.contabilidad.errors.errores_tipo_comprobante_consecutivo.TipoComprobanteConsecutivoPermissionError",
                                "DocumentoCt": "ewoa.contabilidad.errors.errores_documento_ct.DocumentoCtPermissionError",
                                "CuentaBaseRetencion": "ewoa.contabilidad.errors.errores_cuenta_base_retencion.CuentaBaseRetencionPermissionError",
                            }

                            error_class_path = error_mapping.get(model_name)
                            if error_class_path:
                                try:
                                    module_path, class_name = error_class_path.rsplit(
                                        ".", 1
                                    )
                                    module = __import__(
                                        module_path, fromlist=[class_name]
                                    )
                                    permission_error_class = getattr(module, class_name)
                                    logger.info(
                                        f"[exception_handler] Clase de error encontrada: {permission_error_class}"
                                    )
                                except (ImportError, AttributeError) as e:
                                    logger.warning(
                                        f"[exception_handler] Error al importar clase: {e}"
                                    )
                    except Exception as e:
                        logger.warning(
                            f"[exception_handler] Error al obtener serializer: {e}"
                        )
                # Si tenemos queryset, obtener el modelo
                if queryset is not None:
                    model = queryset.model
                    model_name = model.__name__
                    logger.info(
                        f"[exception_handler] Modelo detectado desde queryset: {model_name}"
                    )

                    # Mapeo de modelos a sus clases de error de permisos
                    error_mapping = {
                        "User": "ewoa.users.exceptions.UserPermissionError",
                        "UnidadDeMedida": "ewoa.core.errors.errores_unidad_medida.UnidadMedidaPermissionError",
                        "TipoTercero": "ewoa.common.errors.errores_tipo_tercero.TipoTerceroPermissionError",
                        "Tercero": "ewoa.common.errors.errores_tercero.TerceroPermissionError",
                        "Vendedor": "ewoa.common.errors.errores_vendedor.VendedorPermissionError",
                        "Pais": "ewoa.common.errors.errores_pais.PaisPermissionError",
                        "Region": "ewoa.common.errors.errores_region.RegionPermissionError",
                        "Ciudad": "ewoa.common.errors.errores_ciudad.CiudadPermissionError",
                        "Periodo": "ewoa.common.errors.errores_periodo.PeriodoPermissionError",
                        "TipoDeIdentificacion": "ewoa.common.errors.errores_tipo_identificacion.TipoIdentificacionPermissionError",
                        "Regimen": "ewoa.common.errors.errores_regimen_fiscal.RegimenFiscalPermissionError",
                        "CentroDeCosto": "ewoa.common.errors.errores_centro_costo.CentroCostoPermissionError",
                        "ActividadEconomica": "ewoa.common.errors.errores_actividad_economica.ActividadEconomicaPermissionError",
                        "Producto": "ewoa.inventory.errors.errores_producto.ProductoPermissionError",
                        "Documento": "ewoa.inventory.errors.errores_documento.DocumentoPermissionError",
                        "FormaDePago": "ewoa.inventory.errors.errores_forma_pago.FormaPagoPermissionError",
                        "Resolucion": "ewoa.inventory.errors.errores_resoluciones.ResolucionesPermissionError",
                        "TipoDeInventario": "ewoa.inventory.errors.errores_tipo_inventario.TipoInventarioPermissionError",
                        "Subgrupo": "ewoa.inventory.errors.errores_subgrupo.SubgrupoPermissionError",
                        "Grupo": "ewoa.inventory.errors.errores_grupo.GrupoPermissionError",
                        "TipoDocumento": "ewoa.inventory.errors.errores_tipo_documento.TipoDocumentoPermissionError",
                        "DianTarifaIva": "ewoa.inventory.errors.errores_tarifa_iva.TasaImpuestoPermissionError",
                        "DianTarifaInc": "ewoa.inventory.errors.errores_tarifa_inc.TarifaIncPermissionError",
                        "DianIbuaTarifa": "ewoa.inventory.errors.errores_ibua.IbuaPermissionError",
                        "Bodega": "ewoa.inventory.errors.errores_bodega.BodegaPermissionError",
                        "PlanDeCuentas": "ewoa.contabilidad.errors.errores_contabilidad.PlanDeCuentasPermissionError",
                        "TipoComprobante": "ewoa.contabilidad.errors.errores_tipo_comprobante.TipoComprobantePermissionError",
                        "TipoComprobanteConsecutivo": "ewoa.contabilidad.errors.errores_tipo_comprobante_consecutivo.TipoComprobanteConsecutivoPermissionError",
                        "DocumentoCt": "ewoa.contabilidad.errors.errores_documento_ct.DocumentoCtPermissionError",
                        "CuentaBaseRetencion": "ewoa.contabilidad.errors.errores_cuenta_base_retencion.CuentaBaseRetencionPermissionError",
                    }

                    error_class_path = error_mapping.get(model_name)
                    if error_class_path:
                        try:
                            module_path, class_name = error_class_path.rsplit(".", 1)
                            module = __import__(module_path, fromlist=[class_name])
                            permission_error_class = getattr(module, class_name)
                            logger.info(
                                f"[exception_handler] Clase de error encontrada desde queryset: {permission_error_class}"
                            )
                        except (ImportError, AttributeError) as e:
                            logger.warning(
                                f"[exception_handler] Error al importar clase desde queryset: {e}"
                            )
            except (AttributeError, TypeError, Exception) as e:
                logger.warning(f"[exception_handler] Error al obtener modelo: {e}")

        # Si encontramos una clase de error personalizada, usarla
        if permission_error_class:
            try:
                error_instance = permission_error_class()
                return Response(
                    error_instance.detail, status=error_instance.status_code
                )
            except Exception:
                pass

        # Si no hay error personalizado, usar formato estándar genérico
        from ewoa.utils.permission_messages import format_missing_permissions_message

        error_message = "No tiene permiso para realizar esta acción"
        if hasattr(exc, "detail"):
            if isinstance(exc.detail, dict):
                missing = exc.detail.get("missing_permissions")
                if missing:
                    error_message = format_missing_permissions_message(missing)
                else:
                    error_message = exc.detail.get("error", error_message)
                    # También buscar en "message" o "detail" directamente
                    error_message = exc.detail.get(
                        "message", exc.detail.get("detail", error_message)
                    )
                    # Mensaje legado: "Permisos insuficientes ['app.codename']"
                    if (
                        "Permisos insuficientes" in error_message
                        and "[" in error_message
                    ):
                        import ast
                        import re

                        match = re.search(r"\[(.*)\]", error_message)
                        if match:
                            try:
                                parsed = ast.literal_eval(f"[{match.group(1)}]")
                                if isinstance(parsed, list) and parsed:
                                    error_message = format_missing_permissions_message(
                                        parsed
                                    )
                            except (SyntaxError, ValueError):
                                pass
            else:
                error_message = str(exc.detail)

        # Detectar si el mensaje menciona "usuarios" para usar el formato específico
        if "usuario" in error_message.lower() or "user" in error_message.lower():
            try:
                from ewoa.users.exceptions import UserPermissionError

                error_instance = UserPermissionError()
                return Response(
                    error_instance.detail, status=error_instance.status_code
                )
            except Exception:
                pass

        response.data = {
            "message": "No tiene permiso para realizar esta acción",
            "errors": [
                {
                    "code": "PERMISSION_DENIED",
                    "message": error_message,
                    "solution": "Solicite al administrador del sistema que le asigne el permiso indicado.",
                    "field": "permiso",
                }
            ],
        }
        response.status_code = status.HTTP_403_FORBIDDEN

    if (
        api_request
        and response.data is not None
        and isinstance(response.data, dict)
        and response.status_code >= 400
    ):
        response.data = sanitize_api_error_payload(
            response.data,
            status_code=response.status_code,
            expose_technical=should_expose_technical_errors(request),
        )

    return response
