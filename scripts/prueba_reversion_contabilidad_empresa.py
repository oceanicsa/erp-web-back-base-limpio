"""
Prueba E2E reversión contabilidad al anular documentos origen (empresa tenant).

Flujo: contabilizar (si hace falta) → anular origen → consumir cola → verificar CT anulado.

  # Inventario / facturación (doc ya contabilizado o se contabiliza antes)
  docker exec -e EMPRESA_ID=13 ewoa_testing_django \\
    python /app/scripts/prueba_reversion_contabilidad_empresa.py

  docker exec -e EMPRESA_ID=13 -e MODULO=cxc -e RECIBO_ID=64 ewoa_testing_django \\
    python /app/scripts/prueba_reversion_contabilidad_empresa.py

  docker exec -e EMPRESA_ID=13 -e MODULO=cxp -e EGRESO_ID=7 ewoa_testing_django \\
    python /app/scripts/prueba_reversion_contabilidad_empresa.py

  docker exec -e EMPRESA_ID=13 -e MODULO=pos_ingreso -e RECIBO_ID=115 ewoa_testing_django \\
    python /app/scripts/prueba_reversion_contabilidad_empresa.py

  # Todos los módulos en secuencia (usa IDs por defecto empresa 13)
  docker exec -e EMPRESA_ID=13 -e MODULO=todos ewoa_testing_django \\
    python /app/scripts/prueba_reversion_contabilidad_empresa.py

Variables:
  MODULO=inventory|cxc|cxp|pos_ingreso|pos_egreso|todos
  SKIP_CONTABILIZAR=1  — no contabiliza; exige origen ya INTERFAZADO con DocumentoCt activo
  DOCUMENTO_ID, RECIBO_ID, EGRESO_ID, DOCUMENTO_FUENTE_ITEM, TIPO_DOC_ID (inventario)
  OBLIG_DOC_ID, CAJA_ID, TIPO_COMP_CXC_ID, TIPO_COMP_CXP_ID, CUENTA_BANCO_ID, CUENTA_CXP_ID
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import django

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")
django.setup()

from django.contrib.auth import get_user_model
from django.db import connections, transaction
from django.utils import timezone

from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_REVERTIR_CONTABILIDAD,
    MOMENTO_CERRAR,
    ORIGEN_CXC,
    ORIGEN_CXP,
    ORIGEN_INVENTORY,
    ORIGEN_POS,
    TIPO_RECIBO_POS_EGRESO,
    TIPO_RECIBO_POS_INGRESO,
    stream_contabilidad,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_anulado_item import DocumentoCtAnuladoItem
from ewoa.contabilidad.models.documento_ct_item import DocumentoCtItem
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
from ewoa.cxc.services.recibo_cxc_service import ReciboCxcService
from ewoa.cxc.services.recibo_interfaz_contabilidad_service import (
    ReciboInterfazContabilidadService,
)
from ewoa.cxp.models.egreso_pago import EgresoPago
from ewoa.cxp.models.egreso_pago import EstadoInterfazContabilidadChoices as EstadoIfCxp
from ewoa.cxp.services.comprobante_egreso_cxp_service import ComprobanteEgresoCxpService
from ewoa.cxp.services.egreso_interfaz_contabilidad_service import (
    EgresoInterfazContabilidadService,
)
from ewoa.cxp.utils.interfaz_contabilidad import tipo_egreso_cxp_payload
from ewoa.inventory.models.documentos import Documento, DocumentoItem
from ewoa.inventory.models.documentos import (
    EstadoInterfazContabilidadChoices as EstadoIfInv,
)
from ewoa.inventory.services.documento_interfaz_contabilidad_service import (
    DocumentoInterfazContabilidadService,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.pos.models.recibos_ingreso_egreso import (
    EstadoInterfazContabilidadChoices as EstadoIfPos,
    PosReciboEgreso,
    PosReciboIngreso,
)
from ewoa.pos.services.pos_recibo_interfaz_contabilidad_service import (
    PosReciboInterfazContabilidadService,
)
from ewoa.pos.services.recibo_egreso_services import PosReciboEgresoService
from ewoa.pos.services.recibo_ingreso_services import PosReciboIngresoService

EMPRESA_ID = int(os.environ.get("EMPRESA_ID", "13"))
MODULO = os.environ.get("MODULO", "inventory").strip().lower()
SKIP_CONTABILIZAR = os.environ.get("SKIP_CONTABILIZAR", "").strip() in ("1", "true", "yes")
USER_ID = os.environ.get("USER_ID")

DOCUMENTO_ID = int(os.environ.get("DOCUMENTO_ID", "1676"))
DOCUMENTO_FUENTE_ITEM = int(os.environ.get("DOCUMENTO_FUENTE_ITEM", "1677"))
TIPO_DOC_ID = int(os.environ.get("TIPO_DOC_ID", "4"))
RECIBO_CXC_ID = int(os.environ.get("RECIBO_ID", os.environ.get("RECIBO_CXC_ID", "64")))
EGRESO_CXP_ID = int(os.environ.get("EGRESO_ID", os.environ.get("EGRESO_CXP_ID", "7")))
OBLIG_DOC_CXP_ID = int(os.environ.get("OBLIG_DOC_ID", "248"))
RECIBO_POS_INGRESO_ID = int(
    os.environ.get("RECIBO_POS_INGRESO_ID", os.environ.get("RECIBO_POS_ID", "115"))
)
RECIBO_POS_EGRESO_ID = int(os.environ.get("RECIBO_POS_EGRESO_ID", "59"))
CAJA_ID = int(os.environ.get("CAJA_ID", "84"))
CUENTA_BANCO_ID = int(os.environ.get("CUENTA_BANCO_ID", "89"))
CUENTA_CXP_ID = int(os.environ.get("CUENTA_CXP_ID", "89"))
TIPO_COMP_CXC_ID = int(os.environ.get("TIPO_COMP_CXC_ID", "13"))
TIPO_COMP_CXP_ID = int(os.environ.get("TIPO_COMP_CXP_ID", "20"))


def _flush_on_commit(callbacks: list) -> None:
    for cb in callbacks:
        cb()
    print(f"[on_commit] ejecutados {len(callbacks)} callback(s)")


def _consumir_eventos() -> int:
    procesados = ContabilidadEventConsumerService.process_batch(count=20)
    if procesados == 0:
        stream = stream_contabilidad()
        group = consumer_group_contabilidad()
        consumer = consumer_name_contabilidad()
        for msg in EventConsumer.read_pending(stream, group, consumer, count=30, block_ms=1):
            try:
                ContabilidadEventConsumerService.handle_envelope(msg.envelope)
                EventConsumer.ack(stream, group, msg.message_id)
                procesados += 1
            except Exception as exc:
                print(f"[consumidor] fallo pendiente {msg.message_id}: {exc}")
    return procesados


def _resolver_usuario():
    User = get_user_model()
    if USER_ID:
        user = User.objects.get(pk=int(USER_ID))
    else:
        user = User.objects.filter(is_active=True).order_by("id").first()
        if user is None:
            raise SystemExit("No hay usuario activo.")
    user.empresa_id = EMPRESA_ID  # type: ignore[attr-defined]
    return user


def _atomic_on_commit(db_alias: str, fn):
    callbacks: list = []
    original_on_commit = transaction.on_commit

    def _capture_on_commit(func, using=None):
        callbacks.append(func)

    transaction.on_commit = _capture_on_commit  # type: ignore[method-assign]
    try:
        with transaction.atomic(using=db_alias):
            result = fn()
    finally:
        transaction.on_commit = original_on_commit  # type: ignore[method-assign]
    _flush_on_commit(callbacks)
    return result


def _encolar_y_procesar(
    db_alias: str,
    user,
    encolar_fn,
    obj,
    label: str,
    correlation_id: str,
    ct_lookup: dict,
) -> DocumentoCt | None:
    existing = (
        EventoCola.objects.using(db_alias)
        .filter(tenant_id=EMPRESA_ID, correlation_id=correlation_id)
        .first()
    )
    ct_previo = DocumentoCt.objects.using(db_alias).filter(**ct_lookup).first()
    if existing and int(existing.estado) == 3 and ct_previo is not None and not ct_previo.anulado:
        print(f"[{label}] ya contabilizado evento={existing.pk} DocumentoCt={ct_previo.pk}")
    else:
        out = _atomic_on_commit(
            db_alias,
            lambda: encolar_fn(user, obj),
        )
        print(f"[{label}] encolar:", out)
        if not out.get("encolado"):
            raise SystemExit(f"No se encoló {label}: {out}")

    n = _consumir_eventos()
    print(f"[{label}] consumidor contabilizar procesados={n}")
    return DocumentoCt.objects.using(db_alias).filter(**ct_lookup).first()


def _preparar_inventario(db_alias: str) -> None:
    now = timezone.now()
    if not DocumentoItem.objects.using(db_alias).filter(documento_id=DOCUMENTO_ID).exists():
        with connections[db_alias].cursor() as c:
            c.execute(
                """
                INSERT INTO inm_documento_item (
                    documento_id, numero_item, bodega_id, producto_id, centro_costo_id,
                    tercero_id, cantidad, costo_unitario, precio_unitario, descuento_porcentaje,
                    descuento_valor, impuesto_iva_id, impuesto_inc_id, tot_valor_total,
                    tot_base, tot_valor_iva, tot_base_inc, tot_valor_inc, tot_descuento,
                    tot_gran_total, observaciones, created_at, updated_at
                )
                SELECT
                    %s, 1, bodega_id, producto_id, centro_costo_id,
                    tercero_id, cantidad, costo_unitario, precio_unitario, descuento_porcentaje,
                    descuento_valor, impuesto_iva_id, impuesto_inc_id, tot_valor_total,
                    tot_base, tot_valor_iva, tot_base_inc, tot_valor_inc, tot_descuento,
                    tot_gran_total, observaciones, NOW(), NOW()
                FROM inm_documento_item
                WHERE documento_id = %s
                ORDER BY numero_item
                LIMIT 1
                """,
                [DOCUMENTO_ID, DOCUMENTO_FUENTE_ITEM],
            )
        fuente = Documento.objects.using(db_alias).only(
            "tot_gran_total", "tot_valor_iva", "tot_descuento"
        ).get(pk=DOCUMENTO_FUENTE_ITEM)
        Documento.objects.using(db_alias).filter(pk=DOCUMENTO_ID).update(
            tot_gran_total=fuente.tot_gran_total,
            tot_valor_iva=fuente.tot_valor_iva,
            tot_descuento=fuente.tot_descuento,
        )
        print(f"[prep-inv] ítem copiado {DOCUMENTO_FUENTE_ITEM} → {DOCUMENTO_ID}")

    with connections[db_alias].cursor() as c:
        c.execute(
            """
            UPDATE inp_tipo_documento
            SET es_documento_electronico = false, modo_interfaz_contabilidad = 1
            WHERE id = (SELECT tipo_de_documento_id FROM inm_documento WHERE id = %s)
            """,
            [DOCUMENTO_ID],
        )
        c.execute(
            "UPDATE inp_tipo_documento SET modo_interfaz_contabilidad = 1 WHERE id = %s",
            [TIPO_DOC_ID],
        )
        c.execute(
            """
            INSERT INTO ttp_forma_pago_cuenta_contable
                (forma_pago_id, clase_documento, cuenta_contable_id, activo, created_at, updated_at)
            SELECT 3, 1, 529, true, %s, %s
            WHERE NOT EXISTS (
                SELECT 1 FROM ttp_forma_pago_cuenta_contable
                WHERE forma_pago_id = 3 AND clase_documento = 1
            )
            """,
            [now, now],
        )
        c.execute(
            """
            UPDATE inm_documento
            SET estado_edicion = 1,
                estado_interfaz_contabilidad = 0,
                anulado = false
            WHERE id = %s
            """,
            [DOCUMENTO_ID],
        )
        c.execute(
            """
            UPDATE inp_producto SET tipo_inventario_id = 2
            WHERE id IN (
                SELECT producto_id FROM inm_documento_item WHERE documento_id = %s
            )
            AND (tipo_inventario_id IS NULL OR tipo_inventario_id = 0)
            """,
            [DOCUMENTO_ID],
        )
    print(f"[prep-inv] doc {DOCUMENTO_ID} listo para contabilizar/anular")


def _preparar_cxc_cxp(db_alias: str) -> None:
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
            UPDATE ccm_recibo_caja
            SET estado_interfaz_contabilidad = 0, anulado = false
            WHERE id = %s
            """,
            [RECIBO_CXC_ID],
        )
        c.execute(
            """
            UPDATE cpm_egreso_pago
            SET estado_interfaz_contabilidad = 0, anulado = false
            WHERE id = %s
            """,
            [EGRESO_CXP_ID],
        )

    egreso = EgresoPago.objects.using(db_alias).get(pk=EGRESO_CXP_ID)
    total_banco = sum(
        Decimal(str(v))
        for v in egreso.cuentas_bancarias.values_list("valor_pagado", flat=True)
    )
    if total_banco > 0:
        with connections[db_alias].cursor() as c:
            c.execute(
                """
                INSERT INTO inm_documento_cxp
                    (documento_id, forma_de_pago_id, fecha_vencimiento,
                     valor_obligacion, valor_notas_debito, valor_notas_credito, saldo,
                     created_at, updated_at)
                SELECT %s, 2, %s, %s, 0, 0, %s, %s, %s
                WHERE NOT EXISTS (
                    SELECT 1 FROM inm_documento_cxp WHERE documento_id = %s
                )
                """,
                [
                    OBLIG_DOC_CXP_ID,
                    date(2026, 6, 30),
                    total_banco,
                    total_banco,
                    now,
                    now,
                    OBLIG_DOC_CXP_ID,
                ],
            )
            c.execute(
                """
                UPDATE inm_documento_cxp
                SET saldo = %s, valor_obligacion = %s
                WHERE documento_id = %s
                """,
                [total_banco, total_banco, OBLIG_DOC_CXP_ID],
            )


