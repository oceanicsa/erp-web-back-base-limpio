from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("ia", "0001_initial"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="iaconfiguracionempresa",
            options={
                "permissions": [
                    (
                        "manage_configuracion",
                        "Puede gestionar la configuración de OceanicIA de la empresa",
                    ),
                ],
                "verbose_name": "configuración IA empresa",
                "verbose_name_plural": "configuraciones IA empresa",
            },
        ),
    ]
