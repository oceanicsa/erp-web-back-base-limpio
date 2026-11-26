# Rama paralela a 0109_rename_*: solo renombra índices en BD si existen.
# El estado de índices/campos ya lo actualiza 0109_rename en el merge 0111.

from django.db import migrations

_INDEX_RENAMES = (
    ("ttp_gastos__nombre_cat_idx", "ttp_gastos__nombre_648963_idx"),
    ("ttp_gastos__activo_cat_idx", "ttp_gastos__activo_aedea8_idx"),
    ("inm_documen_estado__proc_idx", "inm_documen_estado__471411_idx"),
    ("ttp_gastos__nombre_idx", "ttp_gastos_nombre_f0675a_idx"),
    ("ttp_gastos__activo_idx", "ttp_gastos_activo_dcc3ee_idx"),
    ("ttp_gastos__codigo_idx", "ttp_gastos_codigo_7a23e3_idx"),
    ("inm_doc_gasto_documento_idx", "inm_documen_documen_2b3c40_idx"),
    ("inm_doc_gasto_gasto_idx", "inm_documen_gasto_i_426f80_idx"),
)


def _index_exists(cursor, name):
    cursor.execute(
        "SELECT 1 FROM pg_class WHERE relkind = 'i' AND relname = %s",
        [name],
    )
    return cursor.fetchone() is not None


def rename_indexes_if_present(apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        for old_name, new_name in _INDEX_RENAMES:
            if not _index_exists(cursor, old_name):
                continue
            if _index_exists(cursor, new_name):
                continue
            cursor.execute(
                f'ALTER INDEX "{old_name}" RENAME TO "{new_name}"',
            )


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0109_producto_costo_adicional"),
    ]

    operations = [
        migrations.RunPython(
            rename_indexes_if_present,
            migrations.RunPython.noop,
        ),
    ]