def _verificar_reversion(
    *,
    label: str,
    ct: DocumentoCt | None,
    anulado: bool,
    estado_if: int,
    estado_sin_interfazar: int,
    correlation_id: str,
    db_alias: str,
) -> None:
    if not anulado:
        raise SystemExit(f"[{label}] falló: origen no quedó anulado.")
    if ct is None:
        raise SystemExit(f"[{label}] falló: no hay DocumentoCt vinculado.")
    ct.refresh_from_db(using=db_alias)
    if not ct.anulado:
        raise SystemExit(f"[{label}] falló: DocumentoCt {ct.pk} no está anulado.")
    if DocumentoCtItem.objects.using(db_alias).filter(documento=ct).exists():
        raise SystemExit(f"[{label}] falló: DocumentoCt {ct.pk} aún tiene ítems activos.")
    archivados = DocumentoCtAnuladoItem.objects.using(db_alias).filter(
        documento=ct,
    ).count()
    if archivados == 0:
        raise SystemExit(f"[{label}] falló: sin ítems archivados en DocumentoCtAnuladoItem.")
    if estado_if != int(estado_sin_interfazar):
        raise SystemExit(
            f"[{label}] falló: estado_interfaz={estado_if}, "
            f"esperado {estado_sin_interfazar} (SIN_INTERFAZAR)."
        )

    evento = (
        EventoCola.objects.using(db_alias)
        .filter(
            tenant_id=EMPRESA_ID,
            event_type=EVENT_REVERTIR_CONTABILIDAD,
            correlation_id=correlation_id,
        )
        .order_by("-id")
        .first()
    )
    print(
        f"[{label}] OK — DocumentoCt={ct.pk} anulado=True, "
        f"archivados={archivados}, "
        f"evento_reversion={evento.pk if evento else None} estado={getattr(evento, 'estado', None)}"
    )


