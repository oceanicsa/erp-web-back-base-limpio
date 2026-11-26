from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0064_tipodeinventario_clasificacion"),
    ]

    operations = [
        migrations.AddField(
            model_name="tipodeinventario",
            name="concepto_compra",
            field=models.SmallIntegerField(
                choices=[
                    (0, "Ninguno"),
                    (1, "Compras"),
                    (2, "Servicios"),
                    (3, "Honorarios"),
                    (4, "Arrendamientos"),
                ],
                default=0,
                verbose_name="concepto compra",
            ),
        ),
    ]
