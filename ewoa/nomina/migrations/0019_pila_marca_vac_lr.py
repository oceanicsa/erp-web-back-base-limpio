from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("nomina", "0018_concepto_calculado_cantidad"),
    ]

    operations = [
        migrations.AddField(
            model_name="piladetalle",
            name="marca_vac_lr",
            field=models.CharField(
                blank=True,
                default="",
                max_length=1,
                verbose_name="marca VAC/LR",
            ),
        ),
    ]
