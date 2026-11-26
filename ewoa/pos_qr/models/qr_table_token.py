from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.pos.models.bodega_secciones import PosSeccionMesa


@auditlog.register()
class QrTableToken(models.Model):
    """
    Token QR de mesa (BD del tenant).
    Un registro activo por mesa; el token no expone IDs internos en la URL pública.
    """

    mesa = models.OneToOneField(
        to=PosSeccionMesa,
        on_delete=models.CASCADE,
        related_name="qr_token",
        verbose_name=_("mesa"),
    )
    token = models.CharField(
        _("token"),
        max_length=64,
        unique=True,
        db_index=True,
    )
    is_active = models.BooleanField(_("activo"), default=True)
    created_at = models.DateTimeField(_("creado"), auto_now_add=True)
    regenerated_at = models.DateTimeField(_("regenerado"), null=True, blank=True)

    class Meta:
        app_label = "pos_qr"
        db_table = "pos_qr_table_token"
        verbose_name = _("token QR de mesa")
        verbose_name_plural = _("tokens QR de mesa")
        indexes = [
            models.Index(fields=["is_active"]),
        ]

    def __str__(self) -> str:
        return f"QR mesa {self.mesa_id} ({'activo' if self.is_active else 'inactivo'})"
