"""Permisos basados en plan activo.

Usan el plan cargado en sesión (login). Inyectan request.plan_validator y levantan
PlanValidationError (403 + is_plan_error) cuando no se cumple la restricción, para que
el front muestre la alerta naranja.
"""

from django.conf import settings
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission

from ewoa.core.exceptions import PlanValidationError
from ewoa.core.services.plan_validator import (
    MODULO_FACTURACION,
    MODULO_NOMINA,
    PlanValidator,
    count_bodegas_for_plan_limit,
    count_users_for_plan_limit,
)


def _on_prem_local_admin(request) -> bool:
    if not getattr(settings, "ERP_SINGLE_TENANT", False):
        return False
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return False
    return bool(user.is_superuser or user.is_staff)


def _plan_error_payload(message, errors=None):
    """
    Payload estándar 403 con is_plan_error para el front.
    """
    if errors is None:
        errors = []
    return {"message": message, "errors": errors, "is_plan_error": True}


def _str_validation_value(value):
    """
    Convierte ErrorDetail / listas de DRF a str.
    """
    if hasattr(value, "string"):
        return str(value)
    if isinstance(value, list) and value:
        first = value[0]
        return str(first)
    return str(value)


def _plan_error_detail_for_message(message: str):
    """
    Código y detalle según el mensaje de PlanValidator.
    """
    msg = (message or "").lower()
    if "no tiene un plan activo" in msg:
        return (
            "PLAN_NO_ACTIVE",
            "Contrate o renueve un plan de suscripción para continuar.",
        )
    if "plan no está activo" in msg:
        return (
            "PLAN_INACTIVE",
            "Renueve su plan o contacte al administrador para activarlo.",
        )
    if "no tiene una empresa asignada" in msg:
        return (
            "PLAN_NO_EMPRESA",
            "Asigne una empresa al usuario o contacte al administrador.",
        )
    return ("PLAN_VALIDATION", "Revise su suscripción o contacte al administrador.")


def _plan_error_from_validation(exc: ValidationError):
    """
    Convierte ValidationError de PlanValidator al payload estándar del front (message,
    errors[], is_plan_error boolean), igual que PLAN_LIMIT_USERS.
    """
    detail = exc.detail
    if isinstance(detail, dict) and "message" in detail:
        message = _str_validation_value(detail["message"])
        errors = detail.get("errors")
        if isinstance(errors, list) and errors:
            normalized_errors = []
            for item in errors:
                if isinstance(item, dict):
                    normalized_errors.append(
                        {
                            "code": item.get("code") or "PLAN_VALIDATION",
                            "message": _str_validation_value(
                                item.get("message", message)
                            ),
                            "field": item.get("field"),
                        }
                    )
            if normalized_errors:
                return _plan_error_payload(message, normalized_errors)
        code, solution = _plan_error_detail_for_message(message)
        return _plan_error_payload(
            message,
            [{"code": code, "message": solution, "field": None}],
        )

    message = "Restricción de plan."
    if isinstance(detail, dict):
        if "detail" in detail:
            message = _str_validation_value(detail["detail"])
        else:
            for value in detail.values():
                message = _str_validation_value(value)
                break
    else:
        message = _str_validation_value(detail)

    code, solution = _plan_error_detail_for_message(message)
    return _plan_error_payload(
        message,
        [{"code": code, "message": solution, "field": None}],
    )


class PlanActivoPermission(BasePermission):
    """Comprueba que el usuario tenga una empresa con plan activo no expirado.

    Si pasa, asigna request.plan_validator para que otros permisos o la vista lo usen.
    Si falla, levanta PlanValidationError (403 + is_plan_error). Debe ir primero en
    permission_classes cuando se combina con otros permisos de plan.
    """

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        if _on_prem_local_admin(request):
            try:
                request.plan_validator = PlanValidator(request)
            except ValidationError:
                pass
            return True
        if not getattr(request.user, "empresa_id", None):
            return False
        try:
            validator = PlanValidator(request)
            request.plan_validator = validator
            return True
        except ValidationError as e:
            raise PlanValidationError(_plan_error_from_validation(e))
        except Exception:
            return False


