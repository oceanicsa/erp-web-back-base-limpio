from django.db import migrations, models


TABLE_NAME = "pos_documento_comanda_impresion"


def _column_exists(schema_editor, table_name: str, column_name: str) -> bool:
    connection = schema_editor.connection
    with connection.cursor() as cursor:
        if connection.vendor == "postgresql":
            cursor.execute(
                """
                SELECT COUNT(*) FROM information_schema.columns
                WHERE table_schema = current_schema()
                  AND table_name = %s
                  AND column_name = %s
                """,
                [table_name, column_name],
            )
            return cursor.fetchone()[0] > 0
        columns = connection.introspection.get_table_description(cursor, table_name)
    return any(col.name == column_name for col in columns)


def _table_exists(schema_editor, table_name: str) -> bool:
    connection = schema_editor.connection
    with connection.cursor() as cursor:
        return table_name in connection.introspection.table_names(cursor)


def _cantidad_item(DocumentoItem, item_id, db_alias):
    item = (
        DocumentoItem.objects.using(db_alias)
        .filter(pk=item_id)
        .only("cantidad")
        .first()
    )
    if item is None:
        return "0"
    return str(item.cantidad)


def migrar_listas_a_cantidades(apps, schema_editor):
    if not _table_exists(schema_editor, TABLE_NAME):
        return
    if not _column_exists(schema_editor, TABLE_NAME, "ultimo_lote_item_ids"):
        return

    db_alias = schema_editor.connection.alias
    PosDocumentoComandaImpresion = apps.get_model("pos", "PosDocumentoComandaImpresion")
    DocumentoItem = apps.get_model("inventory", "DocumentoItem")

    for estado in PosDocumentoComandaImpresion.objects.using(db_alias).all():
        ultimo_ids = estado.ultimo_lote_item_ids or []
        historico_ids = estado.historico_impresion_item_ids or []
        estado.ultimo_lote_cantidades = {
            str(item_id): _cantidad_item(DocumentoItem, item_id, db_alias)
            for item_id in ultimo_ids
        }
        estado.historico_cantidades_impresas = {
            str(item_id): _cantidad_item(DocumentoItem, item_id, db_alias)
            for item_id in historico_ids
        }
        estado.save(
            using=db_alias,
            update_fields=[
                "ultimo_lote_cantidades",
                "historico_cantidades_impresas",
            ],
        )


class Migration(migrations.Migration):

    dependencies = [
        ("pos", "0031_posdocumentocomandaimpresion"),
    ]

    operations = [
        migrations.AddField(
            model_name="posdocumentocomandaimpresion",
            name="historico_cantidades_impresas",
            field=models.JSONField(
                blank=True,
                default=dict,
                help_text="Mapa item_id → cantidad total ya enviada a cocina por impresión.",
                verbose_name="cantidades acumuladas impresas",
            ),
        ),
        migrations.AddField(
            model_name="posdocumentocomandaimpresion",
            name="ultimo_lote_cantidades",
            field=models.JSONField(
                blank=True,
                default=dict,
                help_text="Mapa item_id → cantidad incluida en la última impresión de comanda.",
                verbose_name="cantidades último lote impreso",
            ),
        ),
        migrations.RunPython(
            migrar_listas_a_cantidades,
            migrations.RunPython.noop,
        ),
        migrations.RemoveField(
            model_name="posdocumentocomandaimpresion",
            name="historico_impresion_item_ids",
        ),
        migrations.RemoveField(
            model_name="posdocumentocomandaimpresion",
            name="ultimo_lote_item_ids",
        ),
    ]
