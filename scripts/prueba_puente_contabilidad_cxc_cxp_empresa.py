"""
Prueba E2E puente contabilidad CxC y CxP en empresa tenant (uso manual).

Requiere parametrización según HU-CTB-002 §7.2 y §7.3:
  - TipoComprobante.cxc_recibo_de_caja / cxp_comprobante_de_egreso
  - CuentaBancariaCajaCuentaContable (tesorería)
  - FormaPagoCuentaContable (cartera / obligación CxP)

  docker exec ewoa_testing_django python /app/scripts/prueba_puente_contabilidad_cxc_cxp_empresa.py
"""

from __future__ import annotations

import os
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import django

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")
django.setup()

from django.db import connections, transaction
from django.utils import timezone

from ewoa.contabilidad.constants.eventos_contabilidad import stream_contabilidad
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.services.contabilidad_event_consumer_service import (
    ContabilidadEventConsumerService,
    consumer_group_contabilidad,
    consumer_name_contabilidad,
)
from ewoa.contabilidad.services.motor_reglas_contables.cxc_v1 import MotorReglasCxcV1
from ewoa.contabilidad.services.motor_reglas_contables.cxp_v1 import MotorReglasCxpV1
from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.models.evento_cola import EventoCola
from ewoa.core.queue import ping_events_redis
from ewoa.core.queue.consumer import EventConsumer
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.core.utils.plan_modulo import empresa_tiene_modulo_contabilidad
from ewoa.cxc.models.recibo import EstadoInterfazContabilidadChoices as EstadoIfCxc
from ewoa.cxc.models.recibo import ReciboCaja
from ewoa.cxc.services.recibo_interfaz_contabilidad_service import (
    ReciboInterfazContabilidadService,
)
from ewoa.cxp.models.egreso_pago import EgresoPago
from ewoa.cxp.models.egreso_pago import EstadoInterfazContabilidadChoices as EstadoIfCxp
from ewoa.cxp.services.egreso_interfaz_contabilidad_service import (
    EgresoInterfazContabilidadService,
)
EMPRESA_ID = int(os.environ.get("EMPRESA_ID", "13"))
RECIBO_ID = int(os.environ.get("RECIBO_ID", "64"))
EGRESO_ID = int(os.environ.get("EGRESO_ID", "7"))
OBLIG_DOC_ID = int(os.environ.get("OBLIG_DOC_ID", "248"))
CAJA_ID = int(os.environ.get("CAJA_ID", "84"))
TIPO_COMP_CXC_ID = int(os.environ.get("TIPO_COMP_CXC_ID", "13"))
TIPO_COMP_CXP_ID = int(os.environ.get("TIPO_COMP_CXP_ID", "20"))
CUENTA_BANCO_ID = int(os.environ.get("CUENTA_BANCO_ID", "89"))
CUENTA_CXP_ID = int(os.environ.get("CUENTA_CXP_ID", "89"))


def _preparar_parametrizacion(db_alias: str) -> None:
    now = timezone.now()
    with connections[db_alias].cursor() as c:
        c.execute(
            "UPDATE ctp_tipo_comprobante SET cxc_recibo_de_caja = true WHERE id = %s",
            [TIPO_COMP_CXC_ID],
        )
        c.execute(
            "UPDATE ctp_tipo_comprobante SET cxp_comprobante_de_egreso = true WHERE id = %s",
            [TIPO_COMP_CXP_ID],
        )
        c.execute(
            """
            INSERT INTO ttp_cuenta_bancaria_caja_cuenta_contable
                (cuenta_bancaria_caja_id, cuenta_contable_id, created_at, updated_at)
            SELECT %s, %s, %s, %s
            WHERE NOT EXISTS (
                SELECT 1 FROM ttp_cuenta_bancaria_caja_cuenta_contable
                WHERE cuenta_bancaria_caja_id = %s
            )
            """,
            [CAJA_ID, CUENTA_BANCO_ID, now, now, CAJA_ID],
        )
        c.execute(
            """
            INSERT INTO ttp_forma_pago_cuenta_contable
                (forma_pago_id, clase_documento, cuenta_contable_id, activo, created_at, updated_at)
            SELECT 2, 4, %s, true, %s, %s
            WHERE NOT EXISTS (
                SELECT 1 FROM ttp_forma_pago_cuenta_contable
                WHERE forma_pago_id = 2 AND clase_documento = 4
            )
            """,
            [CUENTA_CXP_ID, now, now],
        )
        c.execute(
            """
            INSERT INTO inm_documento_cxp
                (documento_id, forma_de_pago_id, fecha_vencimiento,
                 valor_obligacion, valor_notas_debito, valor_notas_credito, saldo,
                 created_at, updated_at)
            SELECT %s, 2, %s, 35000, 0, 0, 35000, %s, %s
            WHERE NOT EXISTS (
                SELECT 1 FROM inm_documento_cxp WHERE documento_id = %s
            )
            """,
            [OBLIG_DOC_ID, date(2026, 6, 30), now, now, OBLIG_DOC_ID],
        )
        c.execute(
            """
            INSERT INTO cpm_egreso_obligacion_pagada
                (egreso_pago_id, documento_id, valor_pagado, valor_descuento,
                 valor_retefuente, valor_reteica, ajuste_al_peso)
            SELECT %s, %s, 35000, 0, 0, 0, 0
            WHERE NOT EXISTS (
                SELECT 1 FROM cpm_egreso_obligacion_pagada
                WHERE egreso_pago_id = %s AND documento_id = %s
            )
            """,
            [EGRESO_ID, OBLIG_DOC_ID, EGRESO_ID, OBLIG_DOC_ID],
        )
    print(
        f"[setup] parametrización CxC/CxP (tipo {TIPO_COMP_CXC_ID}/{TIPO_COMP_CXP_ID}, "
        f"caja {CAJA_ID}, obligación doc {OBLIG_DOC_ID})"
    )


