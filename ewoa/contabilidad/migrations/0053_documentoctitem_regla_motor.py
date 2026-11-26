# Generated manually — metadatos del motor en ítems contables (sin usar observaciones).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0052_config_rete_ica_cuentas_globales"),
    ]

    operations = [
        migrations.AddField(
            model_name="documentoctitem",
            name="regla_motor",
            field=models.JSONField(
                blank=True,
                default=dict,
                help_text=(
                    "Metadatos estructurados del motor de reglas "
                    "(capa forma_pago / retencion / tipo_inventario / gasto / …). "
                    "Sustituye el parseo de observaciones."
                ),
                verbose_name="regla motor",
            ),
        ),
        migrations.AddField(
            model_name="documentoctanuladoitem",
            name="regla_motor",
            field=models.JSONField(
                blank=True,
                default=dict,
                help_text="Copia de regla_motor del ítem original al anular.",
                verbose_name="regla motor",
            ),
        ),
    ]
