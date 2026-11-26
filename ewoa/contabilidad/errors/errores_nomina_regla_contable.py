"""
Errores API — reglas contables de nómina.
"""

from django.utils.translation import gettext_lazy as _
from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError

_PERM = {
    "consultar": _("consultar reglas de contabilización de nómina"),
    "registrar": _("configurar reglas de contabilización de nómina"),
    "contabilizar": _("contabilizar nóminas"),
}


class NominaReglaContablePermissionError(ContabilidadError):
    def __init__(self, action: str = "consultar") -> None:
        texto = _PERM.get(action, _("realizar esta operación"))
        super().__init__(
            code="NOMCTB_001",
            message=_("No tiene permiso para %(accion)s.") % {"accion": texto},
            solution=_(
                "Solicite permisos en Contabilidad → Nómina o contacte al "
                "administrador del tenant."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class NominaReglaContableNoEncontradaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="NOMCTB_002",
            message=_("Regla de contabilización de nómina no encontrada."),
            solution=_("Actualice la lista y vuelva a intentar."),
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class NominaReglaContableDuplicadaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="NOMCTB_004",
            message=_(
                "Ya existe una regla para ese centro de costo, bloque, "
                "concepto y tipo."
            ),
            solution=_("Edite la regla existente o use otro centro de costo."),
            field="centro_costo",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class NominaReglaContableDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str) -> None:
        super().__init__(
            code="NOMCTB_003",
            message=_("Falta el campo obligatorio «%(campo)s».") % {"campo": field},
            solution=_("Complete el campo e intente de nuevo."),
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class NominaContabilizarEstadoError(ContabilidadError):
    def __init__(self, message: str) -> None:
        super().__init__(
            code="NOMCTB_010",
            message=message,
            solution=_(
                "Solo puede contabilizar nóminas en estado liquidada y sin "
                "contabilizar, con parametrización completa."
            ),
            field="encabezado_id",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class NominaContabilizarFechaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="NOMCTB_013",
            message=_("Falta fecha contable para la nómina."),
            solution=_("Indique una fecha contable válida (AAAA-MM-DD)."),
            field="fecha_contable",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class NominaContabilizarEntradaInvalidaError(ContabilidadError):
    def __init__(self, field: str, message: str) -> None:
        super().__init__(
            code="NOMCTB_014",
            message=message,
            solution=_("Revise los datos enviados e intente de nuevo."),
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class NominaContabilizarPendienteError(ContabilidadError):
    def __init__(self, *, pendientes: int) -> None:
        super().__init__(
            code="NOMCTB_011",
            message=_(
                "Hay %(n)s combinaciones concepto × centro de costo sin "
                "parametrizar."
            )
            % {"n": pendientes},
            solution=_(
                "Complete las reglas en Contabilización de nómina y vuelva "
                "a contabilizar."
            ),
            field="parametrizacion",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


_MSG_NOMCTB_011 = _("Parametrización incompleta para contabilizar la nómina.")
_MSG_NOMCTB_012 = _("El asiento de nómina no cuadra; revise contrapartidas.")
_MSG_NOMCTB_013 = _("Falta fecha contable para la nómina.")
_MSG_NOMCTB_020 = _(
    "No hay tipo de comprobante contable activo para el bloque «%(bloque)s»."
)
_MSG_NOMCTB_021 = _("No hay bodega activa con prefijo para numerar comprobantes.")


def mensaje_nomina_contabilizar_cola(code: str, **kwargs: object) -> str:
    """
    Texto traducible para errores del consumidor/cola (NOMCTB_01x/02x).
    """
    tabla = {
        "NOMCTB_011": _MSG_NOMCTB_011,
        "NOMCTB_012": _MSG_NOMCTB_012,
        "NOMCTB_013": _MSG_NOMCTB_013,
        "NOMCTB_020": _MSG_NOMCTB_020,
        "NOMCTB_021": _MSG_NOMCTB_021,
    }
    msg = tabla.get(code)
    if msg is None:
        return code
    if kwargs:
        return str(msg % kwargs)
    return str(msg)
