"""
Constantes y enumeraciones del módulo de depreciaciones (tenant).

Flujo operativo (erp-web-back):
    1. Catálogo de reglas (réplica admin, cache 24h) → ``depreciacion_catalogo_service``.
    2. Alta de activos fijos por empresa → ``ActivoFijoDepreciacion``.
    3. Cálculo previo del mes → ``DepreciacionPeriodoService.calcular_preview``.
    4. Proyección completa → ``DepreciacionPeriodoService.proyectar_*``.
    5. Persistencia del periodo → ``DepreciacionPeriodoService.guardar_periodo``.
    6. Contabilización (Fase 2) → ``depreciacion_contabilizar_service``.

El maestro de tipos de activo vive en admin (``erp_tipo_activo_fijo``) y se
replica a ``ctm_tipo_activo_fijo`` vía catalog tenant sync.

Asiento contable: tipo comprobante ``DP``, clase documento 106 (Depreciación).
"""

from decimal import Decimal

from django.db import models
from django.utils.translation import gettext_lazy as _

# Mes contable de cierre anual; no se deprecia en este mes (RN mes 13).
MES_CIERRE_CONTABLE = 13

# Cache Django del listado de reglas (réplica tenant). TTL 24 h.
CACHE_REGLAS_DEPRECIACION_KEY = "depreciacion:reglas_activo_fijo:v3"
CACHE_REGLAS_DEPRECIACION_TTL = 86400

# Código del tipo de comprobante para asientos de depreciación (ver poblar_tipos_comprobante).
CODIGO_TIPO_COMPROBANTE_DEPRECIACION = "DP"

# Art. 134 E.T. — residual mínimo 10 % del costo en saldos decrecientes (fiscal).
PORCENTAJE_RESIDUAL_MINIMO_SALDOS_DECRECIENTES = Decimal("10")


class MetodoDepreciacionChoices(models.IntegerChoices):
    """Métodos de cálculo soportados en v1."""

    LINEA_RECTA = 1, _("Línea recta")
    SALDOS_DECRECIENTES = 2, _("Saldos decrecientes")


class EstadoActivoFijoDepreciacionChoices(models.IntegerChoices):
    """Estado del activo dentro del proceso de depreciación."""

    ACTIVO = 1, _("Activo")
    FINALIZADO = 2, _("Finalizado")


class EstadoDepreciacionPeriodoChoices(models.IntegerChoices):
    """Estado de cada cuota mensual guardada en ``ctp_depreciacion_periodo``."""

    GUARDADO = 1, _("Guardado")
    CONTABILIZADO = 2, _("Contabilizado")
