from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0069_erp_pyme_webhook_token"),
    ]

    operations = [
        migrations.AddField(
            model_name="erppymetipodocumentohabilitado",
            name="codigo_documento_oceanic",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Transacción Oceanic si difiere del código del tipo ERP Web.",
                max_length=20,
                verbose_name="código documento Oceanic",
            ),
        ),
    ]
