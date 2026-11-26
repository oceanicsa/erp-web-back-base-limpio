"""Servicio catálogo — columnas destino exógena (tenant)."""

from __future__ import annotations

from typing import Any

from django.core.cache import cache
from django.db.models import QuerySet

from ewoa.contabilidad.constants.dian_exogena_generar import primera_columna_valor
from ewoa.contabilidad.models.dian_exogena import DianExogenaColumnaDestino
from ewoa.contabilidad.utils.excel_columna_utils import (
    columna_excel_a_indice_1based,
    normalizar_columna_excel,
)

CACHE_COLUMNAS_DESTINO_KEY = "exogena:columnas_destino:v3"
CACHE_COLUMNAS_DESTINO_TTL = 86400


def _cache_key_formato(codigo_formato: int) -> str:
    """Clave por alias de BD: el catálogo vive en cada tenant."""
    from django.db import connection

    alias = getattr(connection, "alias", None) or "default"
    return f"{CACHE_COLUMNAS_DESTINO_KEY}:{alias}:{codigo_formato}"


def invalidar_cache_columnas_destino(codigo_formato: int | None = None) -> None:
    if codigo_formato is None:
        return
    cache.delete(_cache_key_formato(codigo_formato))


def _columnas_formato(codigo_formato: int) -> list[str]:
    cached = cache.get(_cache_key_formato(codigo_formato))
    if cached is not None:
        return list(cached)

    filas = DianExogenaColumnaDestino.objects.filter(
        formato__formato=codigo_formato
    ).values_list("columna", flat=True)
    data = sorted(
        (str(col).upper() for col in filas),
        key=columna_excel_a_indice_1based,
    )
    cache.set(_cache_key_formato(codigo_formato), data, CACHE_COLUMNAS_DESTINO_TTL)
    return data


class DianExogenaColumnaDestinoService:
    @staticmethod
    def queryset_por_formato(
        *,
        formato_id: int | None = None,
        codigo_formato: int | None = None,
    ) -> QuerySet[DianExogenaColumnaDestino]:
        qs = DianExogenaColumnaDestino.objects.select_related("formato")
        if formato_id is not None:
            qs = qs.filter(formato_id=formato_id)
        if codigo_formato is not None:
            qs = qs.filter(formato__formato=codigo_formato)
        return qs

    @staticmethod
    def _filas_ordenadas_por_indice(
        *,
        formato_id: int | None = None,
        codigo_formato: int | None = None,
    ) -> list[DianExogenaColumnaDestino]:
        qs = DianExogenaColumnaDestinoService.queryset_por_formato(
            formato_id=formato_id,
            codigo_formato=codigo_formato,
        )
        return sorted(
            qs,
            key=lambda row: columna_excel_a_indice_1based(row.columna),
        )

    @staticmethod
    def formato_solicita_columna_destino(codigo_formato: int) -> bool:
        return DianExogenaColumnaDestinoService.queryset_por_formato(
            codigo_formato=codigo_formato
        ).exists()

    @staticmethod
    def columna_valida(codigo_formato: int, columna: str) -> bool:
        if not columna:
            return False
        try:
            normalizada = normalizar_columna_excel(columna)
        except ValueError:
            return False
        return normalizada in _columnas_formato(codigo_formato)

    @staticmethod
    def primera_columna(codigo_formato: int) -> str | None:
        """Primera columna de cuantías; ignora letras de identidad del tercero (A–L en 1001)."""
        columnas = _columnas_formato(codigo_formato)
        if not columnas:
            return None
        umbral = primera_columna_valor(int(codigo_formato))
        valor_columnas = [
            col for col in columnas if columna_excel_a_indice_1based(col) >= umbral
        ]
        if valor_columnas:
            return valor_columnas[0]
        return columnas[0]

    @staticmethod
    def resolver_columna(
        codigo_formato: int,
        columna: str | None,
    ) -> str:
        columnas = _columnas_formato(codigo_formato)
        if not columnas:
            raise ValueError(
                f"El formato {codigo_formato} no tiene columnas destino configuradas."
            )
        if not columna:
            return columnas[0]
        try:
            normalizada = normalizar_columna_excel(columna)
        except ValueError as exc:
            raise ValueError(f"Columna destino inválida: {columna}") from exc
        if normalizada not in columnas:
            raise ValueError(
                f"La columna {normalizada} no está configurada para el formato "
                f"{codigo_formato}."
            )
        return normalizada

    @staticmethod
    def es_columna_principal(codigo_formato: int, columna: str | None) -> bool:
        primera = DianExogenaColumnaDestinoService.primera_columna(codigo_formato)
        if not primera:
            return False
        if not columna:
            return True
        try:
            normalizada = normalizar_columna_excel(columna)
        except ValueError:
            return False
        return normalizada == primera

    @staticmethod
    def listar_por_formato(
        *,
        formato_id: int | None = None,
        codigo_formato: int | None = None,
    ) -> list[dict[str, Any]]:
        filas = DianExogenaColumnaDestinoService._filas_ordenadas_por_indice(
            formato_id=formato_id,
            codigo_formato=codigo_formato,
        )
        return [
            {
                "id": row.id,
                "formato": row.formato_id,
                "formato_desc": row.formato.descripcion,
                "columna": row.columna,
                "descripcion": row.descripcion,
                "etiqueta": row.etiqueta,
                "created_at": row.created_at,
                "updated_at": row.updated_at,
            }
            for row in filas
        ]

    @staticmethod
    def resolver_indice_1based(
        codigo_formato: int,
        columna: str | None,
    ) -> int:
        letra = DianExogenaColumnaDestinoService.resolver_columna(
            codigo_formato, columna
        )
        return columna_excel_a_indice_1based(letra)

    @staticmethod
    def rango_indices_valor(codigo_formato: int) -> tuple[int, int]:
        columnas = _columnas_formato(codigo_formato)
        if not columnas:
            raise ValueError(
                f"El formato {codigo_formato} no tiene columnas destino configuradas."
            )
        indices = [columna_excel_a_indice_1based(letra) for letra in columnas]
        return min(indices), max(indices)

    @staticmethod
    def rango_indices_valor_desde(
        codigo_formato: int, *, col_minima_1based: int
    ) -> tuple[int, int]:
        """Rango de valores sin invadir columnas de identificación del tercero."""
        col_min, col_max = DianExogenaColumnaDestinoService.rango_indices_valor(
            codigo_formato
        )
        return max(col_min, col_minima_1based), col_max

    @staticmethod
    def resolver_fn(codigo_formato: int):
        def _fn(columna: str | None) -> int:
            return DianExogenaColumnaDestinoService.resolver_indice_1based(
                codigo_formato, columna
            )

        return _fn
