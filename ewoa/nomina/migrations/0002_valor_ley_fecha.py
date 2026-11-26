from datetime import date

from django.db import migrations, models


def backfill_fecha_y_quitar_uvt(apps, schema_editor):
    db_alias = schema_editor.connection.alias
    ValorLey = apps.get_model("nomina", "ValorLey")
    ValorLey.objects.using(db_alias).filter(codigo="UVT").delete()
    for row in ValorLey.objects.using(db_alias).all():
        row.fecha = row.vigencia_desde or date(row.anio, 1, 1)
        row.save(update_fields=["fecha"], using=db_alias)


class Migration(migrations.Migration):
    dependencies = [
        ("nomina", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="valorley",
            name="fecha",
            field=models.DateField(
                db_index=True, null=True, verbose_name="fecha de vigencia"
            ),
        ),
        migrations.RunPython(backfill_fecha_y_quitar_uvt, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="valorley",
            name="fecha",
            field=models.DateField(db_index=True, verbose_name="fecha de vigencia"),
        ),
        migrations.RemoveConstraint(
            model_name="valorley",
            name="nop_valor_ley_codigo_anio_uniq",
        ),
        migrations.RemoveField(model_name="valorley", name="anio"),
        migrations.RemoveField(model_name="valorley", name="vigencia_desde"),
        migrations.RemoveField(model_name="valorley", name="vigencia_hasta"),
        migrations.AlterField(
            model_name="valorley",
            name="codigo",
            field=models.CharField(
                choices=[
                    ("SMLV", "Salario mínimo legal vigente"),
                    ("PCT_SALUD_EMPLEADO", "% Salud empleado"),
                    ("PCT_SALUD_EMPLEADOR", "% Salud empleador"),
                    ("PCT_PENSION_EMPLEADO", "% Pensión empleado"),
                    ("PCT_PENSION_EMPLEADOR", "% Pensión empleador"),
                    ("AUXILIO_TRANSPORTE", "Auxilio de transporte"),
                    ("RECARGO_HE_DIURNA", "Recargo HE diurna"),
                    ("RECARGO_HE_NOCTURNA", "Recargo HE nocturna"),
                    ("RECARGO_DOMINICAL", "Recargo dominical / festivo"),
                    ("TOPE_IBC_MIN_SMMLV", "Tope IBC mínimo (SMMLV)"),
                    ("TOPE_IBC_MAX_SMMLV", "Tope IBC máximo (SMMLV)"),
                    ("TOPE_AUXILIO_SMMLV", "Tope auxilio transporte (SMMLV)"),
                    ("PCT_INTEGRAL_IBC", "% IBC salario integral"),
                    ("JORNADA_SEMANAL_HORAS", "Jornada semanal (horas)"),
                ],
                db_index=True,
                max_length=40,
                verbose_name="código",
            ),
        ),
        migrations.AlterModelOptions(
            name="valorley",
            options={
                "ordering": ["-fecha", "codigo"],
                "verbose_name": "valor de ley",
                "verbose_name_plural": "valores de ley",
            },
        ),
        migrations.AddConstraint(
            model_name="valorley",
            constraint=models.UniqueConstraint(
                fields=("codigo", "fecha"),
                name="nop_valor_ley_codigo_fecha_uniq",
            ),
        ),
    ]
