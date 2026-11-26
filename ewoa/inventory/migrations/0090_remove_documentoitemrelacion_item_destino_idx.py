"""Quita índice duplicado en item_destino (ya cubierto por UniqueConstraint)."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0089_documento_item_relacion_procesamiento"),
    ]

    operations = [
        migrations.RemoveIndex(
            model_name="documentoitemrelacion",
            name="inm_documen_item_de_idx",
        ),
        migrations.AlterField(
            model_name="documentoitemrelacion",
            name="item_destino",
            field=models.ForeignKey(
                db_index=False,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="relaciones_como_destino",
                to="inventory.documentoitem",
                verbose_name="ítem destino",
            ),
        ),
    ]
