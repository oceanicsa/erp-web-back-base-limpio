from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("nomina", "0015_liquidada_parcial_reabrir"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="nominanovedad",
            options={
                "ordering": ["-fecha_fin", "-id"],
                "verbose_name": "nómina novedad",
                "verbose_name_plural": "nómina novedades",
            },
        ),
    ]
