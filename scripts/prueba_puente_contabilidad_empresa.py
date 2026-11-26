"""
Prueba E2E puente contabilidad inventario/facturación en empresa tenant.

  # Encolar al cerrar edición (momento cerrar)
  docker exec -e EMPRESA_ID=13 -e FLUJO=cerrar ewoa_testing_django \\
    python /app/scripts/prueba_puente_contabilidad_empresa.py

  # Pagar documento (momento pagar — flujo real HTTP/servicio)
  docker exec -e EMPRESA_ID=13 -e FLUJO=pagar -e DOCUMENTO_ID=1674 ewoa_testing_django \\
    python /app/scripts/prueba_puente_contabilidad_empresa.py

Variables:
  FLUJO=cerrar|pagar  — cerrar llama encolar_si_aplica(cerrar); pagar usa pagar_documento
  DOCUMENTO_ID, TIPO_DOC_ID, DOCUMENTO_FUENTE_ITEM (copia ítems si el doc no tiene)
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import django

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")
django.setup()

from django.contrib.auth import get_user_model
from django.db import connections, transaction
from django.utils import timezone

from ewoa.contabilidad.constants.eventos_contabilidad import MOMENTO_CERRAR, MOMENTO_PAGAR
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.services.contabilidad_event_consumer_service import (
    ContabilidadEventConsumerService,
    consumer_group_contabilidad,
    consumer_name_contabilidad,
)
from ewoa.contabilidad.constants.eventos_contabilidad import stream_contabilidad
from ewoa.core.queue.consumer import EventConsumer
from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.models.evento_cola import EventoCola
from ewoa.core.queue import ping_events_redis
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.core.utils.plan_modulo import empresa_tiene_modulo_contabilidad
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoItem,
    EstadoInterfazContabilidadChoices,
)
from ewoa.inventory.services.documento_interfaz_contabilidad_service import (
    DocumentoInterfazContabilidadService,
)
from ewoa.inventory.services.documento_services import DocumentoService

EMPRESA_ID = int(os.environ.get("EMPRESA_ID", "13"))
DOCUMENTO_ID = int(os.environ.get("DOCUMENTO_ID", "1676"))
DOCUMENTO_FUENTE_ITEM = int(os.environ.get("DOCUMENTO_FUENTE_ITEM", "1677"))
TIPO_DOC_ID = int(os.environ.get("TIPO_DOC_ID", "4"))
FLUJO = os.environ.get("FLUJO", "cerrar").strip().lower()
USER_ID = os.environ.get("USER_ID")


def _copiar_item_si_falta(db_alias: str) -> None:
    if DocumentoItem.objects.using(db_alias).filter(documento_id=DOCUMENTO_ID).exists():
        return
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
    print(f"[setup] ítem copiado (SQL) {DOCUMENTO_FUENTE_ITEM} → {DOCUMENTO_ID}")


def _preparar_datos(db_alias: str) -> None:
    now = timezone.now()
    _copiar_item_si_falta(db_alias)
    with connections[db_alias].cursor() as c:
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
            UPDATE inp_producto SET tipo_inventario_id = 2
            WHERE id IN (
                SELECT producto_id FROM inm_documento_item WHERE documento_id = %s
            )
            AND (tipo_inventario_id IS NULL OR tipo_inventario_id = 0)
            """,
            [DOCUMENTO_ID],
        )

    if FLUJO == "pagar":
        Documento.objects.using(db_alias).filter(pk=DOCUMENTO_ID).update(
            estado_edicion=0,
            estado_pago=0,
            estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.SIN_INTERFAZAR,
            anulado=False,
        )
        print("[setup] doc listo para pagar (edición abierta, sin pagar, sin interfazar)")
    else:
        with connections[db_alias].cursor() as c:
            c.execute(
                """
                UPDATE inm_documento
                SET estado_edicion = 1,
                    estado_interfaz_contabilidad = 0
                WHERE id = %s AND estado_interfaz_contabilidad <> 1
                """,
                [DOCUMENTO_ID],
            )
        print("[setup] doc listo para cerrar (edición cerrada, sin interfazar)")


def _resolver_usuario():
    User = get_user_model()
    if USER_ID:
        return User.objects.get(pk=int(USER_ID))
    user = User.objects.filter(is_active=True).order_by("id").first()
    if user is None:
        raise SystemExit("No hay usuario activo.")
    user.empresa_id = EMPRESA_ID  # type: ignore[attr-defined]
    return user


def _flush_on_commit(callbacks: list) -> None:
    for cb in callbacks:
        cb()
    print(f"[on_commit] ejecutados {len(callbacks)} callback(s)")


def _encolar_cerrar(db_alias: str, user, doc: Documento) -> dict:
    momento = MOMENTO_CERRAR
    correlation_id = f"inv-doc-{DOCUMENTO_ID}-{momento}"
    existing = (
        EventoCola.objects.using(db_alias)
        .filter(tenant_id=EMPRESA_ID, correlation_id=correlation_id)
        .first()
    )
    ct_previo = DocumentoCt.objects.using(db_alias).filter(
        documento_inv_origen_id=DOCUMENTO_ID
    ).first()
    if existing and int(existing.estado) == 3 and ct_previo is not None:
        print(f"[encolar] ya procesado (evento={existing.pk}, DocumentoCt={ct_previo.pk})")
        return {"aplica": True, "encolado": True, "evento_cola_id": existing.pk, "momento": momento}

    callbacks: list = []
    original_on_commit = transaction.on_commit

    def _capture_on_commit(func, using=None):
        callbacks.append(func)

    transaction.on_commit = _capture_on_commit  # type: ignore[method-assign]
    try:
        with transaction.atomic(using=db_alias):
            out = DocumentoInterfazContabilidadService.encolar_si_aplica(
                user, doc, momento=momento
            )
    finally:
        transaction.on_commit = original_on_commit  # type: ignore[method-assign]

    print("[encolar]", out)
    if not out.get("encolado"):
        raise SystemExit(f"No se encoló: {out}")
    _flush_on_commit(callbacks)
    return out


