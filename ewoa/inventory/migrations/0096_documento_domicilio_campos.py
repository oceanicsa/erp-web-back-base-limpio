# Generated manually for domicilio en documento (flujo tipo bolsas)

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("common", "0021_domiciliario"),
        ("inventory", "0095_merge_20260821_0955"),
    ]

    operations = [
        migrations.AddField(
            model_name="documento",
            name="domicilio_activo",
            field=models.BooleanField(
                default=False, verbose_name="domicilio activo"
            ),
        ),
        migrations.AddField(
            model_name="documento",
            name="domicilio_nombre",
            field=models.CharField(
                blank=True, max_length=250, null=True, verbose_name="domicilio nombre"
            ),
        ),
        migrations.AddField(
            model_name="documento",
            name="domicilio_telefono",
            field=models.CharField(
                blank=True,
                max_length=100,
                null=True,
                verbose_name="domicilio teléfono",
            ),
        ),
        migrations.AddField(
            model_name="documento",
            name="domicilio_direccion",
            field=models.TextField(
                blank=True, null=True, verbose_name="domicilio dirección"
            ),
        ),
        migrations.AddField(
            model_name="documento",
            name="domicilio_observacion",
            field=models.TextField(
                blank=True, null=True, verbose_name="domicilio observación"
            ),
        ),
        migrations.AddField(
            model_name="documento",
            name="domicilio_monto",
            field=models.DecimalField(
                blank=False,
                decimal_places=6,
                default=0,
                max_digits=20,
                verbose_name="domicilio monto",
            ),
        ),
        migrations.AddField(
            model_name="documento",
            name="domiciliario",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="documentos_domicilio",
                to="common.domiciliario",
                verbose_name="domiciliario",
            ),
        ),
    ]