class NotTrialPermission(BasePermission):
    """Comprueba que el usuario tenga plan activo y que no sea plan de prueba (trial).

    Usa el plan de la sesión (cargado en login).
    """

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        if not getattr(request.user, "empresa_id", None):
            return False
        try:
            validator = PlanValidator(request)
            return not validator.is_trial()
        except Exception:
            return False


class RequirePlanFeaturePermission(BasePermission):
    """Base: exige que el plan tenga la feature indicada (p.

    ej. facturación). Requiere que PlanActivoPermission haya corrido antes
    (request.plan_validator). Subclases definen feature_name.
    """

    feature_name = None

    def has_permission(self, request, view):
        validator = getattr(request, "plan_validator", None)
        if validator is None:
            # PlanActivoPermission no corrió; el validator se arma aquí.
            try:
                validator = PlanValidator(request)
                request.plan_validator = validator
            except ValidationError as e:
                raise PlanValidationError(_plan_error_from_validation(e))
        if not validator.has_feature(self.feature_name):
            raise PlanValidationError(
                _plan_error_payload(
                    "Esta función no está disponible en su plan.",
                    [
                        {
                            "code": "PLAN_TRIAL",
                            "message": "Actualice su plan para usar esta función.",
                            "field": None,
                        }
                    ],
                )
            )
        return validator.has_feature(self.feature_name)


class ImpresionDirectaPlanPermission(RequirePlanFeaturePermission):
    """
    Add-on impresión directa (PrintBridge / PrintNode).
    """

    feature_name = "impresion_directa"

    def has_permission(self, request, view):
        validator = getattr(request, "plan_validator", None)
        if validator is None:
            try:
                validator = PlanValidator(request)
                request.plan_validator = validator
            except ValidationError as e:
                raise PlanValidationError(_plan_error_from_validation(e))
        if not validator.has_feature(self.feature_name):
            raise PlanValidationError(
                _plan_error_payload(
                    "Impresión directa no está activa en su plan.",
                    [
                        {
                            "code": "PLAN_FEATURE_IMPRESION_DIRECTA",
                            "message": (
                                "Contrate el add-on de impresión directa "
                                "en el portal de planes."
                            ),
                            "field": None,
                        }
                    ],
                )
            )
        return validator.has_feature(self.feature_name)


class FacturacionPlanPermission(RequirePlanFeaturePermission):
    """
    Exige plan activo y feature facturación (no trial bloqueado).
    """

    feature_name = "facturacion"

    def has_permission(self, request, view):
        validator = getattr(request, "plan_validator", None)
        if validator is None:
            try:
                validator = PlanValidator(request)
                request.plan_validator = validator
            except ValidationError as e:
                raise PlanValidationError(_plan_error_from_validation(e))
        if not validator.has_feature(self.feature_name):
            raise PlanValidationError(
                _plan_error_payload(
                    (
                        "La facturación electrónica no está disponible "
                        "en el plan de prueba."
                    ),
                    [
                        {
                            "code": "PLAN_TRIAL",
                            "message": (
                                "Actualice su plan para usar "
                                "facturación electrónica."
                            ),
                            "field": None,
                        }
                    ],
                )
            )
        return validator.has_feature(self.feature_name)


