# Asigna tarifa IVA por defecto a productos existentes y la vuelve obligatoria.

from django.db import migrations, models
import django.db.models.deletion

DEFAULT_TARIFA_IVA_UUID = "a1000001-0001-4000-8000-000000000003"
# Fallback cuando el tenant aún no tiene columna uuid (catálogo legacy).
DEFAULT_TARIFA_IVA_ID = 3


def _table_exists(cursor, table_name: str) -> bool:
    cursor.execute(
        """
        SELECT EXISTS (
            SELECT 1 FROM information_schema.tables
            WHERE table_schema = current_schema()
              AND table_name = %s
        )
        """,
        [table_name],
    )
    return bool(cursor.fetchone()[0])


def _column_exists(cursor, table_name: str, column_name: str) -> bool:
    cursor.execute(
        """
        SELECT EXISTS (
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name = %s
              AND column_name = %s
        )
        """,
        [table_name, column_name],
    )
    return bool(cursor.fetchone()[0])


def _has_productos_sin_tarifa_iva(cursor) -> bool:
    """True si hay filas en producto o papelera con tarifa_iva_id NULL."""
    for table in ("inp_producto", "pap_producto"):
        if not _table_exists(cursor, table):
            continue
        if not _column_exists(cursor, table, "tarifa_iva_id"):
            continue
        cursor.execute(
            f"SELECT 1 FROM {table} WHERE tarifa_iva_id IS NULL LIMIT 1"
        )
        if cursor.fetchone():
            return True
    return False


def _resolve_tarifa_iva_id(cursor) -> int:
    if not _table_exists(cursor, "ttp_dian_tarifa_iva"):
        raise RuntimeError(
            "No existe la tabla ttp_dian_tarifa_iva. "
            "Sincronice el catálogo DIAN desde admin antes de migrar."
        )

    if _column_exists(cursor, "ttp_dian_tarifa_iva", "uuid"):
        cursor.execute(
            """
            SELECT id FROM ttp_dian_tarifa_iva
            WHERE uuid = %s
            LIMIT 1
            """,
            [DEFAULT_TARIFA_IVA_UUID],
        )
        row = cursor.fetchone()
        if row:
            return row[0]

    cursor.execute(
        """
        SELECT id FROM ttp_dian_tarifa_iva
        WHERE id = %s
        LIMIT 1
        """,
        [DEFAULT_TARIFA_IVA_ID],
    )
    row = cursor.fetchone()
    if row:
        return row[0]

    cursor.execute(
        """
        SELECT id FROM ttp_dian_tarifa_iva
        WHERE activo = true
        ORDER BY id
        LIMIT 1
        """
    )
    row = cursor.fetchone()
    if row:
        return row[0]

    raise RuntimeError(
        "No se encontró tarifa IVA por defecto "
        f"(uuid={DEFAULT_TARIFA_IVA_UUID}, id={DEFAULT_TARIFA_IVA_ID}). "
        "Sincronice el catálogo DIAN desde admin antes de migrar."
    )


def backfill_producto_tarifa_iva(apps, schema_editor):
    connection = schema_editor.connection
    if connection.vendor != "postgresql":
        return

    with connection.cursor() as cursor:
        # Empresa nueva: migrate completo corre antes del sync de catálogos admin.
        # Sin productos con tarifa NULL no hace falta backfill; el catálogo llega después.
        if not _has_productos_sin_tarifa_iva(cursor):
            return

        tarifa_id = _resolve_tarifa_iva_id(cursor)

        if _table_exists(cursor, "inp_producto") and _column_exists(
            cursor, "inp_producto", "tarifa_iva_id"
        ):
            cursor.execute(
                """
                UPDATE inp_producto
                SET tarifa_iva_id = %s
                WHERE tarifa_iva_id IS NULL
                """,
                [tarifa_id],
            )

        if _table_exists(cursor, "pap_producto") and _column_exists(
            cursor, "pap_producto", "tarifa_iva_id"
        ):
            cursor.execute(
                """
                UPDATE pap_producto
                SET tarifa_iva_id = %s
                WHERE tarifa_iva_id IS NULL
                """,
                [tarifa_id],
            )


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0065_diantiporechazoevento_uuid"),
    ]

    operations = [
        migrations.RunPython(
            backfill_producto_tarifa_iva,
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="producto",
            name="tarifa_iva",
            field=models.ForeignKey(
                blank=False,
                null=False,
                on_delete=django.db.models.deletion.RESTRICT,
                related_name="producto_tarifa_iva",
                to="inventory.diantarifaiva",
                verbose_name="tarifa de iva",
            ),
        ),
    ]
