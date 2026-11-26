from decimal import Decimal

from django.db import migrations, models


def sembrar_reglas_noviembre(apps, schema_editor):
    tipo = apps.get_model("nomina", "TipoCotizante")
    tipo.objects.filter(codigo="12").update(activo=False)
    tipo.objects.update_or_create(
        codigo="23",
        defaults={
            "descripcion": "Estudiante solo riesgo laboral",
            "activo": True,
        },
    )
    tabla = apps.get_model("nomina", "TablaRangoLey")
    for cant, porcentaje in (
        ("4", "1"),
        ("16", "1.2"),
        ("17", "1.4"),
        ("18", "1.6"),
        ("19", "1.8"),
        ("20", "2"),
    ):
        tabla.objects.filter(codigo="FSP", cant_smmlv=Decimal(cant)).update(
            porcentaje=Decimal(porcentaje)
        )


class Migration(migrations.Migration):

    dependencies = [
        ("nomina", "0038_cotizante_tiempo_parcial"),
    ]

    operations = [
        migrations.AddField(
            model_name="nominaempresaconfig",
            name="plantilla_certificado",
            field=models.TextField(
                blank=True,
                default="",
                verbose_name="plantilla del certificado laboral",
            ),
        ),
        migrations.AddField(
            model_name="nominaempresaconfig",
            name="quincena_intereses_cesantias",
            field=models.PositiveSmallIntegerField(
                default=1,
                verbose_name="quincena de intereses de cesantías",
            ),
        ),
        migrations.AddField(
            model_name="liquidacioncontrato",
            name="detalles_generados",
            field=models.JSONField(
                blank=True,
                default=list,
                verbose_name="detalles generados",
            ),
        ),
        migrations.AddField(
            model_name="pilaplanilla",
            name="tipo_planilla",
            field=models.CharField(
                default="E",
                max_length=1,
                verbose_name="tipo de planilla",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="pilaplanilla",
            name="pila_planilla_periodo_version_uniq",
        ),
        migrations.AddConstraint(
            model_name="pilaplanilla",
            constraint=models.UniqueConstraint(
                fields=("anio", "mes", "version_pila", "tipo_planilla"),
                name="pila_planilla_periodo_version_uniq",
            ),
        ),
        migrations.RunPython(
            sembrar_reglas_noviembre, migrations.RunPython.noop
        ),
    ]
