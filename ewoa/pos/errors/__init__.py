from .errores_kds_seccion import (
    GrupoSeccionAsociadoError,
    KdsSeccionGruposRemovidosError,
    KdsSeccionNotFoundError,
    KdsSeccionPermissionError,
    KdsSeccionRequiredFieldError,
)
from .errores_seccion_bodega import (
    PosSeccionBodegaBodegaInactivaError,
    PosSeccionBodegaDatoInvalidoError,
    PosSeccionBodegaDescripcionDuplicadaError,
    PosSeccionBodegaEnUsoError,
    PosSeccionBodegaNotFoundError,
    PosSeccionBodegaPermissionError,
    PosSeccionBodegaRequiredFieldError,
)

__all__ = [
    "GrupoSeccionAsociadoError",
    "KdsSeccionPermissionError",
    "KdsSeccionRequiredFieldError",
    "KdsSeccionNotFoundError",
    "KdsSeccionGruposRemovidosError",
    "PosSeccionBodegaPermissionError",
    "PosSeccionBodegaRequiredFieldError",
    "PosSeccionBodegaDatoInvalidoError",
    "PosSeccionBodegaNotFoundError",
    "PosSeccionBodegaDescripcionDuplicadaError",
    "PosSeccionBodegaEnUsoError",
    "PosSeccionBodegaBodegaInactivaError",
]
