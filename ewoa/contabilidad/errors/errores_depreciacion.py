"""Errores API — depreciaciones (tenant).

Códigos DEP_xxx con mensajes orientados al usuario final (sin jerga técnica).
"""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class DepreciacionPermissionError(ContabilidadError):
    """DEP_001 — Sin permiso para la operación solicitada."""

    def __init__(self, action: str = "consultar") -> None:
        super().__init__(
            code="DEP_001",
            message="No tiene permiso.",
            solution="Solicite al administrador el permiso correspondiente.",
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class DepreciacionDatoRequeridoError(ContabilidadError):
    """DEP_002 — Falta un campo obligatorio en el request."""

    def __init__(self, field: str) -> None:
        super().__init__(
            code="DEP_002",
            message=f"El campo {field.replace('_', ' ')} es obligatorio.",
            solution="Complete los datos obligatorios.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class DepreciacionDatosInvalidosError(ContabilidadError):
    """DEP_003 — Valor o regla de negocio incumplida."""

    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(
            code="DEP_003",
            message=message,
            solution="Revise los valores ingresados.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class DepreciacionNoEncontradaError(ContabilidadError):
    """DEP_004 — Registro referenciado no existe."""

    def __init__(self, entidad: str = "registro") -> None:
        super().__init__(
            code="DEP_004",
            message=f"{entidad.capitalize()} no existe.",
            solution="Verifique el identificador.",
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class DepreciacionPeriodoDuplicadoError(ContabilidadError):
    """DEP_005 — Ya hay depreciación guardada para activo + año + mes."""

    def __init__(self) -> None:
        super().__init__(
            code="DEP_005",
            message="Ya existe depreciación guardada para este periodo.",
            solution="Consulte el histórico o seleccione otro periodo.",
            field="periodo",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class DepreciacionActivoFinalizadoError(ContabilidadError):
    """DEP_006 — Activo con depreciación completa; no admite más cuotas."""

    def __init__(self) -> None:
        super().__init__(
            code="DEP_006",
            message="El activo fijo ya está finalizado.",
            solution="No se puede depreciar un activo finalizado.",
            field="activo_fijo",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class DepreciacionMesCierreError(ContabilidadError):
    """DEP_007 — Mes 13 es cierre contable; no se deprecia ahí."""

    def __init__(self) -> None:
        super().__init__(
            code="DEP_007",
            message="No se permite depreciar en el mes de cierre contable.",
            solution="Seleccione un mes entre 1 y 12.",
            field="mes",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class DepreciacionPeriodoNoExisteError(ContabilidadError):
    """DEP_008 — El año/mes contable no está creado en la empresa."""

    def __init__(self) -> None:
        super().__init__(
            code="DEP_008",
            message="El periodo contable no existe.",
            solution="Cree o habilite el periodo antes de contabilizar.",
            field="periodo",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class DepreciacionPeriodoCerradoError(ContabilidadError):
    """DEP_009 — Periodo contable cerrado; no admite movimientos."""

    def __init__(self) -> None:
        super().__init__(
            code="DEP_009",
            message="El periodo contable está cerrado.",
            solution="Abra el periodo o elija otro mes para contabilizar.",
            field="periodo",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class DepreciacionDocumentoPermissionError(ContabilidadError):
    """DEP_010 — Usuario sin permiso para crear/cerrar documentos contables."""

    def __init__(self) -> None:
        super().__init__(
            code="DEP_010",
            message="No tiene permiso para registrar el asiento contable.",
            solution="Solicite permiso para crear y cerrar documentos contables.",
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class DepreciacionTipoComprobanteError(ContabilidadError):
    """DEP_011 — Falta tipo comprobante DP (Depreciación) en la empresa."""

    def __init__(self) -> None:
        super().__init__(
            code="DEP_011",
            message="No está configurado el tipo de comprobante de depreciación.",
            solution="Configure el comprobante DP (clase Depreciación) en tipos de comprobante.",
            field="tipo_comprobante",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class DepreciacionSinPeriodosPendientesError(ContabilidadError):
    """DEP_012 — No hay cuotas guardadas pendientes de contabilizar."""

    def __init__(self) -> None:
        super().__init__(
            code="DEP_012",
            message="No hay depreciaciones guardadas pendientes de contabilizar.",
            solution="Guarde la depreciación del mes antes de contabilizar.",
            field="periodo",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class DepreciacionSinCompraError(ContabilidadError):
    """DEP_013 — El maestro AF no tiene compra registrada."""

    def __init__(self) -> None:
        super().__init__(
            code="DEP_013",
            message="El activo fijo no tiene una compra registrada.",
            solution="Registre la compra del activo en factura de compra antes de depreciarlo.",
            field="activo_fijo_id",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class DepreciacionConfigVigenteError(ContabilidadError):
    """DEP_015 — El maestro AF ya tiene configuración de depreciación activa."""

    def __init__(self) -> None:
        super().__init__(
            code="DEP_015",
            message=(
                "Este activo fijo ya tiene una configuración de depreciación vigente."
            ),
            solution=(
                "Edite la configuración existente o seleccione otro activo fijo."
            ),
            field="activo_fijo_id",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class DepreciacionCentroCostoRequeridoError(ContabilidadError):
    """DEP_014 — La cuenta exige centro de costo y la bodega de compra no lo tiene."""

    def __init__(self) -> None:
        super().__init__(
            code="DEP_014",
            message=(
                "La cuenta contable exige centro de costo y no se pudo "
                "obtener desde la bodega de la compra del activo."
            ),
            solution=(
                "Asocie un centro de costo a la bodega usada en la compra "
                "del activo fijo."
            ),
            field="centro_costo",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
