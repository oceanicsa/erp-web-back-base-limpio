from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.core.models.suscriptor import SuscriptorEmpresa


class QrTableTokenIndex(models.Model):
    """
    Índice global en BD admin para resolver tenant + mesa desde el token público
    sin autenticación. Se mantiene sincronizado con QrTableToken en la BD empresa.
    """

    empresa = models.ForeignKey(
        to=SuscriptorEmpresa,
        on_delete=models.CASCADE,
        related_name="qr_table_token_indices",
        verbose_name=_("empresa"),
    )
    mesa_id = models.PositiveBigIntegerField(_("id mesa en BD tenant"))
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
        db_table = "pos_qr_table_token_index"
        verbose_name = _("índice token QR")
        verbose_name_plural = _("índices token QR")
        constraints = [
            models.UniqueConstraint(
                fields=["empresa", "mesa_id"],
                name="pos_qr_token_index_empresa_mesa_unique",
            ),
        ]
        indexes = [
            models.Index(fields=["is_active"]),
        ]

    def __str__(self) -> str:
        return f"QR idx empresa={self.empresa_id} mesa={self.mesa_id}"
