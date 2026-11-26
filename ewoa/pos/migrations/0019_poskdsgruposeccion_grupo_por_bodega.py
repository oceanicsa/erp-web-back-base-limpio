# Grupo KDS ya no es OneToOne global: puede repetirse en otra bodega.
# Restricción única (grupo, bodega) + FK bodega denormalizada desde la sección.
#
# El backfill no usa el ORM: el modelo histórico incluye bodega y forzaría SELECT
# con bodega_id antes de que exista la columna en algunos entornos (p. ej. DDL/estado).

import django.db.models.deletion
from django.db import migrations, models


def sql_asegurar_bodega_y_backfill(apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            """
            ALTER TABLE pos_kds_grupo_seccion
            ADD COLUMN IF NOT EXISTS bodega_id bigint NULL
            REFERENCES inp_bodega(id)
            ON DELETE RESTRICT;
            """
        )
        cursor.execute(
            """
            CREATE INDEX IF NOT EXISTS pos_kds_grupo_seccion_bodega_id_idx
            ON pos_kds_grupo_seccion (bodega_id);
            """
        )
        cursor.execute(
            """
            UPDATE pos_kds_grupo_seccion g
            SET bodega_id = s.bodega_id
            FROM pos_kds_seccion s
            WHERE g.seccion_id = s.id;
            """
        )
        cursor.execute(
            "SELECT COUNT(*) FROM pos_kds_grupo_seccion WHERE bodega_id IS NULL"
        )
        sin_bodega = cursor.fetchone()[0]

    if sin_bodega:
        raise RuntimeError(
            f"No se puede aplicar la migración: hay {sin_bodega} fila(s) en "
            "pos_kds_grupo_seccion sin bodega (sección sin bodega o seccion_id inválido). "
            "Corrija los datos y ejecute migrate de nuevo."
        )


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0045_merge_20260413_1721"),
        ("pos", "0018_alter_poskdsseccion_bodega_required"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunPython(sql_asegurar_bodega_y_backfill, noop_reverse),
            ],
            state_operations=[
                migrations.AddField(
                    model_name="poskdsgruposeccion",
                    name="bodega",
                    field=models.ForeignKey(
                        null=True,
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="+",
                        to="inventory.bodega",
                        verbose_name="bodega",
                    ),
                ),
            ],
        ),
        migrations.AlterField(
            model_name="poskdsgruposeccion",
            name="bodega",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.RESTRICT,
                related_name="+",
                to="inventory.bodega",
                verbose_name="bodega",
            ),
        ),
        migrations.AlterField(
            model_name="poskdsgruposeccion",
            name="grupo",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="kds_grupos_seccion",
                to="inventory.grupo",
                verbose_name="grupo",
            ),
        ),
        migrations.AddConstraint(
            model_name="poskdsgruposeccion",
            constraint=models.UniqueConstraint(
                fields=("grupo", "bodega"),
                name="pos_kds_gruposeccion_grupo_bodega_uniq",
            ),
        ),
    ]
