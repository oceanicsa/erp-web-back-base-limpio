from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0072_merge_importacion_saldos_contabilidad_ejecucion"),
    ]

    operations = [
        migrations.AddField(
            model_name="erppymeenvio",
            name="payload_envio",
            field=models.JSONField(
                blank=True,
                default=dict,
                verbose_name="body enviado a Oceanic",
            ),
        ),
    ]
