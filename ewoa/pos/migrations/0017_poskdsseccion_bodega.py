# FK opcional de PosKdsSeccion a Bodega (KDS por bodega).

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0045_merge_20260413_1721"),
        ("pos", "0016_poscontroldiario_cuadre_caja_permiso"),
    ]

    operations = [
        migrations.AddField(
            model_name="poskdsseccion",
            name="bodega",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.RESTRICT,
                related_name="kds_secciones",
                to="inventory.bodega",
                verbose_name="bodega",
            ),
        ),
    ]
