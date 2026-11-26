#!/usr/bin/env python
"""Exporta terceros (nombre + correo) de una empresa a Excel."""

import os
import sys
from collections import defaultdict
from pathlib import Path

import django

BASE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")
django.setup()

import xlsxwriter  # noqa: E402

from ewoa.common.models.tercero import Tercero, TerceroEmail  # noqa: E402
from ewoa.core.services.company_db_resolver import CompanyDbResolver  # noqa: E402


def exportar(empresa_id: int, salida: Path) -> int:
    db_alias = CompanyDbResolver.resolve_company_db(empresa_id)

    emails_por_tercero: dict[int, list[str]] = defaultdict(list)
    for row in (
        TerceroEmail.objects.using(db_alias)
        .order_by("id")
        .values("tercero_id", "email")
    ):
        email = (row.get("email") or "").strip()
        if email:
            emails_por_tercero[row["tercero_id"]].append(email)

    terceros = (
        Tercero.objects.using(db_alias)
        .select_related("tipo_identificacion")
        .order_by("descripcion", "identificacion")
    )

    salida.parent.mkdir(parents=True, exist_ok=True)
    workbook = xlsxwriter.Workbook(str(salida))
    sheet = workbook.add_worksheet("Terceros")
    header = workbook.add_format({"bold": True, "bg_color": "#D9E1F2"})
    cols = ["Nombre", "Correo"]
    for col, title in enumerate(cols):
        sheet.write(0, col, title, header)

    row_idx = 1
    for tercero in terceros:
        correos = emails_por_tercero.get(tercero.id, [])
        sheet.write_row(
            row_idx,
            0,
            [
                tercero.nombre_persona_o_empresa,
                ", ".join(correos),
            ],
        )
        row_idx += 1

    sheet.set_column(0, 0, 48)
    sheet.set_column(1, 1, 40)
    workbook.close()
    return row_idx - 1


if __name__ == "__main__":
    empresa_id = int(sys.argv[1]) if len(sys.argv) > 1 else 384
    out = (
        Path(sys.argv[2])
        if len(sys.argv) > 2
        else BASE_DIR / "exports" / f"terceros_empresa_{empresa_id}.xlsx"
    )
    total = exportar(empresa_id, out)
    print(f"Exportados {total} terceros -> {out}")
