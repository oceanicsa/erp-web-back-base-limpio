from typing import List

from django.db import models

from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


class McpClient(CreateUpdateMixin):
    """Cliente OAuth registrado, normalmente por registro dinámico.

    ``activo`` lo aporta ``CreateUpdateMixin`` a través de ``ActivoModel``.
    """

    client_id = models.CharField(max_length=100, unique=True)
    nombre = models.CharField(max_length=150)
    redirect_uris = models.TextField(help_text="URIs separadas por espacio")
    application_type = models.CharField(
        max_length=20,
        choices=[("web", "Web"), ("native", "Nativa")],
        default="web",
    )
    registrado_dinamicamente = models.BooleanField(default=True)

    class Meta:
        db_table = "mcp_cliente"
        verbose_name = "Cliente MCP"
        verbose_name_plural = "Clientes MCP"

    def __str__(self) -> str:
        return self.nombre

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return []

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return []
