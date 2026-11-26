"""Base y enumeraciones compartidas del módulo Servicio al Cliente."""

from django.db import models
from django.utils.translation import gettext_lazy as _


class TipoCampaniaChoices(models.TextChoices):
    """Tipos de campaña automática soportados."""

    CUMPLEANOS = "CUMPLEANOS", _("Cumpleaños")
    INACTIVIDAD = "INACTIVIDAD", _("Te extrañamos")
    FECHA_ESPECIAL = "FECHA_ESPECIAL", _("Fecha especial")
    VISITAS = "VISITAS", _("Cupones por visitas")


class EstadoProgresoCuponChoices(models.TextChoices):
    """Estado del progreso de un cliente en un programa de visitas."""

    EN_PROGRESO = "EN_PROGRESO", _("En progreso")
    COMPLETADO = "COMPLETADO", _("Completado")


TIPOS_CAMPANA_FIJAS = (
    TipoCampaniaChoices.CUMPLEANOS,
    TipoCampaniaChoices.INACTIVIDAD,
    TipoCampaniaChoices.FECHA_ESPECIAL,
)

TIPOS_CAMPANA_MANUALES = (
    TipoCampaniaChoices.INACTIVIDAD,
    TipoCampaniaChoices.FECHA_ESPECIAL,
)

TIPOS_CAMPANA_AUTOMATICAS = (TipoCampaniaChoices.CUMPLEANOS,)


class TipoDescuentoChoices(models.TextChoices):
    """Forma en que se expresa el beneficio del cupón."""

    PORCENTAJE = "PORCENTAJE", _("Porcentaje")
    VALOR = "VALOR", _("Valor fijo")


class EstadoCuponChoices(models.TextChoices):
    """Ciclo de vida de un cupón."""

    EMITIDO = "EMITIDO", _("Emitido")
    REDIMIDO = "REDIMIDO", _("Redimido")
    VENCIDO = "VENCIDO", _("Vencido")
    ANULADO = "ANULADO", _("Anulado")


class OrigenVisitaChoices(models.TextChoices):
    """Cómo se registró la visita del cliente."""

    DOCUMENTO = "DOCUMENTO", _("Factura o ticket")
    MANUAL = "MANUAL", _("Registro manual")


class CanalCampaniaChoices(models.TextChoices):
    """Canales de despacho de campaña."""

    EMAIL = "EMAIL", _("Correo electrónico")
    SMS = "SMS", _("SMS (fase 2)")


class TierMarketingChoices(models.TextChoices):
    """Tiers de referencia documentados para planes SaaS."""

    BASICO = "BASICO", _("Básico (1.000/mes)")
    PROFESIONAL = "PROFESIONAL", _("Profesional (5.000/mes)")
    AVANZADO = "AVANZADO", _("Avanzado (20.000/mes)")
    EMPRESARIAL = "EMPRESARIAL", _("Empresarial (a convenir)")


class TipoEventoCampaniaChoices(models.TextChoices):
    """Eventos trazables del módulo."""

    ENVIO = "ENVIO", _("Envío")
    ENTREGA = "ENTREGA", _("Entrega")
    APERTURA = "APERTURA", _("Apertura")
    CLIC = "CLIC", _("Clic")
    CUPON_EMITIDO = "CUPON_EMITIDO", _("Cupón emitido")
    CUPON_REDIMIDO = "CUPON_REDIMIDO", _("Cupón redimido")
    VISITA = "VISITA", _("Visita registrada")
    BAJA = "BAJA", _("Baja comercial")


class MarketingBaseModel(models.Model):
    """Timestamps comunes a todos los modelos del módulo."""

    created_at = models.DateTimeField(_("fecha de creación"), auto_now_add=True)
    updated_at = models.DateTimeField(_("fecha de actualización"), auto_now=True)

    class Meta:
        abstract = True
