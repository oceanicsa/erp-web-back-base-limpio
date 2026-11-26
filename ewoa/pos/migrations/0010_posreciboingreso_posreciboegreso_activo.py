# Activos alineados a CreateUpdateMixin en recibos POS

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("pos", "0009_recibos_ingreso_egreso"),
    ]

    operations = [
        migrations.AddField(
            model_name="posreciboingreso",
            name="activo",
            field=models.BooleanField(
                default=True,
                verbose_name="activo",
            ),
        ),
        migrations.AddField(
            model_name="posreciboegreso",
            name="activo",
            field=models.BooleanField(
                default=True,
                verbose_name="activo",
            ),
        ),
    ]
