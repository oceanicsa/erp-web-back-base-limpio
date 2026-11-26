from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("nomina", "0024_pila_detalle_novedad_irl"),
    ]

    operations = [
        migrations.AddField(
            model_name="nominaencabezado",
            name="descripcion",
            field=models.CharField(
                blank=True,
                default="",
                max_length=300,
                verbose_name="descripción",
            ),
        ),
        migrations.AddField(
            model_name="nominaencabezado",
            name="fecha_pago",
            field=models.DateField(
                blank=True,
                null=True,
                verbose_name="fecha de pago",
            ),
        ),
    ]