def _probar_inventario(db_alias: str, user) -> None:
    label = "inventory"
    correlation_rev = f"rev-{ORIGEN_INVENTORY}-{DOCUMENTO_ID}"
    ct_lookup = {"documento_inv_origen_id": DOCUMENTO_ID}

    doc = Documento.objects.using(db_alias).select_related("tipo_de_documento").get(
        pk=DOCUMENTO_ID
    )
    if doc.anulado:
        raise SystemExit(
            f"Documento {DOCUMENTO_ID} ya está anulado. Use otro DOCUMENTO_ID."
        )

    if not SKIP_CONTABILIZAR:
        _preparar_inventario(db_alias)
        doc.refresh_from_db(using=db_alias)
        if doc.estado_interfaz_contabilidad != int(EstadoIfInv.INTERFAZADO):
            _encolar_y_procesar(
                db_alias,
                user,
                lambda u, d: DocumentoInterfazContabilidadService.encolar_si_aplica(
                    u, d, momento=MOMENTO_CERRAR
                ),
                doc,
                f"{label}-contab",
                f"inv-doc-{DOCUMENTO_ID}-{MOMENTO_CERRAR}",
                ct_lookup,
            )
            doc.refresh_from_db(using=db_alias)

    ct = DocumentoCt.objects.using(db_alias).filter(**ct_lookup).first()
    if ct is None or ct.anulado:
        raise SystemExit(
            f"[{label}] requiere DocumentoCt activo. "
            "Quite SKIP_CONTABILIZAR o use un documento no revertido."
        )
    if doc.estado_interfaz_contabilidad != int(EstadoIfInv.INTERFAZADO):
        Documento.objects.using(db_alias).filter(pk=DOCUMENTO_ID).update(
            estado_interfaz_contabilidad=EstadoIfInv.INTERFAZADO,
        )
        doc.refresh_from_db(using=db_alias, fields=["estado_interfaz_contabilidad"])
        print(f"[{label}] estado_interfaz alineado a INTERFAZADO (CT {ct.pk} activo)")

    print(f"[{label}] anulando documento {DOCUMENTO_ID}...")
    _atomic_on_commit(
        db_alias,
        lambda: DocumentoService.anular_documento(user, DOCUMENTO_ID),
    )

    n = _consumir_eventos()
    print(f"[{label}] consumidor reversión procesados={n}")

    doc.refresh_from_db(using=db_alias)
    ct = DocumentoCt.objects.using(db_alias).filter(**ct_lookup).first()
    _verificar_reversion(
        label=label,
        ct=ct,
        anulado=doc.anulado,
        estado_if=doc.estado_interfaz_contabilidad,
        estado_sin_interfazar=EstadoIfInv.SIN_INTERFAZAR,
        correlation_id=correlation_rev,
        db_alias=db_alias,
    )


