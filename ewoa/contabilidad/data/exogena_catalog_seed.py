"""Utilidades de seed — catálogo exógena (formatos + columnas destino)."""

from __future__ import annotations

import uuid
from decimal import Decimal


def _tabla_existe(connection, nombre: str) -> bool:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT EXISTS (
                SELECT 1
                FROM information_schema.tables
                WHERE table_schema = CURRENT_SCHEMA()
                  AND table_name = %s
            )
            """,
            [nombre],
        )
        return bool(cursor.fetchone()[0])


def _columna_model_fields(Columna) -> set[str]:
    return {field.name for field in Columna._meta.fields}


def _seed_columnas_destino(
    Columna,
    *,
    db_alias: str,
    formato_id: int,
    filas: list[tuple[str, str]],
    usa_esquema_nuevo: bool,
) -> None:
    for orden, (columna, descripcion) in enumerate(filas, start=1):
        letra = str(columna).strip().upper()
        if usa_esquema_nuevo:
            Columna.objects.using(db_alias).get_or_create(
                formato_id=formato_id,
                columna=letra,
                defaults={
                    "uuid": uuid.uuid4(),
                    "descripcion": descripcion,
                },
            )
        else:
            Columna.objects.using(db_alias).get_or_create(
                formato_id=formato_id,
                identificador=orden,
                defaults={
                    "uuid": uuid.uuid4(),
                    "columna_excel": letra,
                    "descripcion": descripcion,
                    "activo": True,
                    "orden": orden,
                },
            )


def seed_formatos_y_columnas_destino(
    apps,
    schema_editor,
    *,
    tabla_formato: str,
    tabla_columna: str,
) -> None:
    from ewoa.contabilidad.data.dian_exogena_columna_destino_seed import (
        COLUMNAS_DESTINO_POR_FORMATO,
    )
    from ewoa.contabilidad.data.dian_exogena_formato_seed import FORMATOS_EXOGENA

    connection = schema_editor.connection
    db_alias = connection.alias

    if not _tabla_existe(connection, tabla_formato):
        return
    if not _tabla_existe(connection, tabla_columna):
        return

    Formato = apps.get_model("contabilidad", "DianExogenaFormato")
    Columna = apps.get_model("contabilidad", "DianExogenaColumnaDestino")
    usa_esquema_nuevo = "columna" in _columna_model_fields(Columna)

    for codigo, meta in sorted(FORMATOS_EXOGENA.items()):
        Formato.objects.using(db_alias).get_or_create(
            formato=codigo,
            defaults={
                "uuid": uuid.uuid4(),
                "descripcion": meta["descripcion"],
                "version": meta.get("version"),
                "cuantia_minima_uvts": meta.get("cuantia_minima_uvts", Decimal("0")),
                "activo": True,
            },
        )

    for codigo_formato, filas in COLUMNAS_DESTINO_POR_FORMATO.items():
        formato = Formato.objects.using(db_alias).filter(formato=codigo_formato).first()
        if not formato:
            continue
        _seed_columnas_destino(
            Columna,
            db_alias=db_alias,
            formato_id=formato.id,
            filas=filas,
            usa_esquema_nuevo=usa_esquema_nuevo,
        )
