# Generated manually — retencion_manual en documento.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0080_log_retencion_aplicada"),
    ]

    operations = [
        migrations.AddField(
            model_name="documento",
            name="retencion_manual",
            field=models.BooleanField(
                default=False,
                help_text=(
                    "Si es True, el orquestador no recalcula ni sobrescribe "
                    "tot_valor_retefuente / tot_valor_reteica."
                ),
                verbose_name="retención manual",
            ),
        ),
    ]