def _probar_cxc(db_alias: str, user) -> None:
    label = "cxc"
    correlation_rev = f"rev-{ORIGEN_CXC}-{RECIBO_CXC_ID}"
    ct_lookup = {"recibo_origen_id": RECIBO_CXC_ID}

    recibo = ReciboCaja.objects.using(db_alias).get(pk=RECIBO_CXC_ID)
    if recibo.anulado:
        raise SystemExit(f"Recibo CxC {RECIBO_CXC_ID} ya anulado. Use otro RECIBO_ID.")

    if not SKIP_CONTABILIZAR:
        _preparar_cxc_cxp(db_alias)
        recibo.refresh_from_db(using=db_alias)
        if recibo.estado_interfaz_contabilidad != int(EstadoIfCxc.INTERFAZADO):
            lineas = MotorReglasCxcV1.generar_lineas(recibo)
            print(f"[{label}] motor {len(lineas)} línea(s)")
            _encolar_y_procesar(
                db_alias,
                user,
                ReciboInterfazContabilidadService.encolar_si_aplica,
                recibo,
                f"{label}-contab",
                f"cxc-{recibo.tipo_documento_recibo}-{RECIBO_CXC_ID}",
                ct_lookup,
            )
            recibo.refresh_from_db(using=db_alias)

    ct = DocumentoCt.objects.using(db_alias).filter(**ct_lookup).first()
    if ct is None or ct.anulado:
        raise SystemExit(f"[{label}] requiere DocumentoCt activo.")

    if recibo.estado_interfaz_contabilidad != int(EstadoIfCxc.INTERFAZADO):
        ReciboCaja.objects.using(db_alias).filter(pk=RECIBO_CXC_ID).update(
            estado_interfaz_contabilidad=EstadoIfCxc.INTERFAZADO,
        )
        recibo.refresh_from_db(using=db_alias, fields=["estado_interfaz_contabilidad"])
        print(f"[{label}] estado_interfaz alineado a INTERFAZADO (CT {ct.pk} activo)")

    print(f"[{label}] anulando recibo {RECIBO_CXC_ID}...")
    _atomic_on_commit(
        db_alias,
        lambda: ReciboCxcService().anular_recibo(user, RECIBO_CXC_ID, "prueba E2E reversión"),
    )

    n = _consumir_eventos()
    print(f"[{label}] consumidor reversión procesados={n}")

    recibo.refresh_from_db(using=db_alias)
    ct = DocumentoCt.objects.using(db_alias).filter(**ct_lookup).first()
    _verificar_reversion(
        label=label,
        ct=ct,
        anulado=recibo.anulado,
        estado_if=recibo.estado_interfaz_contabilidad,
        estado_sin_interfazar=EstadoIfCxc.SIN_INTERFAZAR,
        correlation_id=correlation_rev,
        db_alias=db_alias,
    )


