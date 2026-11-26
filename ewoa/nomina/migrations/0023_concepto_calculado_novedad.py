import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("nomina", "0022_detalle_desprendible_enviado"),
    ]

    operations = [
        migrations.AddField(
            model_name="nominaconceptocalculado",
            name="novedad",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="conceptos_calculados",
                to="nomina.nominanovedad",
                verbose_name="novedad",
            ),
        ),
    ]
