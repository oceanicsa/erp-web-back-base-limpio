# Generated manually for NominaConcepto.descripcion + freeze (QA S2 #8)

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("nomina", "0012_d6_salidas"),
    ]

    operations = [
        migrations.AddField(
            model_name="nominaconcepto",
            name="descripcion",
            field=models.CharField(
                blank=True,
                default="",
                max_length=500,
                verbose_name="descripción",
            ),
        ),
        migrations.AddField(
            model_name="nominaconceptocalculado",
            name="descripcion",
            field=models.CharField(
                blank=True,
                default="",
                max_length=500,
                verbose_name="descripción",
            ),
        ),
    ]
