from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0068_producto_view_precios_permiso"),
    ]

    operations = [
        migrations.AddField(
            model_name="tipodocumento",
            name="cab_req_domicilio",
            field=models.SmallIntegerField(
                choices=[(0, "No"), (1, "Si requerido"), (2, "Si opcional")],
                default=0,
                verbose_name="Cabecera requiere domicilio",
            ),
        ),
        # Idempotente: 0074_documentopago_es_domicilio puede aplicarse antes
        # en ramas paralelas y ya crear la columna.
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AddField(
                    model_name="documentopago",
                    name="es_domicilio",
                    field=models.BooleanField(
                        default=False,
                        verbose_name="Es pago de domicilio",
                    ),
                ),
            ],
            database_operations=[
                migrations.RunSQL(
                    sql=(
                        "ALTER TABLE inm_documento_pago "
                        "ADD COLUMN IF NOT EXISTS es_domicilio boolean "
                        "NOT NULL DEFAULT false;"
                    ),
                    reverse_sql=migrations.RunSQL.noop,
                ),
            ],
        ),
        migrations.AlterUniqueTogether(
            name="documentopago",
            unique_together={("documento", "forma_pago", "es_domicilio")},
        ),
    ]
