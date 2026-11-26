# Hace obligatoria la bodega en PosKdsSeccion (NOT NULL).
#
# Usa SQL en RunPython para: (1) asegurar columna bodega_id si faltara en BD aunque
# 0017 conste aplicada, (2) comprobar filas sin bodega sin pasar por el ORM antes de que
# exista el campo en el esquema histórico.

import django.db.models.deletion
from django.db import migrations, models


def asegurar_columna_y_verificar_sin_nulos(apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            """
            ALTER TABLE pos_kds_seccion
            ADD COLUMN IF NOT EXISTS bodega_id bigint NULL
            REFERENCES inp_bodega(id)
            ON DELETE RESTRICT;
            """
        )
        cursor.execute(
            """
            CREATE INDEX IF NOT EXISTS pos_kds_seccion_bodega_id_idx
            ON pos_kds_seccion (bodega_id);
            """
        )
        cursor.execute(
            "SELECT COUNT(*) FROM pos_kds_seccion WHERE bodega_id IS NULL"
        )
        sin_bodega = cursor.fetchone()[0]

    if sin_bodega:
        raise RuntimeError(
            f"No se puede aplicar la migración: hay {sin_bodega} sección(es) KDS sin "
            "bodega. Asigne una bodega a cada registro en pos_kds_seccion y ejecute "
            "migrate de nuevo."
        )


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("pos", "0017_poskdsseccion_bodega"),
    ]

    operations = [
        migrations.RunPython(asegurar_columna_y_verificar_sin_nulos, noop_reverse),
        migrations.AlterField(
            model_name="poskdsseccion",
            name="bodega",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.RESTRICT,
                related_name="kds_secciones",
                to="inventory.bodega",
                verbose_name="bodega",
            ),
        ),
    ]