def _probar_cxp(db_alias: str, user) -> None:
    label = "cxp"
    correlation_rev = f"rev-{ORIGEN_CXP}-{EGRESO_CXP_ID}"
    ct_lookup = {"comp_egreso_origen_id": EGRESO_CXP_ID}

    egreso = EgresoPago.objects.using(db_alias).get(pk=EGRESO_CXP_ID)
    if egreso.anulado:
        raise SystemExit(f"Egreso CxP {EGRESO_CXP_ID} ya anulado. Use otro EGRESO_ID.")

    if not SKIP_CONTABILIZAR:
        _preparar_cxc_cxp(db_alias)
        egreso.refresh_from_db(using=db_alias)
        if egreso.estado_interfaz_contabilidad != int(EstadoIfCxp.INTERFAZADO):
            lineas = MotorReglasCxpV1.generar_lineas(egreso)
            print(f"[{label}] motor {len(lineas)} línea(s)")
            _encolar_y_procesar(
                db_alias,
                user,
                EgresoInterfazContabilidadService.encolar_si_aplica,
                egreso,
                f"{label}-contab",
                f"cxp-{tipo_egreso_cxp_payload(egreso.tipo_documento_egreso)}-{EGRESO_CXP_ID}",
                ct_lookup,
            )
            egreso.refresh_from_db(using=db_alias)

    ct = DocumentoCt.objects.using(db_alias).filter(**ct_lookup).first()
    if ct is None or ct.anulado:
        raise SystemExit(f"[{label}] requiere DocumentoCt activo.")

    if egreso.estado_interfaz_contabilidad != int(EstadoIfCxp.INTERFAZADO):
        EgresoPago.objects.using(db_alias).filter(pk=EGRESO_CXP_ID).update(
            estado_interfaz_contabilidad=EstadoIfCxp.INTERFAZADO,
        )
        egreso.refresh_from_db(using=db_alias, fields=["estado_interfaz_contabilidad"])
        print(f"[{label}] estado_interfaz alineado a INTERFAZADO (CT {ct.pk} activo)")

    print(f"[{label}] anulando egreso {EGRESO_CXP_ID}...")
    _atomic_on_commit(
        db_alias,
        lambda: ComprobanteEgresoCxpService.anular(user, EGRESO_CXP_ID),
    )

    n = _consumir_eventos()
    print(f"[{label}] consumidor reversión procesados={n}")

    egreso.refresh_from_db(using=db_alias)
    ct = DocumentoCt.objects.using(db_alias).filter(**ct_lookup).first()
    _verificar_reversion(
        label=label,
        ct=ct,
        anulado=egreso.anulado,
        estado_if=egreso.estado_interfaz_contabilidad,
        estado_sin_interfazar=EstadoIfCxp.SIN_INTERFAZAR,
        correlation_id=correlation_rev,
        db_alias=db_alias,
    )


