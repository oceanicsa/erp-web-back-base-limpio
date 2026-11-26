from django.db import migrations, models


def ensure_cab_req_propina_apagado(apps, schema_editor):
    """
    Asegura la columna y deja propina apagada (0).

    En algunos tenants ``0098`` quedó faked / sin columna real; el UPDATE
    ORM fallaba con ``column ... does not exist``. Usamos SQL defensivo.
    """
    table = "inp_tipo_documento"
    column = "cab_req_propina"
    connection = schema_editor.connection
    quote = connection.ops.quote_name

    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name = %s
              AND column_name = %s
            """,
            [table, column],
        )
        existe = cursor.fetchone() is not None
        qtable = quote(table)
        qcolumn = quote(column)

        if not existe:
            cursor.execute(
                f"ALTER TABLE {qtable} "
                f"ADD COLUMN {qcolumn} smallint DEFAULT 0 NOT NULL"
            )
            return

        cursor.execute(f"ALTER TABLE {qtable} ALTER COLUMN {qcolumn} SET DEFAULT 0")
        cursor.execute(
            f"UPDATE {qtable} SET {qcolumn} = 0 WHERE {qcolumn} = 2"
        )


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0098_tipodocumento_cab_req_propina"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunPython(
                    ensure_cab_req_propina_apagado,
                    migrations.RunPython.noop,
                ),
            ],
            state_operations=[
                migrations.AlterField(
                    model_name="tipodocumento",
                    name="cab_req_propina",
                    field=models.SmallIntegerField(
                        choices=[
                            (0, "No"),
                            (1, "Si requerido"),
                            (2, "Si opcional"),
                        ],
                        default=0,
                        help_text=(
                            "Si No (0), no se muestra propina al pagar en Facturación ni POS. "
                            "Por defecto No (apagado)."
                        ),
                        verbose_name="Cabecera requiere propina",
                    ),
                ),
            ],
        ),
    ]