def _procesar_cola() -> int:
    procesados = ContabilidadEventConsumerService.process_batch(count=10)
    if procesados == 0:
        stream = stream_contabilidad()
        group = consumer_group_contabilidad()
        consumer = consumer_name_contabilidad()
        for msg in EventConsumer.read_pending(stream, group, consumer, count=20, block_ms=1):
            try:
                ContabilidadEventConsumerService.handle_envelope(msg.envelope)
                EventConsumer.ack(stream, group, msg.message_id)
                procesados += 1
            except Exception as exc:
                print(f"[consumidor] fallo pendiente {msg.message_id}: {exc}")
    return procesados


def _encolar_y_procesar(
    db_alias: str,
    user,
    encolar_fn,
    obj,
    label: str,
    correlation_id: str,
    ct_lookup: dict,
) -> None:
    existing = (
        EventoCola.objects.using(db_alias)
        .filter(tenant_id=EMPRESA_ID, correlation_id=correlation_id)
        .first()
    )
    ct_previo = DocumentoCt.objects.using(db_alias).filter(**ct_lookup).first()
    if existing and int(existing.estado) == 3 and ct_previo is not None:
        print(f"[{label}] ya procesado evento={existing.pk} DocumentoCt={ct_previo.pk}")
    else:
        callbacks: list = []
        original_on_commit = transaction.on_commit

        def _capture_on_commit(func, using=None):
            callbacks.append(func)

        transaction.on_commit = _capture_on_commit  # type: ignore[method-assign]
        try:
            with transaction.atomic(using=db_alias):
                out = encolar_fn(user, obj)
        finally:
            transaction.on_commit = original_on_commit  # type: ignore[method-assign]

        print(f"[{label}] encolar:", out)
        if not out.get("encolado"):
            raise SystemExit(f"No se encoló {label}: {out}")
        for cb in callbacks:
            cb()

    n = _procesar_cola()
    print(f"[{label}] consumidor procesados={n}")


def main() -> None:
    print(f"=== Prueba CxC/CxP empresa {EMPRESA_ID} ===")
    ping_events_redis()
    print("[redis] OK")

    if not empresa_tiene_modulo_contabilidad(EMPRESA_ID):
        raise SystemExit("La empresa no tiene módulo Contabilidad en el plan activo.")

    db_alias = get_company_db_name(EMPRESA_ID)
    if not db_alias:
        raise SystemExit("No se resolvió alias de BD tenant.")

    _preparar_parametrizacion(db_alias)
    set_current_db_name(db_alias)
    user = SimpleNamespace(empresa_id=EMPRESA_ID, is_authenticated=True)

    try:
        print(f"\n--- CxC recibo {RECIBO_ID} ---")
        recibo = ReciboCaja.objects.using(db_alias).get(pk=RECIBO_ID)
        lineas = MotorReglasCxcV1.generar_lineas(recibo)
        print(f"[cxc] motor generó {len(lineas)} línea(s)")
        _encolar_y_procesar(
            db_alias,
            user,
            ReciboInterfazContabilidadService.encolar_si_aplica,
            recibo,
            "cxc",
            f"cxc-recibo-{RECIBO_ID}",
            {"recibo_origen_id": RECIBO_ID},
        )
        recibo.refresh_from_db(using=db_alias, fields=["estado_interfaz_contabilidad"])
        ct_cxc = DocumentoCt.objects.using(db_alias).filter(
            recibo_origen_id=RECIBO_ID,
        ).first()
        print(
            f"[cxc] estado_if={recibo.estado_interfaz_contabilidad} "
            f"DocumentoCt={ct_cxc.pk if ct_cxc else None}"
        )
        if ct_cxc is None or recibo.estado_interfaz_contabilidad != int(
            EstadoIfCxc.INTERFAZADO,
        ):
            raise SystemExit("Prueba CxC fallida.")
        print("[cxc] OK")

        print(f"\n--- CxP egreso {EGRESO_ID} ---")
        set_current_db_name(db_alias)
        egreso = EgresoPago.objects.using(db_alias).get(pk=EGRESO_ID)
        lineas = MotorReglasCxpV1.generar_lineas(egreso)
        print(f"[cxp] motor generó {len(lineas)} línea(s)")
        _encolar_y_procesar(
            db_alias,
            user,
            EgresoInterfazContabilidadService.encolar_si_aplica,
            egreso,
            "cxp",
            f"cxp-comprobante_egreso-{EGRESO_ID}",
            {"comp_egreso_origen_id": EGRESO_ID},
        )
        egreso.refresh_from_db(using=db_alias, fields=["estado_interfaz_contabilidad"])
        ct_cxp = DocumentoCt.objects.using(db_alias).filter(
            comp_egreso_origen_id=EGRESO_ID,
        ).first()
        print(
            f"[cxp] estado_if={egreso.estado_interfaz_contabilidad} "
            f"DocumentoCt={ct_cxp.pk if ct_cxp else None}"
        )
        if ct_cxp is None or egreso.estado_interfaz_contabilidad != int(
            EstadoIfCxp.INTERFAZADO,
        ):
            raise SystemExit("Prueba CxP fallida.")
        print("[cxp] OK")

        print("\n=== PRUEBA CxC/CxP OK ===")
    finally:
        clear_current_db_name()


if __name__ == "__main__":
    main()
