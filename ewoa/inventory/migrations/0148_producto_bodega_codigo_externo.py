"""Código externo en producto y bodega para integración ERP Pyme."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0147_estandar_permisos_modulo_separado"),
    ]

    operations = [
        migrations.AddField(
            model_name="producto",
            name="codigo_externo",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Código del producto en Oceanic ERP Pyme (mapeo sistext).",
                max_length=50,
                verbose_name="código externo (ERP Pyme)",
            ),
        ),
        migrations.AddField(
            model_name="bodega",
            name="codigo_externo",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Código de la bodega en Oceanic ERP Pyme.",
                max_length=50,
                verbose_name="código externo (ERP Pyme)",
            ),
        ),
    ]