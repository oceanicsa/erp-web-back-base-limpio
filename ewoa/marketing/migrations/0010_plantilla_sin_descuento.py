"""El descuento del cupón vive en la campaña (regla), no en la plantilla."""

from django.db import migrations, models


def copiar_descuento_plantilla_a_regla(apps, schema_editor):
    db_alias = schema_editor.connection.alias
    ReglaCampania = apps.get_model("marketing", "ReglaCampania")
    PlantillaMensajeMarketing = apps.get_model("marketing", "PlantillaMensajeMarketing")

    plantillas = {
        plantilla.pk: plantilla
        for plantilla in PlantillaMensajeMarketing.objects.using(db_alias).all()
    }
    for regla in ReglaCampania.objects.using(db_alias).exclude(
        plantilla_id__isnull=True
    ):
        plantilla = plantillas.get(regla.plantilla_id)
        if plantilla is None:
            continue
        valor = plantilla.valor_descuento
        if valor is None or valor <= 0:
            continue
        regla.tipo_descuento = plantilla.tipo_descuento
        regla.valor_descuento = valor
        regla.save(
            using=db_alias,
            update_fields=["tipo_descuento", "valor_descuento"],
        )


class Migration(migrations.Migration):

    dependencies = [
        ("marketing", "0009_plantilla_descuento"),
    ]

    operations = [
        migrations.RunPython(
            copiar_descuento_plantilla_a_regla,
            migrations.RunPython.noop,
        ),
        migrations.RemoveField(
            model_name="plantillamensajemarketing",
            name="tipo_descuento",
        ),
        migrations.RemoveField(
            model_name="plantillamensajemarketing",
            name="valor_descuento",
        ),
        migrations.AlterField(
            model_name="plantillamensajemarketing",
            name="cuerpo",
            field=models.TextField(
                help_text=(
                    "Texto del correo. Variables disponibles: "
                    "{{cliente}}, {{empresa}}, {{visitas}}, {{dias_inactividad}}"
                ),
                verbose_name="cuerpo",
            ),
        ),
    ]
