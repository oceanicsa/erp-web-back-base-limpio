# ERP Pyme v2 — token IPC webhook y campos Oceanic en historial.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0067_merge_20260910_0823"),
    ]

    operations = [
        migrations.AddField(
            model_name="erppymeintegracionconfig",
            name="ipc_token_cifrado",
            field=models.TextField(
                blank=True,
                default="",
                help_text="Bearer Pasarela_Token_Notificar_Entrega para recibir IPC.",
                verbose_name="token IPC webhook cifrado",
            ),
        ),
        migrations.AddField(
            model_name="erppymeenvio",
            name="documento_id_oceanic",
            field=models.BigIntegerField(
                blank=True,
                null=True,
                verbose_name="ID documento Oceanic",
            ),
        ),
        migrations.AddField(
            model_name="erppymeenvio",
            name="numero_documento_oceanic",
            field=models.CharField(
                blank=True,
                default="",
                max_length=60,
                verbose_name="número documento Oceanic",
            ),
        ),
    ]
