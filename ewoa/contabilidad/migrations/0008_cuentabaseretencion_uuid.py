from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0007_cuenta_base_retencion"),
    ]

    operations = [
        migrations.AddField(
            model_name="cuentabaseretencion",
            name="uuid",
            field=models.UUIDField(
                blank=True,
                db_index=True,
                editable=False,
                null=True,
                unique=True,
                verbose_name="uuid",
            ),
        ),
    ]
