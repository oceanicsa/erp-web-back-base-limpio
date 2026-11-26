from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("nomina", "0041_liquidacion_detalles_reliquidados"),
    ]

    operations = [
        migrations.AlterField(
            model_name="vacacionmovimiento",
            name="dias_habiles",
            field=models.DecimalField(
                decimal_places=4,
                max_digits=8,
                verbose_name="días hábiles",
            ),
        ),
    ]
