# Campos alineados con Producto.obtener_campos_importar (detalles, kit, licor, etc.)

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("importer", "0007_alter_importarinventorydocumento_origen"),
    ]

    operations = [
        migrations.AddField(
            model_name="importarinventoryproducto",
            name="detalles",
            field=models.CharField(blank=True, max_length=500, null=True),
        ),
        migrations.AddField(
            model_name="importarinventoryproducto",
            name="es_kit",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="importarinventoryproducto",
            name="con_impuesto_licor",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="importarinventoryproducto",
            name="tipo_impuesto_licor_descripcion",
            field=models.CharField(blank=True, max_length=250, null=True),
        ),
        migrations.AddField(
            model_name="importarinventoryproducto",
            name="grado_alcohol",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                default=0,
                max_digits=6,
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="importarinventoryproducto",
            name="con_impuesto_cigarrillo",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="importarinventoryproducto",
            name="cantidad_de_unidades",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                default=0,
                max_digits=6,
                null=True,
            ),
        ),
    ]
