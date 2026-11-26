"""Errores API — definición de cierres contables."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError

_CAMPO_ETIQUETA = {
    "descripcion": "descripción",
    "cuenta_contable_cierre": "cuenta contable de cierre",
    "cuentas_contables_cerrar": "cuentas contables a cerrar",
    "tercero_cierre": "tercero de cierre",
    "centro_costo_cierre": "centro de costo de cierre",
    "tipo_comprobante_cierre": "tipo de comprobante de cierre",
    "anio": "año",
    "cierre_contable": "cierre contable",
}


class CierreContablePermissionError(ContabilidadError):
    def __init__(self, action: str = "adicionar") -> None:
        super().__init__(
            code="CIECON_001",
            message=f"No tiene permiso para {action} cierres contables.",
            solution=(
                "Solicite al administrador el permiso correspondiente "
                "en Definir Cierre Contable."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class CierreContableExistenteError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CIECON_002",
            message="Cierre contable existente.",
            solution="Use una descripción que no esté registrada en otro cierre contable.",
            field="descripcion",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class CierreContableNoEncontradoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CIECON_003",
            message="Cierre contable no existe.",
            solution="Verifique el identificador e intente nuevamente.",
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class CierreContableDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str = "descripcion") -> None:
        label = _CAMPO_ETIQUETA.get(field, field.replace("_", " "))
        super().__init__(
            code="CIECON_004",
            message=f"El campo {label} es obligatorio.",
            solution="Complete los datos obligatorios para poder guardar el cierre contable.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class CierreContableDatosInvalidosError(ContabilidadError):
    def __init__(self, message: str, field: str = "descripcion") -> None:
        super().__init__(
            code="CIECON_006",
            message=message,
            solution="Corrija los datos y vuelva a intentar.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class CierreContableGeneracionYaCompletadaError(ContabilidadError):
    def __init__(self, anio: int | None = None) -> None:
        detalle_anio = f" para el año {anio}" if anio is not None else ""
        super().__init__(
            code="CIECON_005",
            message=f"Ya existe una generación completada de cierre contable{detalle_anio}.",
            solution=(
                "Verifique el documento de cierre generado. "
                "No se permite generar el mismo cierre dos veces."
            ),
            field="anio",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class CierreContableGeneracionEnCursoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CIECON_007",
            message="Ya existe una generación de cierre contable en curso.",
            solution="Espere a que finalice la tarea actual o consulte su estado.",
            field="anio",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class CierreContableEnUsoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CIECON_008",
            message="Cierre contable en uso.",
            solution=(
                "Existen generaciones completadas asociadas. "
                "No se puede eliminar la definición de cierre."
            ),
            field="id",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class CierreContableCuentaCierreConflictoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CIECON_009",
            message=(
                "La cuenta de cierre no puede ser la misma ni estar "
                "relacionada jerárquicamente con una cuenta a cerrar."
            ),
            solution="Seleccione cuentas de cierre y a cerrar sin solapamiento en el PUC.",
            field="cuenta_contable_cierre",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class CierreContableGeneracionNoEncontradaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CIECON_019",
            message="Generación de cierre contable no existe.",
            solution="Verifique el identificador de la tarea e intente nuevamente.",
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class CierreContableTipoComprobanteNoDefinidoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CIECON_020",
            message="Tipo comprobante no definido.",
            solution=(
                "Defina un tipo de comprobante de cierre en el cierre contable "
                "o deje un único tipo de comprobante de clase cierre activo."
            ),
            field="tipo_comprobante_cierre",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class CierreContableTipoComprobanteNoPermitidoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CIECON_021",
            message="Tipo comprobante no permitido.",
            solution="Seleccione un tipo de comprobante de clase cierre de año.",
            field="tipo_comprobante_cierre",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class CierreContableSinSaldosPorCerrarError(ContabilidadError):
    def __init__(self, anio: int | None = None) -> None:
        detalle_anio = f" del año {anio}" if anio is not None else ""
        super().__init__(
            code="CIECON_022",
            message=(
                f"No se puede generar el cierre contable{detalle_anio}: "
                "las cuentas configuradas no tienen saldo pendiente por cerrar."
            ),
            solution=(
                "Verifique que existan saldos distintos de cero en el periodo "
                "de cierre (mes 13) para las cuentas a cerrar, o seleccione "
                "otras cuentas en la definición del cierre."
            ),
            field="anio",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
