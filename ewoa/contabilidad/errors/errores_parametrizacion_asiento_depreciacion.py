"""Errores API — parametrización asiento depreciación."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError

_PERMISO_ACCION = {
    "registrar": "guardar la parametrización del asiento de depreciación",
    "consultar": "consultar la parametrización del asiento de depreciación",
    "modificar": "modificar la parametrización del asiento de depreciación",
    "eliminar": "eliminar la parametrización del asiento de depreciación",
}

_CAMPO_ETIQUETA = {
    "nombre": "nombre",
    "lineas": "líneas del asiento",
    "cuenta_contable": "cuenta contable",
    "naturaleza": "naturaleza",
    "tipo_valor": "tipo de valor",
    "porcentaje": "porcentaje",
    "tipo_activo_fijo": "tipo de activo fijo",
}


class ParamAsientoDepPermissionError(ContabilidadError):
    def __init__(self, action: str = "registrar") -> None:
        accion = _PERMISO_ACCION.get(action, "realizar esta operación")
        super().__init__(
            code="DEPAS_001",
            message=f"No tiene permiso para {accion}.",
            solution="Solicite al administrador el permiso correspondiente.",
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class ParamAsientoDepNoEncontradaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="DEPAS_002",
            message="No se encontró la parametrización solicitada.",
            solution="Verifique el identificador e intente nuevamente.",
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class ParamAsientoDepDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str) -> None:
        label = _CAMPO_ETIQUETA.get(field, field.replace("_", " "))
        super().__init__(
            code="DEPAS_003",
            message=f"Debe indicar {label}.",
            solution="Complete la información obligatoria antes de guardar.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ParamAsientoDepDatosInvalidosError(ContabilidadError):
    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(
            code="DEPAS_004",
            message=message,
            solution="Revise los valores del asiento e intente nuevamente.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ParamAsientoDepExistenteError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="DEPAS_005",
            message=(
                "Ya existe una parametrización activa para este alcance "
                "(tipo de activo o global)."
            ),
            solution="Edite la existente o inactívela antes de crear otra.",
            field="tipo_activo_fijo",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ParamAsientoDepAsientoDescuadradoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="DEPAS_006",
            message=(
                "El asiento no cuadra: la suma de débitos debe ser igual "
                "a la suma de créditos."
            ),
            solution=(
                "Ajuste las líneas para que débitos y créditos sumen el "
                "100 % de la cuota (o el mismo monto)."
            ),
            field="lineas",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
