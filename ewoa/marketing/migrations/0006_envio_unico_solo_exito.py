# Unique por periodo solo cuando el envío fue exitoso (permite reintentos tras fallo SES).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("marketing", "0005_envio_tracking_indexes"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="enviomarketing",
            name="mkt_envio_unico_por_periodo",
        ),
        migrations.AddConstraint(
            model_name="enviomarketing",
            constraint=models.UniqueConstraint(
                fields=("regla", "tercero", "periodo_clave"),
                condition=models.Q(exito=True),
                name="mkt_envio_unico_por_periodo_exito",
            ),
        ),
    ]