class RequireModuloFacturacionPermission(BasePermission):
    """Exige que el plan activo tenga asociado el módulo de Facturación.

    Requiere que PlanActivoPermission haya corrido antes (request.plan_validator).
    """

    def has_permission(self, request, view):
        validator = getattr(request, "plan_validator", None)
        if validator is None:
            try:
                validator = PlanValidator(request)
                request.plan_validator = validator
            except ValidationError as e:
                raise PlanValidationError(_plan_error_from_validation(e))
        if not validator.has_module(MODULO_FACTURACION):
            raise PlanValidationError(
                _plan_error_payload(
                    "Su plan no incluye el módulo de Facturación.",
                    [
                        {
                            "code": "PLAN_MODULE_FACTURACION",
                            "message": (
                                "Actualice su plan para acceder a tipos "
                                "de documento y facturación."
                            ),
                            "field": None,
                        }
                    ],
                )
            )
        return validator.has_module(MODULO_FACTURACION)


class RequireModuloNominaPermission(BasePermission):
    """Exige módulo Nómina en el plan para operaciones de escritura.

    GET/HEAD/OPTIONS (listar/explorar) no requieren el módulo.
    """

    exigir_en_lectura = False

    def has_permission(self, request, view):
        if request.method in ("GET", "HEAD", "OPTIONS") and not self.exigir_en_lectura:
            return True
        validator = getattr(request, "plan_validator", None)
        if validator is None:
            try:
                validator = PlanValidator(request)
                request.plan_validator = validator
            except ValidationError as e:
                raise PlanValidationError(_plan_error_from_validation(e))
        if not validator.has_module(MODULO_NOMINA):
            raise PlanValidationError(
                _plan_error_payload(
                    "Su plan no incluye el módulo de Nómina.",
                    [
                        {
                            "code": "PLAN_MODULE_NOMINA",
                            "message": (
                                "Actualice su plan para crear o "
                                "modificar datos de nómina."
                            ),
                            "field": None,
                        }
                    ],
                )
            )
        return validator.has_module(MODULO_NOMINA)


class RequireModuloNominaDescargaPermission(RequireModuloNominaPermission):
    """
    La descarga exige el módulo aunque el método sea GET.
    """

    exigir_en_lectura = True


def _certificado_sesion_permite_facturacion_electronica(cert: dict | None) -> bool:
    if not cert:
        return False
    if cert.get("activo") is not True:
        return False
    alerta = cert.get("alerta") or {}
    return alerta.get("tipo") != "expirado"


class CertificadoDigitalVigentePermission(BasePermission):
    """Comprueba que la empresa tenga certificado digital vigente (activo y no
    expirado).

    Usa session certificado_digital; si el catálogo va desfasado del tenant, sincroniza
    o acepta certificado vigente en BD empresa.
    """

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        cert = request.session.get("certificado_digital")
        if _certificado_sesion_permite_facturacion_electronica(cert):
            return True

        empresa_id = getattr(request.user, "empresa_id", None)
        if empresa_id:
            from ewoa.core.services.certificado_digital_service import (
                CertificadoDigitalService,
            )

            eid = int(empresa_id)
            if CertificadoDigitalService.sincronizar_catalogo_desde_tenant_si_ausente(
                eid
            ):
                CertificadoDigitalService.refrescar_sesion_certificado_catalogo(
                    request, eid
                )
            elif CertificadoDigitalService.tenant_tiene_certificado_vigente(eid):
                return True
            else:
                CertificadoDigitalService.refrescar_sesion_certificado_catalogo(
                    request, eid
                )
            cert = request.session.get("certificado_digital")
            if _certificado_sesion_permite_facturacion_electronica(cert):
                return True
            if CertificadoDigitalService.tenant_tiene_certificado_vigente(eid):
                return True

        cert = request.session.get("certificado_digital")
        if not cert:
            raise PlanValidationError(
                _plan_error_payload(
                    "No hay certificado digital configurado o está inactivo.",
                    [
                        {
                            "code": "CERTIFICADO_DIGITAL_NO_VIGENTE",
                            "message": (
                                "Configure un certificado digital activo "
                                "para usar facturación electrónica."
                            ),
                            "field": None,
                        }
                    ],
                )
            )
        if cert.get("activo") is not True:
            raise PlanValidationError(
                _plan_error_payload(
                    "El certificado digital está inactivo.",
                    [
                        {
                            "code": "CERTIFICADO_DIGITAL_INACTIVO",
                            "message": (
                                "Active un certificado digital vigente "
                                "para facturación electrónica."
                            ),
                            "field": None,
                        }
                    ],
                )
            )
        alerta = cert.get("alerta") or {}
        if alerta.get("tipo") == "expirado":
            raise PlanValidationError(
                _plan_error_payload(
                    "El certificado digital ha expirado.",
                    [
                        {
                            "code": "CERTIFICADO_DIGITAL_EXPIRADO",
                            "message": (
                                "Renueve el certificado digital para "
                                "continuar con la facturación electrónica."
                            ),
                            "field": None,
                        }
                    ],
                )
            )
        return True


