from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("nomina", "0016_nominanovedad_verbose_name"),
    ]

    operations = [
        migrations.AddField(
            model_name="nominaconceptocalculado",
            name="es_novedad",
            field=models.BooleanField(
                default=False, verbose_name="originada en novedad"
            ),
        ),
    ]
