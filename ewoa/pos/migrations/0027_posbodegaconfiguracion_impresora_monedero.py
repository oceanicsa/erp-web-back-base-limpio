from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("pos", "0026_alter_poskdsseccion_bodega"),
    ]

    operations = [
        migrations.AddField(
            model_name="posbodegaconfiguracion",
            name="impresora_id",
            field=models.PositiveBigIntegerField(
                blank=True,
                null=True,
                verbose_name="ID impresora PrintNode (monedero)",
            ),
        ),
        migrations.AddField(
            model_name="posbodegaconfiguracion",
            name="nombre_impresora",
            field=models.CharField(
                blank=True,
                max_length=255,
                null=True,
                verbose_name="nombre impresora PrintNode",
            ),
        ),
    ]