class EmpresaHabilitadaDianPermission(BasePermission):
    """Comprueba que la empresa haya completado la habilitación ante la DIAN.

    Usa como proxy la existencia de al menos una resolución de facturación en la base de
    datos de la empresa. Si no hay resoluciones, levanta PlanValidationError (403 +
    is_plan_error).
    """

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        from ewoa.inventory.models.resoluciones import Resolucion

        if not Resolucion.objects.exists():
            raise PlanValidationError(
                _plan_error_payload(
                    "Tu empresa no ha completado la habilitación ante la DIAN.",
                    [
                        {
                            "code": "HABILITACION_DIAN_INCOMPLETA",
                            "message": (
                                "Completa el proceso de habilitación ante "
                                "la DIAN para enviar documentos electrónicos."
                            ),
                            "field": None,
                        }
                    ],
                )
            )
        return Resolucion.objects.exists()


class RequireCanCreateUserPermission(BasePermission):
    """Exige que el plan permita crear un usuario más (límite cantidad_usuarios).

    Requiere que PlanActivoPermission haya corrido antes (request.plan_validator).
    """

    def has_permission(self, request, view):
        if _on_prem_local_admin(request):
            return True
        validator = getattr(request, "plan_validator", None)
        if validator is None:
            try:
                validator = PlanValidator(request)
                request.plan_validator = validator
            except ValidationError as e:
                raise PlanValidationError(_plan_error_from_validation(e))
        # Activos no eliminados consumen cupo; el resto libera el slot.
        total_users = count_users_for_plan_limit(request.user.empresa_id)
        if not validator.can_create_user(total_users):
            raise PlanValidationError(
                _plan_error_payload(
                    "Ha alcanzado el límite de usuarios de su plan.",
                    [
                        {
                            "code": "PLAN_LIMIT_USERS",
                            "message": (
                                "Actualice su plan para poder crear " "más usuarios."
                            ),
                            "field": None,
                        }
                    ],
                )
            )
        return validator.can_create_user(total_users)


class RequireCanCreateBodegaPermission(BasePermission):
    """Exige cupo disponible para crear bodega (1 base + adicionales contratadas).

    Requiere PlanActivoPermission previo (request.plan_validator).
    """

    def has_permission(self, request, view):
        validator = getattr(request, "plan_validator", None)
        if validator is None:
            try:
                validator = PlanValidator(request)
                request.plan_validator = validator
            except ValidationError as e:
                raise PlanValidationError(_plan_error_from_validation(e))
        total_bodegas = count_bodegas_for_plan_limit()
        if not validator.can_create_bodega(total_bodegas):
            raise PlanValidationError(
                _plan_error_payload(
                    "Ha alcanzado el límite de bodegas de su plan.",
                    [
                        {
                            "code": "PLAN_LIMIT_BODEGAS",
                            "message": (
                                "Compre bodegas adicionales en el portal de planes "
                                "para poder crear más establecimientos."
                            ),
                            "field": None,
                        }
                    ],
                )
            )
        return validator.can_create_bodega(total_bodegas)
