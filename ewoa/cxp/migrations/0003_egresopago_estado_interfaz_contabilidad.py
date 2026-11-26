from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("cxp", "0002_egreso_valores_excedente_ajuste"),
    ]

    operations = [
        migrations.AddField(
            model_name="egresopago",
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
