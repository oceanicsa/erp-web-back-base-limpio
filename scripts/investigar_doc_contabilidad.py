"""
Investiga un documento de inventario y simula líneas del motor contable.
Uso:
  EMPRESA_ID=12 PREFIJO=BUNO NUMERO=289 python scripts/investigar_doc_contabilidad.py
"""
from __future__ import annotations

import os
import sys
from decimal import Decimal
from pathlib import Path

import django

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test2")
django.setup()

from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (
    formato_importe,
)
from ewoa.contabilidad.services.motor_reglas_contables.contexto_motor_inventario import (
    generar_lineas_desde_contexto,
    preparar_contexto,
    validar_motor_inventario,
)
from ewoa.contabilidad.services.motor_reglas_contables.inventario_v1 import (
    MotorReglasInventarioV1,
)
from ewoa.core.middleware import set_current_db_name, clear_current_db_name
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.inventory.models.documentos import Documento, DocumentoItem

EMPRESA_ID = int(os.environ.get("EMPRESA_ID", "12"))
DOCUMENTO_ID = os.environ.get("DOCUMENTO_ID")
PREFIJO = os.environ.get("PREFIJO", "BUNO")
NUMERO = int(os.environ.get("NUMERO", "289"))
TIPO_CODIGO = os.environ.get("TIPO_CODIGO", "FEP")


def main() -> None:
    db = get_company_db_name(EMPRESA_ID)
    if not db:
        print(f"ERROR: no se resolvió BD para empresa {EMPRESA_ID}")
        sys.exit(1)
    print(f"empresa_id={EMPRESA_ID} db_alias={db}")
    set_current_db_name(db)

    qs = Documento.objects.filter(pk=int(DOCUMENTO_ID)) if DOCUMENTO_ID else (
        Documento.objects.filter(prefijo=PREFIJO, numero_documento=NUMERO)
    )
    qs = qs.using(db).select_related("tipo_de_documento", "tercero")
    if TIPO_CODIGO:
        qs = qs.filter(tipo_de_documento__codigo=TIPO_CODIGO)

    docs = list(qs)
    if not docs:
        print(f"No hay documento {TIPO_CODIGO} {PREFIJO}-{NUMERO}")
        sys.exit(1)

    for doc in docs:
        print("\n" + "=" * 60)
        print(
            f"doc_id={doc.id} {doc.tipo_de_documento.codigo} "
            f"{doc.prefijo}-{doc.numero_documento}"
        )
        print(
            f"tot_gran_total={doc.tot_gran_total} tot_valor_iva={doc.tot_valor_iva} "
            f"tot_descuento={doc.tot_descuento} tot_base={getattr(doc, 'tot_base', None)}"
        )
        print(f"estado_interfaz={doc.estado_interfaz_contabilidad} anulado={doc.anulado}")

        items = (
            DocumentoItem.objects.using(db)
            .filter(documento_id=doc.id)
            .select_related("producto", "impuesto_iva")
            .order_by("numero_item")
        )
        print("\nÍtems:")
        for it in items:
            iva_pct = it.impuesto_iva.porcentaje if it.impuesto_iva_id else None
            print(
                f"  #{it.numero_item} prod={it.producto_id} "
                f"cod={getattr(it.producto, 'codigo', '')} "
                f"cant={it.cantidad} precio={it.precio_unitario} "
                f"base={it.tot_base} iva={it.tot_valor_iva} total={it.tot_valor_total} "
                f"iva%={iva_pct}"
            )

        try:
            validar_motor_inventario(preparar_contexto(doc))
            print("\nValidación motor: OK")
        except Exception as exc:
            print(f"\nValidación motor FALLÓ: {type(exc).__name__}: {exc}")

        try:
            ctx = preparar_contexto(doc)
            lineas = generar_lineas_desde_contexto(ctx)
        except Exception as exc:
            print(f"Generación líneas FALLÓ: {type(exc).__name__}: {exc}")
            continue

        deb = Decimal("0")
        cred = Decimal("0")
        print("\nLíneas propuestas:")
        for i, linea in enumerate(lineas, 1):
            es_deb = linea.debito_credito == DebitoCreditoChoices.DEBITO
            dc = "D" if es_deb else "C"
            if es_deb:
                deb += linea.valor_movimiento
            else:
                cred += linea.valor_movimiento
            print(
                f"  {i:02d} {dc} cuenta={linea.cuenta_contable_id} "
                f"valor={formato_importe(linea.valor_movimiento)} tercero={linea.tercero_id} "
                f"cc={linea.centro_costo_id}"
            )
        print(
            f"\nSUMA débitos={formato_importe(deb)} créditos={formato_importe(cred)} "
            f"diferencia={formato_importe(cred - deb)}"
        )

        try:
            MotorReglasInventarioV1.generar_lineas(doc)
            print("Motor completo: CUADRADO")
        except Exception as exc:
            print(f"Motor completo: {type(exc).__name__}: {exc}")

    clear_current_db_name()


if __name__ == "__main__":
    main()
