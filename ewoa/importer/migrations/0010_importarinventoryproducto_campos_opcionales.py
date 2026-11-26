# Productos: solo descripción obligatoria en plantilla de importación

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("importer", "0009_importarcoretipodeinventario_clasificacion"),
    ]

    operations = [
        migrations.AlterField(
            model_name="importarinventoryproducto",
            name="codigo",
            field=models.CharField(blank=True, max_length=100, null=True),
        ),
        migrations.AlterField(
            model_name="importarinventoryproducto",
            name="descripcion",
            field=models.CharField(max_length=250),
        ),
        migrations.AlterField(
            model_name="importarinventoryproducto",
            name="unidad_medida_descripcion",
            field=models.CharField(blank=True, max_length=250, null=True),
        ),
        migrations.AlterField(
            model_name="importarinventoryproducto",
            name="grupo_descripcion",
            field=models.CharField(blank=True, max_length=250, null=True),
        ),
        migrations.AlterField(
            model_name="importarinventoryproducto",
            name="sub_grupo_descripcion",
            field=models.CharField(blank=True, max_length=250, null=True),
        ),
        migrations.AlterField(
            model_name="importarinventoryproducto",
            name="tipo_inventario_descripcion",
            field=models.CharField(blank=True, max_length=250, null=True),
        ),
        migrations.AlterField(
            model_name="importarinventoryproducto",
            name="tarifa_iva_descripcion",
            field=models.CharField(blank=True, max_length=250, null=True),
        ),
        migrations.AlterField(
            model_name="importarinventoryproducto",
            name="tarifa_inc_descripcion",
            field=models.CharField(blank=True, max_length=250, null=True),
        ),
        migrations.AlterField(
            model_name="importarinventoryproducto",
            name="tarifa_ibua_descripcion",
            field=models.CharField(blank=True, max_length=250, null=True),
        ),
    ]