def _probar_pos(db_alias: str, user, tipo_recibo_pos: str) -> None:
    recibo_pos_id = (
        RECIBO_POS_INGRESO_ID
        if tipo_recibo_pos == TIPO_RECIBO_POS_INGRESO
        else RECIBO_POS_EGRESO_ID
    )
    if tipo_recibo_pos == TIPO_RECIBO_POS_INGRESO:
        label = "pos_ingreso"
        recibo = PosReciboIngreso.objects.using(db_alias).get(pk=recibo_pos_id)
        ct_lookup = {"pos_recibo_ingreso_origen_id": recibo_pos_id}
        correlation_rev = f"rev-{ORIGEN_POS}-{TIPO_RECIBO_POS_INGRESO}-{recibo_pos_id}"
        encolar_fn = PosReciboInterfazContabilidadService.encolar_si_aplica
        anular_fn = lambda: PosReciboIngresoService.anular_recibo(
            user, recibo_pos_id, {"motivo": "prueba E2E reversión"}
        )
    else:
        label = "pos_egreso"
        recibo = PosReciboEgreso.objects.using(db_alias).get(pk=recibo_pos_id)
        ct_lookup = {"pos_recibo_egreso_origen_id": recibo_pos_id}
        correlation_rev = f"rev-{ORIGEN_POS}-{TIPO_RECIBO_POS_EGRESO}-{recibo_pos_id}"
        encolar_fn = PosReciboInterfazContabilidadService.encolar_si_aplica
        anular_fn = lambda: PosReciboEgresoService.anular_recibo(
            user, recibo_pos_id, {"motivo": "prueba E2E reversión"}
        )

    if recibo.anulado:
        raise SystemExit(
            f"Recibo POS {recibo_pos_id} ya anulado. Use otro RECIBO_POS_*_ID."
        )

    if not SKIP_CONTABILIZAR and recibo.estado_interfaz_contabilidad != int(
        EstadoIfPos.INTERFAZADO
    ):
        script_pos = ROOT / "scripts" / "prueba_puente_contabilidad_pos_empresa.py"
        tipo_cli = (
            TIPO_RECIBO_POS_INGRESO
            if tipo_recibo_pos == TIPO_RECIBO_POS_INGRESO
            else TIPO_RECIBO_POS_EGRESO
        )
        print(f"[{label}] contabilizando vía {script_pos.name}...")
        subprocess.run(
            [
                sys.executable,
                str(script_pos),
            ],
            env={
                **os.environ,
                "EMPRESA_ID": str(EMPRESA_ID),
                "TIPO": tipo_cli,
                "RECIBO_ID": str(recibo_pos_id),
            },
            check=True,
        )
        recibo.refresh_from_db(using=db_alias)

    ct = DocumentoCt.objects.using(db_alias).filter(**ct_lookup).first()
    if ct is None or ct.anulado:
        raise SystemExit(
            f"[{label}] requiere DocumentoCt activo (ejecute antes "
            "scripts/prueba_puente_contabilidad_pos_empresa.py o quite SKIP_CONTABILIZAR)."
        )

    if recibo.estado_interfaz_contabilidad != int(EstadoIfPos.INTERFAZADO):
        type(recibo).objects.using(db_alias).filter(pk=recibo_pos_id).update(
            estado_interfaz_contabilidad=EstadoIfPos.INTERFAZADO,
        )
        recibo.refresh_from_db(using=db_alias, fields=["estado_interfaz_contabilidad"])
        print(f"[{label}] estado_interfaz alineado a INTERFAZADO (CT {ct.pk} activo)")

    print(f"[{label}] anulando recibo POS {recibo_pos_id}...")
    _atomic_on_commit(db_alias, anular_fn)

    n = _consumir_eventos()
    print(f"[{label}] consumidor reversión procesados={n}")

    recibo.refresh_from_db(using=db_alias)
    ct = DocumentoCt.objects.using(db_alias).filter(**ct_lookup).first()
    _verificar_reversion(
        label=label,
        ct=ct,
        anulado=recibo.anulado,
        estado_if=recibo.estado_interfaz_contabilidad,
        estado_sin_interfazar=EstadoIfPos.SIN_INTERFAZAR,
        correlation_id=correlation_rev,
        db_alias=db_alias,
    )


