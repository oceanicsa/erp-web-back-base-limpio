# -*- coding: utf-8 -*-
"""
Paquete de retenciones automáticas (Colombia / DIAN).

Arquitectura (dos capas desacopladas)
=====================================

1. **Cálculo (inventory)** — este paquete
   - ``RetencionesAutomaticasService.ejecutar`` / ``ejecutar_si_aplica``
   - Resuelve contexto → recorre reglas Strategy (``rf.*`` / ``ri.*``) →
     escribe ``tot_valor_retefuente`` / ``tot_valor_reteica`` y detalle
     ``inm_documento_impuesto``.
   - No necesita el módulo de contabilidad para calcular.

2. **Asiento (contabilidad)** — ``terceros_reglas_v1``
   - Solo **asienta** los totales ya calculados (prorrateo RF por grupo/gasto,
     RI con cuenta global). Ajusta forma de pago neta.

Flujo manual / reimputación
---------------------------
- Modal front → ``retencion_manual_service`` (pasos 1–2) + opcional paso 3
  ``reimputacion_retencion_service`` (reescribe capas ``retencion`` + ``forma_pago``).

Docs de producto
----------------
- ``docs/reglas-terceros-contabilidad.md``
- ``docs/manual-front-retencion-manual-documento.md``
"""

from ewoa.inventory.services.retenciones.orquestador import (
    RetencionesAutomaticasService,
    RetencionOrquestadorError,
)

__all__ = ["RetencionesAutomaticasService", "RetencionOrquestadorError"]
