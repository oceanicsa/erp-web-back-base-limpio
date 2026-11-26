#!/usr/bin/env python
"""Siembra contabilidad en tenant RDS (empresa test)."""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from urllib.parse import quote_plus


def _load_env() -> dict[str, str]:
    env: dict[str, str] = {}
    for line in (Path(__file__).resolve().parents[1] / ".env").read_text().splitlines():
        m = re.match(r"^([A-Z0-9_]+)=(.*)$", line.strip())
        if m:
            env[m.group(1)] = m.group(2).strip()
    return env


def _setup_django(empresa_id: int) -> str:
    import psycopg2

    file_env = _load_env()
    conn = psycopg2.connect(
        host=file_env["POSTGRES_HOST"],
        port=int(file_env["POSTGRES_PORT"]),
        dbname=file_env["POSTGRES_DB"],
        user=file_env["POSTGRES_USER"],
        password=file_env["POSTGRES_PASSWORD"],
    )
    with conn.cursor() as cur:
        cur.execute(
            "SELECT bd_schema FROM core_suscriptorempresa WHERE id = %s",
            (empresa_id,),
        )
        row = cur.fetchone()
        if not row:
            raise SystemExit(f"Empresa {empresa_id} no existe")
        schema = row[0]
    conn.close()

    pwd = quote_plus(file_env["POSTGRES_PASSWORD"], safe="")
    url = (
        f"postgresql://{file_env['POSTGRES_USER']}:{pwd}"
        f"@{file_env['POSTGRES_HOST']}:{file_env['POSTGRES_PORT']}/{schema}"
    )

    for key in list(os.environ):
        if key.startswith("DATABASE") or key.startswith("ADMIN_"):
            os.environ.pop(key, None)
    os.environ["DATABASE_URL"] = url
    os.environ["DJANGO_READ_DOT_ENV_FILE"] = "False"
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings.production"

    import django

    django.setup()
    return schema


def _post_steps(schema: str, empresa_id: int) -> None:
    import psycopg2

    from ewoa.contabilidad.services.tipo_comprobante_service import (
        _crear_vinculado_inventario,
        _obtener_vinculado_inventario,
    )
    from ewoa.inventory.models.tipo_documento import TipoDocumento

    creados = 0
    for td in TipoDocumento.objects.all().order_by("pk"):
        if _obtener_vinculado_inventario(td) is None:
            _crear_vinculado_inventario(td)
            creados += 1
    print(f"VINCULADOS={creados} TOTAL_INV={TipoDocumento.objects.count()}")

    fe = _load_env()
    conn = psycopg2.connect(
        host=fe["POSTGRES_HOST"],
        port=int(fe["POSTGRES_PORT"]),
        dbname=schema,
        user=fe["POSTGRES_USER"],
        password=fe["POSTGRES_PASSWORD"],
    )
    try:
        with conn.cursor() as cur:
            for codigo, desc, cxc, cxp in (
                ("RC", "Recibos de Caja", True, False),
                ("CE", "Comprobantes de Egreso", False, True),
            ):
                cur.execute(
                    """
                    INSERT INTO ctp_tipo_comprobante (
                        codigo, descripcion, clase_documento, activo,
                        cxc_recibo_de_caja, cxp_comprobante_de_egreso,
                        pos_recibo_ingreso, pos_recibo_egreso,
                        created_at, updated_at
                    ) VALUES (%s, %s, 102, TRUE, %s, %s, FALSE, FALSE, NOW(), NOW())
                    ON CONFLICT (codigo) DO UPDATE SET
                        descripcion = EXCLUDED.descripcion,
                        activo = TRUE,
                        cxc_recibo_de_caja = EXCLUDED.cxc_recibo_de_caja,
                        cxp_comprobante_de_egreso = EXCLUDED.cxp_comprobante_de_egreso,
                        updated_at = NOW()
                    """,
                    (codigo, desc, cxc, cxp),
                )
        conn.commit()
        print("RC_CE=OK")
    finally:
        conn.close()


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    os.chdir(root)
    sys.path.insert(0, str(root))
    sys.path.insert(0, str(root / "ewoa"))

    empresa_id = int(sys.argv[1]) if len(sys.argv) > 1 else 394
    schema = _setup_django(empresa_id)

    from django.core.management import call_command

    steps = [
        ("poblar_plan_de_cuentas", {}),
        ("poblar_formas_pago", {}),
        ("poblar_forma_pago_cuenta_contable", {}),
        ("poblar_tipo_inventario_cuenta_contable", {}),
        ("poblar_tipo_inventario_retencion_cuenta_contable", {}),
        ("poblar_config_rete_ica", {}),
        ("poblar_tipos_comprobante_contabilidad", {}),
        ("poblar_pos_recibo_cuenta_contable", {}),
        ("poblar_gastos_catalogo", {"asignar_conceptos": True}),
        ("poblar_gasto_cuenta_contable", {"force": True}),
        ("poblar_config_conceptos_venta", {}),
    ]
    for name, kwargs in steps:
        print(f"RUN {name}")
        call_command(name, **kwargs)
        print(f"OK {name}")

    _post_steps(schema, empresa_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
