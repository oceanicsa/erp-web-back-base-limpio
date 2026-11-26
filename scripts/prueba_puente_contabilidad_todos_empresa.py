"""
Prueba E2E puente contabilidad — inventario, CxC, CxP y POS (empresa tenant).

  docker exec -e EMPRESA_ID=13 ewoa_testing_django \\
    python /app/scripts/prueba_puente_contabilidad_todos_empresa.py

Variables opcionales (IDs distintos por módulo):
  DOCUMENTO_INV_ID, RECIBO_CXC_ID, EGRESO_CXP_ID, OBLIG_DOC_CXP_ID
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

from django.db import connections
from django.utils import timezone

from ewoa.contabilidad.services.motor_reglas_contables.cxc_v1 import MotorReglasCxcV1
from ewoa.contabilidad.services.motor_reglas_contables.cxp_v1 import MotorReglasCxpV1
from ewoa.contabilidad.services.motor_reglas_contables.inventario_v1 import (
    MotorReglasInventarioV1,
)
from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.cxc.models.recibo import ReciboCaja
from ewoa.cxp.models.egreso_pago import EgresoPago
from ewoa.inventory.models.documentos import Documento, DocumentoItem

EMPRESA_ID = int(os.environ.get("EMPRESA_ID", "13"))
DOCUMENTO_INV_ID = int(os.environ.get("DOCUMENTO_INV_ID", "1676"))
DOCUMENTO_INV_FUENTE_ITEM = int(os.environ.get("DOCUMENTO_INV_FUENTE_ITEM", "1677"))
RECIBO_CXC_ID = int(os.environ.get("RECIBO_CXC_ID", "64"))
EGRESO_CXP_ID = int(os.environ.get("EGRESO_CXP_ID", "7"))
OBLIG_DOC_CXP_ID = int(os.environ.get("OBLIG_DOC_CXP_ID", "248"))
TIPO_DOC_ID = int(os.environ.get("TIPO_DOC_ID", "4"))
CAJA_ID = int(os.environ.get("CAJA_ID", "84"))
CUENTA_BANCO_ID = int(os.environ.get("CUENTA_BANCO_ID", "89"))
CUENTA_CXP_ID = int(os.environ.get("CUENTA_CXP_ID", "89"))
TIPO_COMP_CXC_ID = int(os.environ.get("TIPO_COMP_CXC_ID", "13"))
TIPO_COMP_CXP_ID = int(os.environ.get("TIPO_COMP_CXP_ID", "20"))


def _preparar_factura(db_alias: str) -> None:
    """Documento inventario cerrado con ítems, sin interfazar."""
    now = timezone.now()
    if not DocumentoItem.objects.using(db_alias).filter(documento_id=DOCUMENTO_INV_ID).exists():
        origen = (
            DocumentoItem.objects.using(db_alias)
            .filter(documento_id=DOCUMENTO_INV_FUENTE_ITEM)
            .order_by("numero_item")
            .first()
        )
        if origen is None:
            raise SystemExit(
                f"El documento fuente {DOCUMENTO_INV_FUENTE_ITEM} no tiene ítems."
            )
        copia = DocumentoItem.objects.using(db_alias).get(pk=origen.pk)
        copia.pk = None
        copia.documento_id = DOCUMENTO_INV_ID
        copia.numero_item = 1
        copia.save(using=db_alias)
        print(f"[prep-inv] ítem copiado de doc {DOCUMENTO_INV_FUENTE_ITEM} → {DOCUMENTO_INV_ID}")

    fuente = Documento.objects.using(db_alias).get(pk=DOCUMENTO_INV_FUENTE_ITEM)
    Documento.objects.using(db_alias).filter(pk=DOCUMENTO_INV_ID).update(
        tot_gran_total=fuente.tot_gran_total,
        tot_valor_iva=fuente.tot_valor_iva,
        tot_descuento=fuente.tot_descuento,
    )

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
            UPDATE inm_documento
            SET estado_edicion = 1,
                estado_pago = 1,
                estado_interfaz_contabilidad = 0,
                anulado = false
            WHERE id = %s
            """,
            [DOCUMENTO_INV_ID],
        )
        c.execute(
            """
            UPDATE inp_producto SET tipo_inventario_id = 2
            WHERE id IN (
                SELECT producto_id FROM inm_documento_item WHERE documento_id = %s
            )
            AND (tipo_inventario_id IS NULL OR tipo_inventario_id = 0)
            """,
            [DOCUMENTO_INV_ID],
        )

    doc = Documento.objects.using(db_alias).get(pk=DOCUMENTO_INV_ID)
    try:
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        motor_ok = f"motor {len(lineas)} línea(s)"
    except Exception as exc:
        motor_ok = f"motor pendiente validación: {exc}"
    print(
        f"[prep-inv] doc {DOCUMENTO_INV_ID} listo — {motor_ok}, "
        f"total={doc.tot_gran_total}"
    )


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
            SET estado_interfaz_contabilidad = 0
            WHERE id = %s AND estado_interfaz_contabilidad <> 1
            """,
            [RECIBO_CXC_ID],
        )
        c.execute(
            """
            UPDATE cpm_egreso_pago
            SET estado_interfaz_contabilidad = 0
            WHERE id = %s AND estado_interfaz_contabilidad <> 1
            """,
            [EGRESO_CXP_ID],
        )

    egreso = EgresoPago.objects.using(db_alias).get(pk=EGRESO_CXP_ID)
    total_banco = sum(
        Decimal(str(v))
        for v in egreso.cuentas_bancarias.values_list("valor_pagado", flat=True)
    )
    if total_banco <= 0:
        raise SystemExit(f"Egreso {EGRESO_CXP_ID} sin movimiento bancario.")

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
            SET saldo = GREATEST(saldo, %s), valor_obligacion = GREATEST(valor_obligacion, %s)
            WHERE documento_id = %s
            """,
            [total_banco, total_banco, OBLIG_DOC_CXP_ID],
        )
        c.execute(
            """
            INSERT INTO cpm_egreso_obligacion_pagada
                (egreso_pago_id, documento_id, valor_pagado, valor_descuento,
                 valor_retefuente, valor_reteica, ajuste_al_peso)
            SELECT %s, %s, %s, 0, 0, 0, 0
            WHERE NOT EXISTS (
                SELECT 1 FROM cpm_egreso_obligacion_pagada
                WHERE egreso_pago_id = %s AND documento_id = %s
            )
            """,
            [EGRESO_CXP_ID, OBLIG_DOC_CXP_ID, total_banco, EGRESO_CXP_ID, OBLIG_DOC_CXP_ID],
        )
        c.execute(
            """
            UPDATE cpm_egreso_obligacion_pagada
            SET valor_pagado = %s
            WHERE egreso_pago_id = %s AND documento_id = %s
            """,
            [total_banco, EGRESO_CXP_ID, OBLIG_DOC_CXP_ID],
        )

    recibo = ReciboCaja.objects.using(db_alias).get(pk=RECIBO_CXC_ID)
    MotorReglasCxcV1.generar_lineas(recibo)
    egreso.refresh_from_db(using=db_alias)
    MotorReglasCxpV1.generar_lineas(egreso)
    print(
        f"[prep-cxc/cxp] recibo {RECIBO_CXC_ID} y egreso {EGRESO_CXP_ID} "
        f"(obligación doc {OBLIG_DOC_CXP_ID}, valor {total_banco}) listos"
    )


