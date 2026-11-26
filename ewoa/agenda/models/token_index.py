from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.core.models.suscriptor import SuscriptorEmpresa


class AgendaPublicTokenIndex(models.Model):
    """Índice en BD catálogo (default): token público → empresa.

    DDL catálogo: migrate admin (core.0109) o al final de ``migrate_empresa``.
    """

    empresa = models.OneToOneField(
        to=SuscriptorEmpresa,
        on_delete=models.CASCADE,
        related_name="agenda_public_token_index",
    )
    token = models.CharField(max_length=64, unique=True, db_index=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    regenerated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "agenda_public_token_index"
        verbose_name = _("índice token agenda")
