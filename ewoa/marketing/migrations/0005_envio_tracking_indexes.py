"""Índices y unicidad en tracking de envíos."""

from django.db import migrations, models


def _normalizar_tokens_vacios(apps, schema_editor):
    EnvioMarketing = apps.get_model("marketing", "EnvioMarketing")
    db_alias = schema_editor.connection.alias
    EnvioMarketing.objects.using(db_alias).filter(token_seguimiento="").update(
        token_seguimiento=None
    )


class Migration(migrations.Migration):

    dependencies = [
        ("marketing", "0004_remove_segmentomarketing_solo_con_marketing"),
    ]

    operations = [
        migrations.AlterField(
            model_name="enviomarketing",
            name="token_seguimiento",
            field=models.CharField(
                blank=True,
                db_index=True,
                max_length=64,
                null=True,
                verbose_name="token de seguimiento",
            ),
        ),
        migrations.RunPython(_normalizar_tokens_vacios, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="enviomarketing",
            name="message_id",
            field=models.CharField(
                blank=True,
                db_index=True,
                max_length=255,
                verbose_name="id del mensaje",
            ),
        ),
        migrations.AlterField(
            model_name="enviomarketing",
            name="token_seguimiento",
            field=models.CharField(
                blank=True,
                db_index=True,
                max_length=64,
                null=True,
                unique=True,
                verbose_name="token de seguimiento",
            ),
        ),
    ]
