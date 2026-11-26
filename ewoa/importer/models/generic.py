from typing import Any, Dict, Type

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.models.pais import Pais
from ewoa.common.models.tercero import TipoDeIdentificacion
from ewoa.core.models import Concepto, Disenio, UnidadDeMedida, UnidadDeNegocio

from .interface import ImportModelInterface


class ImportChoicesCodeDescription(models.TextChoices):
    AddressType = "CORE_TIPOS_DIRECCION"
    BusinessUnit = "CORE_UNIDADES_NEGOCIO"
    CentroCosto = "CORE_CENTROS_COSTO"
    Concepto = "CORE_CONCEPTOS"
    Country = "CORE_PAISES"
    Disenio = "CORE_DISENIOS"
    EmailType = "CORE_TIPOS_CORREO"
    IdentificationType = "CORE_TIPOS_IDENTIFICACION"
    TelephoneType = "CORE_TIPOS_TELEFONO"
    UnidadMedida = "CORE_UNIDADES_MEDIDA"


@auditlog.register()
class ImportarCodigoDescripcion(ImportModelInterface):
    _TABLE_MODEL_MAPPING = {
        ImportChoicesCodeDescription.BusinessUnit: UnidadDeNegocio,
        ImportChoicesCodeDescription.CentroCosto: CentroDeCosto,
        ImportChoicesCodeDescription.Concepto: Concepto,
        ImportChoicesCodeDescription.Country: Pais,
        ImportChoicesCodeDescription.Disenio: Disenio,
        ImportChoicesCodeDescription.IdentificationType: TipoDeIdentificacion,
        ImportChoicesCodeDescription.UnidadMedida: UnidadDeMedida,
    }

    codigo = models.CharField(_("código"), max_length=10, unique=True)
    descripcion = models.CharField(_("descripción"), max_length=100, unique=True)
    table = models.CharField(
        max_length=100, choices=ImportChoicesCodeDescription.choices
    )

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"{self._table_camel_case}({self.codigo} - {self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    @property
    def _table_camel_case(self) -> str:
        return self.table.title().replace("_", "")

    def destination_model(self) -> Type[models.Model]:
        try:
            return self._TABLE_MODEL_MAPPING[ImportChoicesCodeDescription(self.table)]
        except KeyError:
            raise NotImplementedError(f"Could not find the model for {self.table}")

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        from ewoa.importer.codigo_auto import codigo_efectivo_desde_staging

        return {
            "codigo": codigo_efectivo_desde_staging(self.codigo),
            "descripcion": self.descripcion,
        }

    def __eq__(self, other) -> bool:
        return (
            self.obtener_campos_con_valor() == other.obtener_campos_con_valor()
            and self.table == other.table
            and self.imported == other.imported
        )
