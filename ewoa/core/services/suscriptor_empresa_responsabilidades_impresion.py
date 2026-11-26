"""Texto de responsabilidades DIAN de SuscriptorEmpresa (BD admin/default)."""

from __future__ import annotations

from typing import List, Optional

from django.db import connection

CODIGO_RESPONSABILIDAD_DEFAULT = "R-99-PN"


def listar_codigos_responsabilidades_empresa(empresa_id: Optional[int]) -> List[str]:
    if not empresa_id:
        return []
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT r.codigo
                FROM core_suscriptorempresaresponsabilidaddian rel
                INNER JOIN erp_dian_responsabilidad r ON r.id = rel.responsabilidad_id
                WHERE rel.empresa_id = %s
                ORDER BY r.codigo
                """,
                [empresa_id],
            )
            return [row[0] for row in cursor.fetchall() if row and row[0]]
    except Exception:
        return []


def texto_responsabilidades_impresion(codigos: List[str]) -> str:
    limpios = sorted({(c or "").strip() for c in codigos if (c or "").strip()})
    if not limpios:
        return ""
    if len(limpios) == 1 and limpios[0] == CODIGO_RESPONSABILIDAD_DEFAULT:
        return CODIGO_RESPONSABILIDAD_DEFAULT
    return ", ".join(limpios)
