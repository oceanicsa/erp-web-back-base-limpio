from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("nomina", "0040_vacacion_movimiento"),
    ]

    operations = [
        migrations.AddField(
            model_name="liquidacioncontrato",
            name="detalles_reliquidados",
            field=models.JSONField(
                blank=True,
                default=list,
                verbose_name="detalles reliquidados",
            ),
        ),
    ]
