# Generated manually

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0034_rename_inv_prod_referencia_idx_inp_product_referen_eea647_idx"),
        ("pos", "0004_add_prefijo_to_pos_seccion_bodega"),
    ]

    operations = [
        migrations.CreateModel(
            name="PosKdsItemInfo",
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
                    "estado_preparacion",
                    models.IntegerField(
                        choices=[(0, "Pendiente"), (1, "Preparado/Listo")],
                        default=0,
                    ),
                ),
                (
                    "fin_preparacion",
                    models.DateTimeField(
                        blank=True,
                        null=True,
                        verbose_name="fin preparación",
                    ),
                ),
                (
                    "documento_item",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="documentos_items_info",
                        to="inventory.documentoitem",
                        verbose_name="documento item",
                    ),
                ),
            ],
            options={
                "verbose_name": "información item KDS",
                "verbose_name_plural": "información items KDS",
                "db_table": "pos_kds_item_info",
                "ordering": ["documento_item"],
            },
        ),
        migrations.AddIndex(
            model_name="poskdsiteminfo",
            index=models.Index(
                fields=["documento_item"],
                name="pos_kds_item_documen_idx",
            ),
        ),
    ]
