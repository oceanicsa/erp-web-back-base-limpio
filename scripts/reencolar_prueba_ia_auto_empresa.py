"""
Revierte CT de docs marcados [PRUEBA-IA-AUTO …] y contabiliza de nuevo con IA.

No reutiliza ``inv-doc-{id}-pagar`` en outbox (unique constraint); llama al
servicio de contabilización en el mismo proceso (como recontabilizar IA).

Uso testing2:
  docker exec -i ewoa_testing2_django python manage.py shell \\
    < scripts/reencolar_prueba_ia_auto_empresa.py

Variables:
  EMPRESA_ID=13
  MARCA_PRUEBA=[PRUEBA-IA-AUTO   (prefijo en observaciones)
  DRY_RUN=0|1
"""

from __future__ import annotations

import os
import traceback

from django.contrib.auth import get_user_model

from ewoa.contabilidad.models.contabilidad_ia_auditoria import (
    ContabilidadIaAuditoria,
)
from ewoa.contabilidad.models.contabilidad_ia_por_revisar import (
    ContabilidadIaPorRevisar,
)
from ewoa.contabilidad.models.contabilidad_metodo_ia import ContabilidadMetodoIa
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.services.contabilidad_ia_auditoria_service import (
    ContabilidadIaAuditoriaService,
)
from ewoa.contabilidad.services.contabilizar_documento_service import (
    ContabilizarDocumentoService,
)
from ewoa.contabilidad.services.documento_ct_service import DocumentoCtService
from ewoa.core.middleware import clear_current_db_name, set_current_db_name, set_current_user
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.routers import ensure_company_database
from ewoa.inventory.models.documentos import (
    Documento,
    EstadoInterfazContabilidadChoices,
)

EMPRESA_ID = int(os.environ.get("EMPRESA_ID", "13"))
MARCA_PRUEBA = os.environ.get("MARCA_PRUEBA", "[PRUEBA-IA-AUTO").strip()
DRY_RUN = os.environ.get("DRY_RUN", "0").strip() in ("1", "true", "yes")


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
    return user


def _limpiar_cola_ia(doc_id: int) -> None:
    if DRY_RUN:
        return
    ContabilidadIaPorRevisar.objects.filter(
        origen="inventario",
        documento_id=doc_id,
    ).delete()
    ContabilidadIaAuditoria.objects.filter(
        origen="inventario",
        documento_inv_id=doc_id,
    ).delete()


def _revertir_doc(user, doc: Documento) -> str:
    ct = DocumentoCt.objects.filter(documento_inv_origen_id=doc.pk).first()
    if ct is None:
        if doc.estado_interfaz_contabilidad != (
            EstadoInterfazContabilidadChoices.INTERFAZADO
        ):
            return "sin_ct_ya_pendiente"
        doc.estado_interfaz_contabilidad = (
            EstadoInterfazContabilidadChoices.PENDIENTE_CONTABILIDAD
        )
        doc.save(update_fields=["estado_interfaz_contabilidad", "updated_at"])
        return "reset_estado_sin_ct"

    if DRY_RUN:
        return f"dry_run_ct={ct.pk}"

    DocumentoCtService.eliminar(user, ct)
    doc.refresh_from_db()
    doc.estado_interfaz_contabilidad = (
        EstadoInterfazContabilidadChoices.PENDIENTE_CONTABILIDAD
    )
    doc.save(update_fields=["estado_interfaz_contabilidad", "updated_at"])
    _limpiar_cola_ia(doc.pk)
    return f"ct_eliminado={ct.pk}"


def _contabilizar_ia(doc: Documento) -> dict:
    if DRY_RUN:
        return {"procesado": False, "motivo": "dry_run"}
    return ContabilizarDocumentoService.contabilizar_documento_inventario(
        doc,
        None,
    )


def _estado_doc(doc_id: int) -> dict:
    doc = Documento.objects.filter(pk=doc_id).first()
    ct = DocumentoCt.objects.filter(documento_inv_origen_id=doc_id).first()
    aud = ContabilidadIaAuditoriaService.ultima_por_documento_inventario(doc_id)
    cola = ContabilidadIaPorRevisar.objects.filter(
        origen="inventario",
        documento_id=doc_id,
        resuelto=False,
    ).first()
    ok_ia = (
        ct is not None
        and aud is not None
        and aud.exito
        and doc is not None
        and doc.estado_interfaz_contabilidad
        == int(EstadoInterfazContabilidadChoices.INTERFAZADO)
    )
    return {
        "ct_id": ct.pk if ct else None,
        "aud_exito": aud.exito if aud else None,
        "por_rev": (cola.pregunta_al_contador[:60] if cola else None),
        "interfaz": doc.estado_interfaz_contabilidad if doc else None,
        "ok_ia": ok_ia,
    }


def main() -> None:
    print(
        f"=== reencolar_prueba_ia_auto empresa={EMPRESA_ID} "
        f"marca={MARCA_PRUEBA!r} dry_run={DRY_RUN} ==="
    )
    user = _setup()
    cfg = ContabilidadMetodoIa.obtener_o_crear()
    print(f"[config] metodo={cfg.metodo} umbral={cfg.umbral}")
    if cfg.metodo != "ia":
        print("[warn] metodo no es ia; el worker usará parametrización.")

    docs = list(
        Documento.objects.filter(observaciones__icontains=MARCA_PRUEBA)
        .order_by("id")
        .select_related("tipo_de_documento")
    )
    print(f"documentos_marca={len(docs)}")
    if not docs:
        clear_current_db_name()
        return

    reverts = 0
    ok = 0
    por_rev = 0
    err = 0
    for doc in docs:
        doc = Documento.objects.select_related("tipo_de_documento").get(pk=doc.pk)
        rev = _revertir_doc(user, doc)
        if rev.startswith("ct_eliminado") or rev == "reset_estado_sin_ct":
            reverts += 1
        doc.refresh_from_db()
        _limpiar_cola_ia(doc.pk)
        try:
            res = _contabilizar_ia(doc)
            if res.get("procesado"):
                ok += 1
                tag = "OK"
            elif res.get("por_revisar"):
                por_rev += 1
                tag = "POR_REV"
            else:
                err += 1
                tag = "ERR"
            print(
                f"  [{tag}] doc={doc.pk} {doc.tipo_de_documento.codigo} "
                f"{doc.prefijo}-{doc.numero_documento} rev={rev} res={res}"
            )
        except Exception as exc:
            err += 1
            print(
                f"  [EXC] doc={doc.pk} rev={rev} {exc}"
            )
            traceback.print_exc()

    print(f"revertidos_o_reset={reverts} ok={ok} por_revisar={por_rev} err={err}")
    for doc in docs:
        st = _estado_doc(doc.pk)
        mark = "OK_IA" if st["ok_ia"] else "—"
        print(
            f"  [{mark}] doc={doc.pk} ct={st['ct_id']} aud={st['aud_exito']} "
            f"if={st['interfaz']} por_rev={st['por_rev']!r}"
        )
    print(f"FIN ok_ia={sum(1 for d in docs if _estado_doc(d.pk)['ok_ia'])}")
    clear_current_db_name()


main()
