"""
Crea N documentos (duplicando plantilla), paga y consume cola contabilidad IA.

Uso en testing2:
  docker exec -i ewoa_testing2_django python manage.py shell \\
    < scripts/crear_docs_ia_prueba_empresa.py

Variables de entorno (opcional):
  EMPRESA_ID=13
  CANTIDAD=10
  PLANTILLA_DOC_ID=<id>  — si no, elige último FEP con ítems
"""

from __future__ import annotations

import os
import time
import traceback
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from ewoa.contabilidad.models.contabilidad_ia_por_revisar import (
    ContabilidadIaPorRevisar,
)
from ewoa.contabilidad.models.contabilidad_metodo_ia import ContabilidadMetodoIa
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.constants.eventos_contabilidad import stream_contabilidad
from ewoa.contabilidad.services.contabilidad_event_consumer_service import (
    ContabilidadEventConsumerService,
    consumer_group_contabilidad,
    consumer_name_contabilidad,
)
from ewoa.core.middleware import clear_current_db_name, set_current_db_name, set_current_user
from ewoa.core.models.evento_cola import EventoCola
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.queue import ping_events_redis
from ewoa.core.queue.consumer import EventConsumer
from ewoa.core.routers import ensure_company_database
from ewoa.inventory.models.documentos import Documento, EstadoInterfazContabilidadChoices
from ewoa.inventory.services.documento_services import DocumentoService

EMPRESA_ID = int(os.environ.get("EMPRESA_ID", "13"))
CANTIDAD = int(os.environ.get("CANTIDAD", "10"))
PLANTILLA_DOC_ID = os.environ.get("PLANTILLA_DOC_ID", "").strip()
MARCA = "[AUTO-EXCLUIDO-CONTAB-IA-SIN-DETALLE]"


def _setup():
    user_model = get_user_model()
    empresa = SuscriptorEmpresa.objects.get(pk=EMPRESA_ID)
    db = ensure_company_database(empresa)
    if not db:
        raise RuntimeError(f"Sin BD tenant empresa {EMPRESA_ID}")
    set_current_db_name(db)
    user = user_model.objects.filter(empresa_id=EMPRESA_ID, is_active=True).first()
    if not user:
        user = user_model.objects.filter(is_superuser=True, is_active=True).first()
    user.empresa_id = EMPRESA_ID
    set_current_user(user)
    return user, db


def _plantilla_id() -> int:
    if PLANTILLA_DOC_ID:
        return int(PLANTILLA_DOC_ID)
    doc = (
        Documento.objects.filter(
            tipo_de_documento__codigo="FEP",
            documentos_items__isnull=False,
            anulado=False,
        )
        .exclude(observaciones__icontains=MARCA)
        .distinct()
        .order_by("-id")
        .values_list("id", flat=True)
        .first()
    )
    if not doc:
        raise RuntimeError("No hay FEP con ítems para usar como plantilla.")
    return int(doc)


def _flush_on_commit(callbacks: list) -> None:
    for cb in callbacks:
        cb()


