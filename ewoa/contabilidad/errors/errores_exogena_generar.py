"""Errores API — generación información exógena DIAN."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class ExogenaGenerarPermissionError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="EXOGEN_001",
            message="No tiene permiso.",
            solution=(
                "Solicite al administrador el permiso para generar formatos "
                "de información exógena."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class ExogenaGenerarFormatoNoEncontradoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="EXOGEN_002",
            message="Formato no existe.",
            solution="Verifique el identificador del formato e intente nuevamente.",
            field="formato",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class ExogenaGenerarFormatoInactivoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="EXOGEN_003",
            message="El formato no está activo.",
            solution="Active el formato o seleccione otro.",
            field="formato",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ExogenaGenerarFormatoNoImplementadoError(ContabilidadError):
    def __init__(self, codigo_formato: int) -> None:
        super().__init__(
            code="EXOGEN_004",
            message=f"La generación del formato {codigo_formato} no está implementada.",
            solution="Formatos soportados: 1001, 1003–1012, 1647, 2275 y 2276.",
            field="formato",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ExogenaGenerarDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str) -> None:
        super().__init__(
            code="EXOGEN_005",
            message="Dato requerido.",
            solution=f"Indique el campo «{field}».",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ExogenaGenerarCuantiaMinimaInvalidaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="EXOGEN_006",
            message="La cuantía mínima en UVTs debe ser mayor o igual a cero.",
            solution="Corrija el valor de cuantía mínima e intente nuevamente.",
            field="cuantia_minina_uvts",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ExogenaGenerarPlantillaNoEncontradaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="EXOGEN_007",
            message="No se encontró la plantilla Excel de información exógena.",
            solution="Contacte al administrador del sistema.",
            field="plantilla",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


class ExogenaGenerarCuentaAnticipoRequeridaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="EXOGEN_008",
            message="La cuenta de anticipo es requerida para el formato 1647.",
            solution="Indique el prefijo de la cuenta contable de anticipo.",
            field="cuenta_anticipo",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ExogenaGenerarUvtAnioNoEncontradoError(ContabilidadError):
    def __init__(self, anio: int) -> None:
        super().__init__(
            code="EXOGEN_009",
            message=f"No hay UVT replicada para el año gravable {anio}.",
            solution=(
                "Sincronice el catálogo UVT desde admin (o ejecute "
                "poblar_conceptos_retencion --sync-tenants) e intente de nuevo."
            ),
            field="anio",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
