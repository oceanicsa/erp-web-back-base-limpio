# Enlace FEP/REM → CONK (consumo kits).
# CONK y REM se crean en poblar_tipos_documento.sql / seed maestros (orden de id).

from django.db import migrations


def _existing_columns(cursor, table_name: str) -> set[str]:
    cursor.execute(
        """
        SELECT column_name FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND table_name = %s
        """,
        [table_name],
    )
    return {row[0] for row in cursor.fetchall()}


def _fetch_id(cursor, qn, table: str, *, codigo: str) -> int | None:
    cursor.execute(
        f"SELECT {qn('id')} FROM {qn(table)} WHERE {qn('codigo')} = %s LIMIT 1",
        [codigo],
    )
    row = cursor.fetchone()
    return row[0] if row else None


def _preset_consumo_kits(apps, schema_editor):
    """
    Solo enlaza kit_generar_consumo en FEP/REM cuando CONK ya existe (seed/SQL).
    No inserta CONK ni REM (evita ids 1–2 antes de los maestros AJE…).
    """
    TipoDocumento = apps.get_model("inventory", "TipoDocumento")
    table = TipoDocumento._meta.db_table
    connection = schema_editor.connection
    qn = connection.ops.quote_name

    with connection.cursor() as cursor:
        conk_id = _fetch_id(cursor, qn, table, codigo="CONK")
        if conk_id is None:
            return

        existing = _existing_columns(cursor, table)
        if "kit_generar_consumo" in existing and "kit_tipo_documento_id" in existing:
            cursor.execute(
                f"""
                UPDATE {qn(table)}
                SET {qn('kit_generar_consumo')} = %s,
                    {qn('kit_tipo_documento_id')} = %s
                WHERE {qn('codigo')} IN ('FEP', 'REM')
                  AND {qn('activo')} = true
                  AND {qn('kit_tipo_documento_id')} IS NULL
                """,
                [True, conk_id],
            )


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0099_tipodocumento_cab_req_propina_default_no"),
    ]

    operations = [
        migrations.RunPython(_preset_consumo_kits, migrations.RunPython.noop),
    ]
