# Generated manually for EN04 — NIT obligatorio en EntidadNomina (réplica tenant)

from django.db import migrations, models


def backfill_nit(apps, schema_editor):
    db_alias = schema_editor.connection.alias
    EntidadNomina = apps.get_model("nomina", "EntidadNomina")
    for entidad in EntidadNomina.objects.using(db_alias).all().order_by("id"):
        if entidad.nit:
            continue
        entidad.nit = str(900000000 + int(entidad.pk))
        entidad.save(update_fields=["nit"], using=db_alias)


class Migration(migrations.Migration):
    dependencies = [
        ("nomina", "0006_empleado_foto_estado_contrato_pdf"),
    ]

    operations = [
        migrations.AddField(
            model_name="entidadnomina",
            name="nit",
            field=models.CharField(
                blank=True,
                default="",
                max_length=15,
                verbose_name="NIT",
            ),
        ),
        migrations.RunPython(backfill_nit, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="entidadnomina",
            name="nit",
            field=models.CharField(max_length=15, verbose_name="NIT"),
        ),
    ]
