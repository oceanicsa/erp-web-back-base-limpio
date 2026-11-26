# Generated manually — verbose_name / help_text en LogRetencionAplicada

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0081_documento_retencion_manual"),
    ]

    operations = [
        migrations.AlterField(
            model_name="logretencionaplicada",
            name="documento",
            field=models.ForeignKey(
                help_text=(
                    "CASCADE intencional: los logs viven con el documento. "
                    "No usar como archivo permanente post-borrado."
                ),
                on_delete=django.db.models.deletion.CASCADE,
                related_name="logs_retencion_aplicada",
                to="inventory.documento",
                verbose_name="documento",
            ),
        ),
        migrations.AlterField(
            model_name="logretencionaplicada",
            name="valor_retefuente",
            field=models.DecimalField(
                decimal_places=6,
                default=0,
                max_digits=20,
                verbose_name="valor retefuente",
            ),
        ),
        migrations.AlterField(
            model_name="logretencionaplicada",
            name="valor_reteica",
            field=models.DecimalField(
                decimal_places=6,
                default=0,
                max_digits=20,
                verbose_name="valor reteica",
            ),
        ),
    ]
