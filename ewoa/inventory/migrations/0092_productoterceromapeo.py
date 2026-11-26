# Generated manually for ProductoTerceroMapeo (XML compra mapeo proveedor↔producto)

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("common", "0018_merge_20260728_0900"),
        ("inventory", "0091_documentoitemrelacion_origen_protect"),
    ]

    operations = [
        migrations.CreateModel(
            name="ProductoTerceroMapeo",
            fields=[
                (
                    "id",
                    models.AutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "codigo_producto_proveedor",
                    models.CharField(
                        max_length=100, verbose_name="código producto proveedor"
                    ),
                ),
                (
                    "producto",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="mapeos_terceros",
                        to="inventory.producto",
                        verbose_name="producto ERP",
                    ),
                ),
                (
                    "tercero",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="productos_mapeo",
                        to="common.tercero",
                        verbose_name="tercero (proveedor)",
                    ),
                ),
            ],
            options={
                "verbose_name": "mapeo producto tercero",
                "verbose_name_plural": "mapeos producto tercero",
                "db_table": "inu_producto_tercero_mapeo",
                "ordering": ["tercero_id", "codigo_producto_proveedor"],
            },
        ),
        migrations.AddIndex(
            model_name="productoterceromapeo",
            index=models.Index(
                fields=["tercero", "activo"], name="inu_product_tercero_762398_idx"
            ),
        ),
        migrations.AddIndex(
            model_name="productoterceromapeo",
            index=models.Index(
                fields=["producto"], name="inu_product_product_c67232_idx"
            ),
        ),
        migrations.AddConstraint(
            model_name="productoterceromapeo",
            constraint=models.UniqueConstraint(
                fields=("tercero", "codigo_producto_proveedor"),
                name="uq_inu_prod_tercero_mapeo_tercero_codigo",
            ),
        ),
    ]
