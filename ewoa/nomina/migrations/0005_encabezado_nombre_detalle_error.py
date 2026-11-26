from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("nomina", "0004_liquidacion"),
    ]

    operations = [
        migrations.AddField(
            model_name="nominaencabezado",
            name="nombre",
            field=models.CharField(default="", max_length=120, verbose_name="nombre"),
        ),
        migrations.AddField(
            model_name="nominadetalle",
            name="error_liquidacion",
            field=models.TextField(
                blank=True, null=True, verbose_name="error liquidación"
            ),
        ),
    ]
