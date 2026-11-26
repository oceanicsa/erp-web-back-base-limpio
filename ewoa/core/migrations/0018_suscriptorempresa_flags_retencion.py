# Generated manually for flags fiscales empresa (retenciones).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0017_suscriptorempresa_tipo_persona"),
    ]

    operations = [
        migrations.AddField(
            model_name="suscriptorempresa",
            name="es_agente_retenedor",
            field=models.BooleanField(
                default=True,
                help_text="Si la empresa practica retención en la fuente en compras (FC/Doc soporte).",
                verbose_name="es agente retenedor",
            ),
        ),
        migrations.AddField(
            model_name="suscriptorempresa",
            name="es_exenta_retencion",
            field=models.BooleanField(
                default=False,
                help_text="Si es True, en ventas (FV) no se calcula retención automática (no le practican).",
                verbose_name="exenta de retención",
            ),
        ),
        migrations.AddField(
            model_name="suscriptorempresa",
            name="practicar_retencion_regimen_simple",
            field=models.BooleanField(
                default=False,
                help_text="Si es False (default), no se retiene a terceros O-47 / régimen simple.",
                verbose_name="practicar retención a régimen simple",
            ),
        ),
    ]
