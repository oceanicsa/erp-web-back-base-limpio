from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("pos", "0033_merge_20260714_1029"),
    ]

    operations = [
        migrations.AddField(
            model_name="poscontroldiario",
            name="conteo_denominaciones",
            field=models.JSONField(
                blank=True,
                default=None,
                null=True,
                verbose_name="conteo por denominación al cierre",
            ),
        ),
        migrations.AddField(
            model_name="poscontroldiario",
            name="efectivo_contado",
            field=models.DecimalField(
                blank=True,
                decimal_places=6,
                max_digits=20,
                null=True,
                verbose_name="efectivo contado al cierre",
            ),
        ),
    ]
