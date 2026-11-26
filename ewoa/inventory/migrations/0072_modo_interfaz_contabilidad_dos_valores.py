# Generated manually — alinear catálogo 0/1

from django.db import migrations, models


def _aplicar_modo_interfaz_contabilidad_0_1(apps, schema_editor):
    """
    Normaliza valores 2→1 y ajusta definición a 0/1.

    Repara BDs donde ``0071`` quedó registrada en ``django_migrations`` pero
    las columnas no existen (estado inconsistente en algún tenant).
    """
    connection = schema_editor.connection
    with connection.cursor() as cursor:
        cursor.execute(
            """
            ALTER TABLE inp_tipo_documento
            ADD COLUMN IF NOT EXISTS modo_interfaz_contabilidad smallint NOT NULL DEFAULT 0
            """
        )
        cursor.execute(
            """
            ALTER TABLE inm_documento
            ADD COLUMN IF NOT EXISTS estado_interfaz_contabilidad smallint NOT NULL DEFAULT 0
            """
        )
        cursor.execute(
            """
            UPDATE inp_tipo_documento
            SET modo_interfaz_contabilidad = 1
            WHERE modo_interfaz_contabilidad = 2
            """
        )


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0071_tipodocumento_modo_interfaz_contabilidad_documento_estado"),
    ]

    operations = [
        migrations.RunPython(
            _aplicar_modo_interfaz_contabilidad_0_1,
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="tipodocumento",
            name="modo_interfaz_contabilidad",
            field=models.SmallIntegerField(
                choices=[
                    (0, "Sin interfaz"),
                    (1, "Interfaz a Contabilidad"),
                ],
                default=0,
                verbose_name="Modo interfaz contabilidad",
            ),
        ),
    ]
