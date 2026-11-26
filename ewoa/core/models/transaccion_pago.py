"""
Modelo mínimo de TransaccionPago para enlazar con certificado al subir desde erp-web-back.

La tabla core_transaccion_pago vive en la BD default (admin). Se usa solo para
actualizar empresa_certificado_digital_id cuando el usuario sube el certificado en el ERP.
"""

from django.db import models


# Valores usados para filtrar (deben coincidir con erp-web-admin-back)
class TipoCompraChoices(models.IntegerChoices):
    CERTIFICADO_DIGITAL = 1, "Certificado digital"
    PLAN_SUSCRIPCION = 2, "Plan de suscripción"
    FOLIOS = 3, "Folios"


class TransaccionPagoEstadoChoices(models.IntegerChoices):
    EN_PROCESO = 0, "En proceso de pago"
    PAGADA = 1, "Pagada"
    CANCELADA = 2, "Cancelada/Anulada"
    ERROR = 3, "Error"


class TransaccionPago(models.Model):
    """
    Reflejo mínimo de core_transaccion_pago (BD default) para actualizar
    empresa_certificado_digital_id al subir el certificado desde el ERP.
    """

    id = models.BigAutoField(primary_key=True)
    suscriptor_empresa_id = models.IntegerField(db_index=True)
    tipo_compra = models.SmallIntegerField(db_index=True)
    estado = models.SmallIntegerField(db_index=True)
    fecha_hora = models.DateTimeField()
    empresa_certificado_digital_id = models.IntegerField(
        null=True, blank=True, db_index=True
    )

    class Meta:
        app_label = "core"
        db_table = "core_transaccion_pago"
        managed = False
