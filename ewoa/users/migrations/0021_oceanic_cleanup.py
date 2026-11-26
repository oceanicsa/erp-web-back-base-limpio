# Generated manually — elimina ciclo proposito muerto y amplía contador racha

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0020_oceaniclogro_cumpleanos_3m"),
    ]

    operations = [
        migrations.DeleteModel(
            name="OceanicPropositoCiclo",
        ),
        migrations.AlterField(
            model_name="oceanicrachaventas",
            name="contador_actual",
            field=models.PositiveIntegerField(default=0),
        ),
    ]