def _ejecutar_modulo(modulo: str, db_alias: str, user) -> None:
    if modulo == "inventory":
        _probar_inventario(db_alias, user)
    elif modulo == "cxc":
        _probar_cxc(db_alias, user)
    elif modulo == "cxp":
        _probar_cxp(db_alias, user)
    elif modulo == "pos_ingreso":
        _probar_pos(db_alias, user, TIPO_RECIBO_POS_INGRESO)
    elif modulo == "pos_egreso":
        _probar_pos(db_alias, user, TIPO_RECIBO_POS_EGRESO)
    else:
        raise SystemExit(f"MODULO no soportado: {modulo}")


def main() -> None:
    if MODULO == "todos":
        script = Path(__file__).resolve()
        extras = {
            "inventory": {},
            "cxc": {},
            "cxp": {},
            "pos_ingreso": {"RECIBO_ID": str(RECIBO_POS_INGRESO_ID)},
            "pos_egreso": {"RECIBO_ID": str(RECIBO_POS_EGRESO_ID)},
        }
        for sub, extra_env in extras.items():
            print(f"\n{'=' * 60}\n>>> MODULO={sub}\n{'=' * 60}")
            env = {**os.environ, "MODULO": sub, **extra_env}
            subprocess.run([sys.executable, str(script)], env=env, check=True)
        print("\n=== TODAS LAS REVERSIONES OK ===")
        return

    modulos_validos = ("inventory", "cxc", "cxp", "pos_ingreso", "pos_egreso")
    if MODULO not in modulos_validos:
        raise SystemExit(f"MODULO debe ser uno de: {', '.join(modulos_validos)}, todos")

    print(
        f"=== Prueba reversión contabilidad empresa {EMPRESA_ID} "
        f"modulo={MODULO} skip_contabilizar={SKIP_CONTABILIZAR} ==="
    )
    ping_events_redis()
    print("[redis] OK")

    if not empresa_tiene_modulo_contabilidad(EMPRESA_ID):
        raise SystemExit("La empresa no tiene módulo Contabilidad en el plan activo.")

    db_alias = get_company_db_name(EMPRESA_ID)
    if not db_alias:
        raise SystemExit("No se resolvió alias de BD tenant.")

    set_current_db_name(db_alias)
    try:
        user = _resolver_usuario()
        _ejecutar_modulo(MODULO, db_alias, user)
        print(f"=== PRUEBA REVERSIÓN OK (modulo={MODULO}) ===")
    finally:
        clear_current_db_name()


if __name__ == "__main__":
    main()
