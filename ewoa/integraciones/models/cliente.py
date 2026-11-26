"""
Credencial de integración (registro central / default).
"""

from __future__ import annotations

import uuid
from typing import List

from django.db import models

from ewoa.core.models.mixins import (
    ActivoModel,
    CampoDescripcionTipoImportar,
    CreateUpdateMixin,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


class IntegracionCliente(CreateUpdateMixin, ActivoModel):
    """Sistema externo autorizado para una empresa.

    Vive en ``default``: el API debe resolver tenant antes de abrir la BD empresa.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    client_id = models.CharField(max_length=64, unique=True, db_index=True)
    nombre = models.CharField(max_length=150)
    empresa_id = models.PositiveIntegerField(db_index=True)
    secret_encrypted = models.TextField(
        help_text="Secreto cifrado (Fernet) para verificar firmas HMAC."
    )
    scopes = models.TextField(
        help_text="Alcances separados por espacio (ej. documentos.crear)."
    )
    webhook_url = models.URLField(max_length=500, blank=True, default="")
    webhook_secret_cifrado = models.TextField(blank=True, default="")
    webhook_suscribe_aplicado = models.BooleanField(default=True)
    webhook_suscribe_rechazado = models.BooleanField(default=False)
    compat_sistext_headers = models.BooleanField(
        default=False,
        help_text="Acepta X-OC-Empresa / X-OC-Firma además de X-Client-Id.",
    )
    usuario_integracion_id = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Usuario ERP para crear documentos en nombre de la integración.",
    )
    conexion_id = models.UUIDField(
        null=True,
        blank=True,
        db_index=True,
        help_text="UUID de integracion_conexion en la BD tenant.",
    )

    class Meta:
        db_table = "integracion_cliente"
        verbose_name = "Cliente de integración"
        verbose_name_plural = "Clientes de integración"
        indexes = [
            models.Index(fields=["empresa_id", "activo"]),
        ]

    def __str__(self) -> str:
        return f"{self.nombre} ({self.client_id})"

    def scopes_conjunto(self) -> frozenset[str]:
        return frozenset(s.strip() for s in self.scopes.split() if s.strip())

    def tiene_scope(self, scope: str) -> bool:
        return scope in self.scopes_conjunto()

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return []

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return []
