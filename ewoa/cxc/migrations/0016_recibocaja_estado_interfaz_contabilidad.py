from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("cxc", "0015_cuentabancariacaja_numero_cuenta_opcional"),
    ]

    operations = [
        migrations.AddField(
            model_name="recibocaja",
            name="estado_interfaz_contabilidad",
            field=models.PositiveSmallIntegerField(
                choices=[
                    (0, "Sin interfazar"),
                    (1, "Interfazado"),
                    (5, "En proceso interfaz"),
                ],
                default=0,
                verbose_name="estado interfaz contabilidad",
            ),
        ),
    ]
