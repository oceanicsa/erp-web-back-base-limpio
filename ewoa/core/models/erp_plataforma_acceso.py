from django.db import models
from django.utils.translation import gettext_lazy as _


class ErpPlataformaAccesoControl(models.Model):
    """
    Estado global de ingreso al ERP web (fila única id=1).
    """

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    ingreso_bloqueado = models.BooleanField(default=False)
    mensaje_ingreso = models.TextField(
        default=(
            "Estamos realizando una actualización del sistema. "
            "Por favor, intenta ingresar más tarde."
        ),
    )
    mensaje_ingreso_en = models.TextField(blank=True, default="")
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Control de acceso plataforma ERP")
        verbose_name_plural = _("Control de acceso plataforma ERP")
