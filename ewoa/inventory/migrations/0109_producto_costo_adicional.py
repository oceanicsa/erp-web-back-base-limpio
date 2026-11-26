from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0108_merge_20260917_1506"),
    ]

    operations = [
        migrations.AddField(
            model_name="producto",
            name="costo_adicional",
            field=models.DecimalField(
                blank=False,
                decimal_places=4,
                default=0,
                help_text=(
                    "Valor fijo por unidad del kit (empaque, mano de obra, etc.) "
                    "sumado al costo de los componentes."
                ),
                max_digits=12,
                verbose_name="costo adicional kit",
            ),
        ),
    ]
