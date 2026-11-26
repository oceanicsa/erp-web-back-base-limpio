"""
Modelo para almacenar certificados digitales PKCS#12 (.p12)
utilizados en la habilitación de facturación electrónica DIAN.

Tabla: inc_certificado_digital
El archivo (blob) y la clave se almacenan cifrados con Fernet.
"""

import logging
from functools import lru_cache
from typing import List

from cryptography.fernet import Fernet
from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.models.suscriptor import TipoCompraCertificadoChoices
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _get_fernet() -> Fernet:
    """Devuelve una instancia de Fernet cacheada (la clave no cambia en runtime)."""
    return Fernet(settings.FERNET_KEY)


@auditlog.register()
class CertificadoDigital(CreateUpdateMixin):
    """
    Certificado digital .p12 para habilitación DIAN.

    Campos según especificación inc_certificado_digital:
    id, clave, vigencia_desde, vigencia_hasta, activo, archivo (blob),
    emitido_por_nit, emitido_por_nombre, emitido_por_serial, created_at, updated_at.
    La empresa se deduce por la BD donde se persiste (cada empresa tiene su BD).
    """

    # --- Especificación tabla inc_certificado_digital ---
    clave = models.CharField(
        _("clave"),
        max_length=250,
        help_text="Contraseña del certificado (almacenada cifrada con Fernet).",
    )
    vigencia_desde = models.DateField(_("vigencia desde"), null=True, blank=True)
    vigencia_hasta = models.DateField(_("vigencia hasta"), null=True, blank=True)
    activo = models.BooleanField(
        _("activo"),
        default=True,
        help_text="Solo un certificado activo por empresa.",
    )
    archivo = models.BinaryField(
        _("archivo"),
        help_text="Contenido del .p12 (almacenado cifrado con Fernet).",
    )
    emitido_por_nit = models.CharField(
        _("emitido por NIT"),
        max_length=20,
        blank=True,
        default="",
    )
    emitido_por_nombre = models.CharField(
        _("emitido por nombre"),
        max_length=150,
        blank=True,
        default="",
    )
    emitido_por_serial = models.CharField(
        _("emitido por serial"),
        max_length=50,
        blank=True,
        default="",
    )
    tipo_compra = models.SmallIntegerField(
        _("tipo de compra"),
        choices=TipoCompraCertificadoChoices.choices,
        default=TipoCompraCertificadoChoices.COMPRA,
        null=False,
    )

    class Meta:
        app_label = "inventory"
        verbose_name = _("certificado digital")
        verbose_name_plural = _("certificados digitales")
        ordering = ["-created_at"]
        db_table = "inc_certificado_digital"

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        """Certificados no se exportan por Excel; interfaz requerida por el mixin."""
        return []

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        """Certificados no se importan por Excel; interfaz requerida por el mixin."""
        return []

    def __str__(self):
        return f"Certificado {self.emitido_por_nombre or 'N/A'} ({self.emitido_por_serial or 'sin serial'})"

    def set_archivo(self, contenido_bytes: bytes):
        """Cifra y almacena el contenido binario del archivo .p12."""
        self.archivo = _get_fernet().encrypt(contenido_bytes)

    def get_archivo(self) -> bytes:
        """Descifra y retorna el contenido binario del archivo .p12."""
        data = self.archivo
        if isinstance(data, memoryview):
            data = bytes(data)
        return _get_fernet().decrypt(data)

    def set_password(self, password: str):
        """Cifra y almacena la contraseña del certificado (campo clave)."""
        encrypted = _get_fernet().encrypt(password.encode()).decode()
        self.clave = encrypted[:250]

    def get_password(self) -> str:
        """Descifra y retorna la contraseña del certificado."""
        return _get_fernet().decrypt(self.clave.encode()).decode()

    @property
    def vigente(self) -> bool:
        """True si el certificado aún no ha expirado."""
        if not self.vigencia_hasta:
            return False
        return self.vigencia_hasta >= timezone.localdate()

    @property
    def dias_restantes(self) -> int:
        """Días restantes hasta el vencimiento (mínimo 0)."""
        if not self.vigencia_hasta:
            return 0
        return max((self.vigencia_hasta - timezone.localdate()).days, 0)

    def desactivar_otros(self):
        """Desactiva otros certificados activos en la misma BD (una empresa = una BD)."""
        CertificadoDigital.objects.filter(activo=True).exclude(pk=self.pk).update(
            activo=False
        )
