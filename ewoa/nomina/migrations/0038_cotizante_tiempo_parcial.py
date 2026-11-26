from django.db import migrations


def sembrar_cotizante_51(apps, schema_editor):
    tipo = apps.get_model("nomina", "TipoCotizante")
    tipo.objects.update_or_create(
        codigo="51",
        defaults={
            "descripcion": "Trabajador de tiempo parcial",
            "activo": True,
        },
    )


class Migration(migrations.Migration):

    dependencies = [
        ("nomina", "0037_alter_dotacionentrega_valor_and_more"),
    ]

    operations = [
        migrations.RunPython(sembrar_cotizante_51, migrations.RunPython.noop),
    ]
