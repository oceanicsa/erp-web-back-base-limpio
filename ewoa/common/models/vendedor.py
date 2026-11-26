from typing import List

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.core.utils.validators import validar_descripcion, validar_telefono


@auditlog.register()
class Vendedores(CreateUpdateMixin):

    nombre = models.CharField(
        _("nombre"),
        max_length=250,
        null=False,
        blank=False,
        unique=True,
        validators=[validar_descripcion],
    )
    telefono = models.CharField(
        _("telefono"),
        max_length=100,
        null=True,
        blank=True,
        validators=[validar_telefono],
    )
    email = models.EmailField(_("email"), null=True, blank=True, max_length=100)
    identificacion = models.CharField(
        _("identificacion"), max_length=100, null=True, blank=True
    )
    porcentaje_comision = models.DecimalField(
        _("porcentaje comision"),
        max_digits=3,
        decimal_places=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        default=0,
    )
    codigo_externo = models.CharField(
        _("codigo externo"), max_length=250, null=True, blank=True
    )
    password = models.TextField(
        _("contraseña (hash)"),
        null=True,
        blank=True,
        help_text=_("Almacenar siempre como hash (make_password); no en texto plano."),
    )

    class Meta:
        app_label = "common"
        verbose_name = _("vendedor")
        verbose_name_plural = _("vendedores")
        ordering = ["nombre"]
        db_table = "ttp_vendedor"

    @property
    def display_name(self) -> str:
        return self.nombre

    def __repr__(self):
        return f"<Vendedor(id={self.id}, nombre={self.nombre})>"

    def __str__(self):
        return f"{self.nombre} - {self.identificacion}"

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="nombre", titulo="Nombre"),
            ExportarColumnaProp(llave="telefono", titulo="Teléfono"),
            ExportarColumnaProp(llave="email", titulo="Email"),
            ExportarColumnaProp(llave="identificacion", titulo="Identificación"),
            ExportarColumnaProp(
                llave="porcentaje_comision", titulo="Porcentaje Comisión"
            ),
            ExportarColumnaProp(llave="activo", titulo="Activo"),
            ExportarColumnaProp(llave="codigo_externo", titulo="Código Externo"),
            ExportarColumnaProp(
                llave="created_at", titulo="Fecha creación", es_fecha=True
            ),
            ExportarColumnaProp(
                llave="updated_at", titulo="Fecha actualización", es_fecha=True
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(llave="nombre", titulo="Nombre", tipo=str),
            CampoDescripcionTipoImportar(llave="telefono", titulo="Teléfono", tipo=str),
            CampoDescripcionTipoImportar(llave="email", titulo="Email", tipo=str),
            CampoDescripcionTipoImportar(
                llave="identificacion", titulo="Identificación", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="porcentaje_comision", titulo="Porcentaje Comisión", tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="codigo_externo", titulo="Código Externo", tipo=str
            ),
        ]
