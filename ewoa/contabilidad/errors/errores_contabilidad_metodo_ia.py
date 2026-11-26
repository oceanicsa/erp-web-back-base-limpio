"""
Errores API — método contabilización IA.
"""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class ContabilidadMetodoIaPermissionError(ContabilidadError):
    def __init__(self, action: str = "consultar") -> None:
        super().__init__(
            code="CTBIA_001",
            message=f"No tiene permiso para {action} el método de contabilización.",
            solution="Solicite permisos de contabilidad al administrador.",
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class ContabilidadMetodoIaDatosInvalidosError(ContabilidadError):
    def __init__(self, message: str, field: str = "datos") -> None:
        super().__init__(
            code="CTBIA_002",
            message=message,
            solution="Revise los valores enviados.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ContabilidadIaNoHabilitadaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CTBIA_003",
            message=(
                "La contabilización con asistente no está activa para su empresa."
            ),
            solution=(
                "Use la contabilización por parametrización o contacte a soporte "
                "para activar el asistente."
            ),
            field="contabilidad_ia",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class ContabilidadIaCupoAgotadoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CTBIA_004",
            message=(
                "Ya se usaron todas las contabilizaciones automáticas con "
                "asistente de este mes."
            ),
            solution=(
                "Contabilice con parametrización habitual o contacte a soporte."
            ),
            field="cupo",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class ContabilidadIaPorRevisarNoEncontradoError(ContabilidadError):
    def __init__(self, documento_id: int, origen: str = "inventario") -> None:
        super().__init__(
            code="CTBIA_020",
            message=(
                f"No hay movimiento ({origen}) con id {documento_id} "
                "en la cola por revisar."
            ),
            solution="Actualice la lista o verifique origen e identificador.",
            field="documento_id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class ContabilidadIaPorRevisarOrigenInvalidoError(ContabilidadError):
    def __init__(self, origen: str) -> None:
        super().__init__(
            code="CTBIA_022",
            message=(
                f"Origen de cola por revisar no válido: {origen!r}. "
                "Use inventario o cxc."
            ),
            solution="Envíe el query origen=inventario o origen=cxc.",
            field="origen",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ContabilidadIaRequiereMetodoIaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CTBIA_021",
            message="La empresa no está en modo contabilización con IA.",
            solution="Active el método IA en configuración de contabilidad.",
            field="metodo",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ContabilidadIaConfigAdminError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CTBIA_005",
            message="No se pudo obtener la configuración de IA desde administración.",
            solution="Revise ADMIN_API_BASE_URL y ADMIN_SERVICE_TOKEN.",
            field="admin",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
