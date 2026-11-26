import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("nomina", "0027_conceptos_ausencia"),
    ]

    operations = [
        migrations.AddField(
            model_name="piladetalle",
            name="novedad_lma",
            field=models.BooleanField(
                default=False,
                verbose_name="licencia de maternidad",
            ),
        ),
        migrations.AddField(
            model_name="nominanovedadpila",
            name="prorroga_de",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="prorrogas",
                to="nomina.nominanovedadpila",
                verbose_name="prórroga de",
            ),
        ),
        migrations.AddField(
            model_name="nominanovedad",
            name="generada_por_detalle",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="novedades_generadas",
                to="nomina.nominadetalle",
                verbose_name="generada por el detalle",
            ),
        ),
        migrations.AddField(
            model_name="nominanovedad",
            name="origen_novedad",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="saldos_generados",
                to="nomina.nominanovedad",
                verbose_name="novedad de origen",
            ),
        ),
        migrations.AddField(
            model_name="contratoempleado",
            name="entidad_arl",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="contratos_arl",
                to="nomina.entidadnomina",
                verbose_name="ARL",
            ),
        ),
        migrations.AddField(
            model_name="nominaempresaconfig",
            name="entidad_arl_defecto",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="configs_arl_defecto",
                to="nomina.entidadnomina",
                verbose_name="ARL por defecto",
            ),
        ),
    ]
