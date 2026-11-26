#!/usr/bin/env python3
"""
Valida en BD tenant la regla:
  - Σ diferencias docs descuadrados (por ítems) = diff global débitos-créditos del periodo
  - Si cantidad descuadrados = 0 → diff global = 0

Uso:
  python scripts/validar_integridad_descuadrados_balance.py \\
    --host HOST --db DATABASE --user postgres --password PASS \\
    [--anio 2026] [--mes 12]
"""

from __future__ import annotations

import argparse
import sys
from decimal import Decimal

import psycopg2


def _fetchone(cur, sql: str, params=None) -> tuple:
    cur.execute(sql, params or ())
    return cur.fetchone()


def validar_periodo(cur, anio: int, mes: int) -> list[str]:
    errores: list[str] = []

    row = _fetchone(
        cur,
        """
        SELECT
          COUNT(*) FILTER (WHERE es_desc) AS cant_desc,
          COALESCE(SUM(diff_doc) FILTER (WHERE es_desc), 0) AS suma_abs_diff,
          COALESCE(SUM(deb), 0) AS total_deb,
          COALESCE(SUM(cred), 0) AS total_cred
        FROM (
          SELECT d.id,
            SUM(CASE WHEN i.debito_credito = 'D' THEN i.valor_movimiento ELSE 0 END) AS deb,
            SUM(CASE WHEN i.debito_credito = 'C' THEN i.valor_movimiento ELSE 0 END) AS cred,
            SUM(CASE WHEN i.debito_credito = 'D' THEN i.valor_movimiento ELSE 0 END)
              - SUM(CASE WHEN i.debito_credito = 'C' THEN i.valor_movimiento ELSE 0 END) AS diff_doc,
            (
              SUM(CASE WHEN i.debito_credito = 'D' THEN i.valor_movimiento ELSE 0 END)
                != SUM(CASE WHEN i.debito_credito = 'C' THEN i.valor_movimiento ELSE 0 END)
              AND NOT (
                SUM(CASE WHEN i.debito_credito = 'D' THEN i.valor_movimiento ELSE 0 END) = 0
                AND SUM(CASE WHEN i.debito_credito = 'C' THEN i.valor_movimiento ELSE 0 END) = 0
              )
            ) AS es_desc
          FROM ctm_documento d
          JOIN ctm_documento_item i ON i.documento_id = d.id
          WHERE d.anio = %s AND d.mes = %s AND NOT d.anulado
          GROUP BY d.id
        ) sub
        """,
        (anio, mes),
    )
    cant_desc, suma_abs_diff, total_deb, total_cred = row
    diff_global = Decimal(str(total_deb)) - Decimal(str(total_cred))

    if cant_desc == 0 and diff_global != 0:
        errores.append(
            f"{anio}-{mes:02d}: 0 docs descuadrados pero diff global = {diff_global}"
        )

    if cant_desc > 0 and diff_global == 0:
        errores.append(
            f"{anio}-{mes:02d}: {cant_desc} docs descuadrados pero diff global = 0"
        )

    # La suma algebraica de diff por doc debe igualar diff global
    row2 = _fetchone(
        cur,
        """
        SELECT COALESCE(SUM(diff_doc), 0)
        FROM (
          SELECT
            SUM(CASE WHEN i.debito_credito = 'D' THEN i.valor_movimiento ELSE 0 END)
              - SUM(CASE WHEN i.debito_credito = 'C' THEN i.valor_movimiento ELSE 0 END) AS diff_doc
          FROM ctm_documento d
          JOIN ctm_documento_item i ON i.documento_id = d.id
          WHERE d.anio = %s AND d.mes = %s AND NOT d.anulado
          GROUP BY d.id
        ) sub
        """,
        (anio, mes),
    )
    suma_algebraica = Decimal(str(row2[0]))
    if suma_algebraica != diff_global:
        errores.append(
            f"{anio}-{mes:02d}: Σ diff docs ({suma_algebraica}) != diff global ({diff_global})"
        )

    print(
        f"OK periodo {anio}-{mes:02d}: descuadrados={cant_desc}, "
        f"diff_global={diff_global}, Σ|diff| desc={suma_abs_diff}"
        if not errores
        else f"FAIL periodo {anio}-{mes:02d}: descuadrados={cant_desc}, diff_global={diff_global}"
    )
    return errores


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", required=True)
    parser.add_argument("--db", required=True)
    parser.add_argument("--user", default="postgres")
    parser.add_argument("--password", required=True)
    parser.add_argument("--anio", type=int, default=2026)
    parser.add_argument("--mes", type=int, default=None, help="Si omites, valida meses 1-12")
    args = parser.parse_args()

    conn = psycopg2.connect(
        host=args.host,
        dbname=args.db,
        user=args.user,
        password=args.password,
    )
    cur = conn.cursor()

    meses = [args.mes] if args.mes else list(range(1, 13))
    todos_errores: list[str] = []
    for mes in meses:
        todos_errores.extend(validar_periodo(cur, args.anio, mes))

    cur.close()
    conn.close()

    if todos_errores:
        print("\nErrores:")
        for e in todos_errores:
            print(f"  - {e}")
        return 1

    print("\nTodas las validaciones pasaron.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