def _pagar_documento(db_alias: str, user, doc: Documento) -> dict:
    correlation_id = f"inv-doc-{DOCUMENTO_ID}-{MOMENTO_PAGAR}"
    existing = (
        EventoCola.objects.using(db_alias)
        .filter(tenant_id=EMPRESA_ID, correlation_id=correlation_id)
        .first()
    )
    ct_previo = DocumentoCt.objects.using(db_alias).filter(
        documento_inv_origen_id=DOCUMENTO_ID
    ).first()
    if existing and int(existing.estado) == 3 and ct_previo is not None:
        print(f"[pagar] ya procesado (evento={existing.pk}, DocumentoCt={ct_previo.pk})")
        return {
            "contabilidad": {
                "pagar": {"encolado": True, "evento_cola_id": existing.pk, "momento": MOMENTO_PAGAR},
                "cerrar": {"encolado": False},
            }
        }

    callbacks: list = []
    original_on_commit = transaction.on_commit

    def _capture_on_commit(func, using=None):
        callbacks.append(func)

    transaction.on_commit = _capture_on_commit  # type: ignore[method-assign]
    try:
        with transaction.atomic(using=db_alias):
            total = doc.tot_gran_total
            forma_id = doc.forma_de_pago_id or 3
            out = DocumentoService.pagar_documento(
                user,
                doc.id,
                {
                    "pagos": [
                        {
                            "forma_pago": forma_id,
                            "valor_pago": str(total),
                        }
                    ]
                },
            )
    finally:
        transaction.on_commit = original_on_commit  # type: ignore[method-assign]

    _flush_on_commit(callbacks)
    contab = out.get("data", {}).get("contabilidad", {})
    print("[pagar_documento] contabilidad:", contab)
    pagar = contab.get("pagar", {})
    if not pagar.get("encolado"):
        raise SystemExit(f"pagar_documento no encoló contabilidad: {contab}")
    if pagar.get("momento") != MOMENTO_PAGAR:
        raise SystemExit(f"Se esperaba momento={MOMENTO_PAGAR!r}, got {pagar!r}")
    return out


def _consumir_eventos() -> int:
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


def main() -> None:
    if FLUJO not in ("cerrar", "pagar"):
        raise SystemExit(f"FLUJO no soportado: {FLUJO} (use cerrar o pagar)")

    print(
        f"=== Prueba puente contabilidad empresa {EMPRESA_ID} "
        f"doc {DOCUMENTO_ID} flujo={FLUJO} ==="
    )
    ping_events_redis()
    print("[redis] OK")

    if not empresa_tiene_modulo_contabilidad(EMPRESA_ID):
        raise SystemExit("La empresa no tiene módulo Contabilidad en el plan activo.")

    db_alias = get_company_db_name(EMPRESA_ID)
    if not db_alias:
        raise SystemExit("No se resolvió alias de BD tenant.")

    _preparar_datos(db_alias)
    set_current_db_name(db_alias)
    try:
        user = _resolver_usuario()
        doc = Documento.objects.using(db_alias).select_related("tipo_de_documento").get(
            pk=DOCUMENTO_ID
        )
        print(
            f"[doc] tipo={doc.tipo_de_documento.codigo} "
            f"modo_ctb={doc.tipo_de_documento.modo_interfaz_contabilidad} "
            f"edicion={doc.estado_edicion} pago={doc.estado_pago} "
            f"estado_if={doc.estado_interfaz_contabilidad} total={doc.tot_gran_total}"
        )

        if FLUJO == "pagar":
            _pagar_documento(db_alias, user, doc)
            momento_esperado = MOMENTO_PAGAR
        else:
            _encolar_cerrar(db_alias, user, doc)
            momento_esperado = MOMENTO_CERRAR

        procesados = _consumir_eventos()
        print(f"[consumidor] mensajes procesados: {procesados}")

        doc.refresh_from_db(using=db_alias)
        eventos = list(
            EventoCola.objects.using(db_alias)
            .filter(referencia_id=DOCUMENTO_ID)
            .order_by("-id")
            .values("id", "estado", "ultimo_error", "correlation_id", "payload")[:5]
        )
        ct = DocumentoCt.objects.using(db_alias).filter(
            documento_inv_origen_id=DOCUMENTO_ID
        ).first()

        print("[eventos]", [
            {k: v for k, v in e.items() if k != "payload"}
            | ({"momento": (e.get("payload") or {}).get("momento")} if e.get("payload") else {})
            for e in eventos
        ])
        print(
            f"[resultado] doc.estado_interfaz_contabilidad={doc.estado_interfaz_contabilidad} "
            f"pago={doc.estado_pago}"
        )
        print(f"[resultado] DocumentoCt id={ct.pk if ct else None}")

        evento_pagar = next(
            (e for e in eventos if f"-{momento_esperado}" in (e.get("correlation_id") or "")),
            None,
        )
        if evento_pagar:
            print(f"[ok] evento {momento_esperado}: correlation={evento_pagar['correlation_id']}")

        if ct is None or doc.estado_interfaz_contabilidad != int(
            EstadoInterfazContabilidadChoices.INTERFAZADO
        ):
            raise SystemExit("Prueba fallida: no se generó asiento o estado no es interfazado.")
        print(f"=== PRUEBA OK (flujo={FLUJO}, momento={momento_esperado}) ===")
    finally:
        clear_current_db_name()


if __name__ == "__main__":
    main()