def _run_subscript(script: str, env: dict[str, str], label: str) -> None:
    print(f"\n{'=' * 60}\n>>> {label}\n{'=' * 60}")
    merged = {**os.environ, **env, "EMPRESA_ID": str(EMPRESA_ID)}
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / script)],
        env=merged,
        cwd=str(ROOT),
        check=False,
    )
    if result.returncode != 0:
        raise SystemExit(f"Falló {label} (exit {result.returncode})")


def main() -> None:
    print(f"=== Prueba E2E COMPLETA puente contabilidad — empresa {EMPRESA_ID} ===")
    print(
        f"Docs: inv={DOCUMENTO_INV_ID} cxc={RECIBO_CXC_ID} "
        f"cxp={EGRESO_CXP_ID} (oblig {OBLIG_DOC_CXP_ID}) + POS nuevos"
    )

    db_alias = get_company_db_name(EMPRESA_ID)
    if not db_alias:
        raise SystemExit("No se resolvió BD tenant.")

    set_current_db_name(db_alias)
    try:
        _preparar_factura(db_alias)
        _preparar_cxc_cxp(db_alias)
    finally:
        clear_current_db_name()

    _run_subscript(
        "prueba_puente_contabilidad_empresa.py",
        {"DOCUMENTO_ID": str(DOCUMENTO_INV_ID), "TIPO_DOC_ID": str(TIPO_DOC_ID)},
        f"INVENTARIO / Facturación doc {DOCUMENTO_INV_ID}",
    )
    _run_subscript(
        "prueba_puente_contabilidad_cxc_cxp_empresa.py",
        {
            "RECIBO_ID": str(RECIBO_CXC_ID),
            "EGRESO_ID": str(EGRESO_CXP_ID),
            "OBLIG_DOC_ID": str(OBLIG_DOC_CXP_ID),
            "CAJA_ID": str(CAJA_ID),
            "CUENTA_BANCO_ID": str(CUENTA_BANCO_ID),
            "CUENTA_CXP_ID": str(CUENTA_CXP_ID),
            "TIPO_COMP_CXC_ID": str(TIPO_COMP_CXC_ID),
            "TIPO_COMP_CXP_ID": str(TIPO_COMP_CXP_ID),
        },
        f"CxC recibo {RECIBO_CXC_ID} + CxP egreso {EGRESO_CXP_ID}",
    )
    _run_subscript(
        "prueba_puente_contabilidad_pos_empresa.py",
        {"TIPO": "ingreso"},
        "POS recibo INGRESO (nuevo)",
    )
    _run_subscript(
        "prueba_puente_contabilidad_pos_empresa.py",
        {"TIPO": "egreso"},
        "POS recibo EGRESO (nuevo)",
    )

    print("\n" + "=" * 60)
    print("=== TODAS LAS PRUEBAS E2E OK ===")
    print("=" * 60)


if __name__ == "__main__":
    main()
