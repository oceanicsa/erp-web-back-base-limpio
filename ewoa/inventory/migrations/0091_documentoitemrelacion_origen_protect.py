# Generated manually for code-review fixes (PROTECT origen + drop duplicate index)

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0090_remove_documentoitemrelacion_item_destino_idx"),
    ]

    operations = [
        migrations.RemoveIndex(
            model_name="documentoitemrelacion",
            name="inm_documen_item_or_idx",
        ),
        migrations.AlterField(
            model_name="documentoitemrelacion",
            name="item_origen",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="relaciones_como_origen",
                to="inventory.documentoitem",
                verbose_name="ítem origen",
            ),
        ),
    ]
