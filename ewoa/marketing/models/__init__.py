from ewoa.marketing.models.base import (
    EstadoCuponChoices,
    MarketingBaseModel,
    OrigenVisitaChoices,
    TipoCampaniaChoices,
    TipoDescuentoChoices,
)
from ewoa.marketing.models.configuracion import CONFIGURACION_ID, ConfiguracionMarketing
from ewoa.marketing.models.cupon import Cupon
from ewoa.marketing.models.envio import EnvioMarketing
from ewoa.marketing.models.evento import EventoCampaniaMarketing
from ewoa.marketing.models.opt_out import OptOutMarketing
from ewoa.marketing.models.plantilla import (
    VARIABLES_DISPONIBLES,
    PlantillaMensajeMarketing,
)
from ewoa.marketing.models.programa_cupon import ProgramaCuponVisita
from ewoa.marketing.models.progreso_cupon import ProgresoCuponVisita
from ewoa.marketing.models.regla import ReglaCampania
from ewoa.marketing.models.segmento import SegmentoMarketing
from ewoa.marketing.models.visita import VisitaCliente

__all__ = [
    "CONFIGURACION_ID",
    "ConfiguracionMarketing",
    "Cupon",
    "EnvioMarketing",
    "EstadoCuponChoices",
    "EventoCampaniaMarketing",
    "MarketingBaseModel",
    "OptOutMarketing",
    "OrigenVisitaChoices",
    "PlantillaMensajeMarketing",
    "ProgramaCuponVisita",
    "ProgresoCuponVisita",
    "ReglaCampania",
    "SegmentoMarketing",
    "TipoCampaniaChoices",
    "TipoDescuentoChoices",
    "VARIABLES_DISPONIBLES",
    "VisitaCliente",
]
