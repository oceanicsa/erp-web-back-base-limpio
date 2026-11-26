from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0103_correo_factura_compra"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AddConstraint(
                    model_name="documento",
                    constraint=models.UniqueConstraint(
                        fields=["correo_message_id"],
                        condition=models.Q(correo_message_id__isnull=False),
                        name="uniq_inm_documento_correo_message_id",
                    ),
                ),
            ],
            database_operations=[
                migrations.RunSQL(
                    sql="""
                        CREATE UNIQUE INDEX IF NOT EXISTS uniq_inm_documento_correo_message_id
                        ON inm_documento (correo_message_id)
                        WHERE correo_message_id IS NOT NULL;
                    """,
                    reverse_sql="""
                        DROP INDEX IF EXISTS uniq_inm_documento_correo_message_id;
                    """,
                ),
            ],
        ),
    ]
