from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0018_suscriptorempresa_flags_retencion"),
    ]

    operations = [
        migrations.AlterField(
            model_name="configuraciongeneral",
            name="valor_texto",
            field=models.CharField(
                blank=True,
                max_length=250,
                null=True,
                verbose_name="valor de texto",
            ),
        ),
    ]
