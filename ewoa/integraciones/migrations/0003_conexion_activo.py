from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("integraciones", "0002_conexion_y_cliente_conexion_id"),
    ]

    operations = [
        migrations.AddField(
            model_name="integracionconexion",
            name="activo",
            field=models.BooleanField(default=True, verbose_name="activo"),
        ),
    ]
