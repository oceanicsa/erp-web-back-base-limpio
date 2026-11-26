# Generated manually

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0038_fix_documento_mesa_field"),
        ("pos", "0007_poskdsiteminfo_hora_lista_hora_completada_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="PosKdsItemEliminado",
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
                    "producto_grupo_id",
                    models.PositiveIntegerField(
                        blank=True,
                        db_index=True,
                        help_text="ID del grupo del producto al eliminar; filtra qué sección KDS ve el aviso.",
                        null=True,
                        verbose_name="grupo producto (snapshot)",
                    ),
                ),
                (
                    "producto_cod",
                    models.CharField(
                        blank=True,
                        default="",
                        max_length=100,
                        verbose_name="código producto",
                    ),
                ),
                (
                    "producto_desc",
                    models.CharField(
                        blank=True,
                        default="",
                        max_length=500,
                        verbose_name="descripción producto",
                    ),
                ),
                (
                    "cantidad",
                    models.DecimalField(
                        decimal_places=6,
                        max_digits=20,
                        verbose_name="cantidad",
                    ),
                ),
                (
                    "observaciones",
                    models.TextField(blank=True, default="", verbose_name="observaciones"),
                ),
                (
                    "documento",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="kds_items_eliminados",
                        to="inventory.documento",
                        verbose_name="documento",
                    ),
                ),
            ],
            options={
                "verbose_name": "ítem KDS eliminado",
                "verbose_name_plural": "ítems KDS eliminados",
                "db_table": "pos_kds_item_eliminado",
                "ordering": ["id"],
            },
        ),
        migrations.AddIndex(
            model_name="poskdsitemeliminado",
            index=models.Index(fields=["documento"], name="pos_kds_item_elim_doc_idx"),
        ),
    ]