def _pagar_y_encolar(user, doc_id: int) -> None:
    doc = Documento.objects.get(pk=doc_id)
    total = doc.tot_gran_total
    if total is None or Decimal(str(total)) <= 0:
        raise ValueError(f"doc {doc_id} total inválido: {total}")
    forma_id = doc.forma_de_pago_id or 3
    callbacks: list = []
    original = transaction.on_commit

    def _capture(func, using=None):
        callbacks.append(func)

    transaction.on_commit = _capture  # type: ignore[method-assign]
    try:
        with transaction.atomic():
            DocumentoService.pagar_documento(
                user,
                doc_id,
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
        transaction.on_commit = original  # type: ignore[method-assign]
    _flush_on_commit(callbacks)


def _consumir_lote(max_msgs: int = 30) -> int:
    procesados = ContabilidadEventConsumerService.process_batch(count=max_msgs)
    if procesados >= max_msgs:
        return procesados
    stream = stream_contabilidad()
    group = consumer_group_contabilidad()
    consumer = consumer_name_contabilidad()
    restante = max_msgs - procesados
    for msg in EventConsumer.read_pending(
        stream, group, consumer, count=restante, block_ms=1
    ):
        try:
            ContabilidadEventConsumerService.handle_envelope(msg.envelope)
            EventConsumer.ack(stream, group, msg.message_id)
            procesados += 1
        except Exception as exc:
            print(f"  [consumidor] fallo {msg.message_id}: {exc}")
    return procesados


def _resultado_doc(doc_id: int) -> dict:
    doc = Documento.objects.filter(pk=doc_id).first()
    ct = DocumentoCt.objects.filter(documento_inv_origen_id=doc_id).first()
    por_rev = (
        ContabilidadIaPorRevisar.objects.filter(
            documento_id=doc_id, resuelto=False
        )
        .order_by("-id")
        .first()
    )
    evento = (
        EventoCola.objects.filter(referencia_id=doc_id)
        .order_by("-id")
        .first()
    )
    return {
        "doc_id": doc_id,
        "prefijo_num": (
            f"{doc.prefijo} {doc.numero_documento}" if doc else "?"
        ),
        "interfaz": getattr(doc, "estado_interfaz_contabilidad", None),
        "ct_id": ct.pk if ct else None,
        "por_revisar": (por_rev.pregunta_al_contador[:80] if por_rev else None),
        "evento_estado": evento.estado if evento else None,
        "ok": ct is not None
        and doc is not None
        and doc.estado_interfaz_contabilidad
        == int(EstadoInterfazContabilidadChoices.INTERFAZADO),
    }


def main() -> None:
    print(
        f"=== crear_docs_ia_prueba empresa={EMPRESA_ID} "
        f"cantidad={CANTIDAD} ==="
    )
    ping_events_redis()
    user, _db = _setup()
    cfg = ContabilidadMetodoIa.obtener_o_crear()
    print(f"[config] metodo_ia={cfg.metodo} umbral={cfg.umbral}")
    plantilla = _plantilla_id()
    origen = Documento.objects.select_related("tipo_de_documento").get(pk=plantilla)
    print(
        f"[plantilla] id={plantilla} {origen.tipo_de_documento.codigo} "
        f"{origen.prefijo}-{origen.numero_documento} total={origen.tot_gran_total}"
    )

    creados: list[int] = []
    base_num = int(time.time()) % 900_000_000 + 100_000_000
    fecha = timezone.localdate().isoformat()

    for i in range(CANTIDAD):
        numero = str(base_num + i)
        obs = f"[PRUEBA-IA-AUTO {fecha} #{i + 1}]"
        try:
            dup = DocumentoService.duplicar_documento(
                user,
                plantilla,
                {
                    "fecha": fecha,
                    "numero_documento": numero,
                    "observaciones": obs,
                },
            )
            doc_id = int(dup["data"]["id"])
            creados.append(doc_id)
            _pagar_y_encolar(user, doc_id)
            print(f"  creado+pago doc_id={doc_id} num={numero}")
        except Exception as exc:
            print(f"  FAIL iter={i + 1}: {exc}")
            traceback.print_exc()

    consumidos = _consumir_lote(max_msgs=max(20, len(creados) * 3))
    print(f"[consumidor] mensajes={consumidos}")

    ok = 0
    fallos = 0
    for doc_id in creados:
        res = _resultado_doc(doc_id)
        marca = "OK" if res["ok"] else "FAIL"
        if res["ok"]:
            ok += 1
        else:
            fallos += 1
        print(
            f"  [{marca}] doc={doc_id} {res['prefijo_num']} "
            f"ct={res['ct_id']} interfaz={res['interfaz']} "
            f"evento={res['evento_estado']} "
            f"por_rev={res['por_revisar']!r}"
        )

    print(f"FIN creados={len(creados)} ok={ok} fail={fallos}")
    clear_current_db_name()


main()
