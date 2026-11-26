# Generated manually

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0034_rename_inv_prod_referencia_idx_inp_product_referen_eea647_idx"),
    ]

    operations = [
        migrations.CreateModel(
            name="DocumentoKds",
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
                    "kds_estado_items",
                    models.SmallIntegerField(
                        choices=[(0, "Pendiente"), (1, "En proceso"), (2, "Listos")],
                        default=0,
                        verbose_name="estado ítems KDS",
                    ),
                ),
                (
                    "kds_pedido_completado",
                    models.BooleanField(
                        default=False,
                        verbose_name="pedido KDS completado",
                    ),
                ),
                (
                    "kds_modo_servicio",
                    models.SmallIntegerField(
                        choices=[
                            (0, "Mesa"),
                            (1, "Para llevar"),
                            (2, "Domicilio"),
                        ],
                        default=0,
                        verbose_name="modo de servicio KDS",
                    ),
                ),
                (
                    "documento",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="documento_kds",
                        to="inventory.documento",
                        verbose_name="documento",
                    ),
                ),
            ],
            options={
                "verbose_name": "documento KDS",
                "verbose_name_plural": "documentos KDS",
                "db_table": "inm_documento_kds",
            },
        ),
        migrations.AddIndex(
            model_name="documentokds",
            index=models.Index(fields=["documento"], name="inm_doc_kds_documen_idx"),
        ),
    ]
