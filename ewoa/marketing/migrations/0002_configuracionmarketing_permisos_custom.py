from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("marketing", "0001_initial"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="configuracionmarketing",
            options={
                "permissions": [
                    (
                        "marketing_enviar",
                        "Ejecutar campañas de servicio al cliente",
                    ),
                    (
                        "marketing_export",
                        "Exportar reportes de servicio al cliente",
                    ),
                ],
                "verbose_name": "configuración de servicio al cliente",
                "verbose_name_plural": "configuraciones de servicio al cliente",
            },
        ),
    ]
