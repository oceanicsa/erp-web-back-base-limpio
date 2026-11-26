# Config Oceanic sistext — codigo_documento y patron_contable.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0063_erp_pyme_integracion"),
    ]

    operations = [
        migrations.AddField(
            model_name="erppymeintegracionconfig",
            name="codigo_documento_oceanic",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Transacción Oceanic (ej. FV). Si vacío, usa código del tipo documento ERP Web.",
                max_length=20,
                verbose_name="código documento Oceanic",
            ),
        ),
        migrations.AddField(
            model_name="erppymeintegracionconfig",
            name="patron_contable_oceanic",
            field=models.CharField(
                blank=True,
                default="",
                max_length=20,
                verbose_name="patrón contable Oceanic",
            ),
        ),
    ]
