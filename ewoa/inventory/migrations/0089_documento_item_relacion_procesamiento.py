"""Generación de documentos a partir de otros: campos de procesamiento + relación."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0088_merge_0087_merge_0086_leaves_0087_merge_20260804_1120"),
    ]

    operations = [
        migrations.AddField(
            model_name="documentoitem",
            name="cantidad_procesada",
            field=models.DecimalField(
                blank=False,
                decimal_places=6,
                default=0,
                help_text="Suma de cantidades generadas hacia documentos destino.",
                max_digits=20,
                verbose_name="cantidad procesada",
            ),
        ),
        migrations.AddField(
            model_name="documentoitem",
            name="cantidad_pendiente",
            field=models.DecimalField(
                blank=False,
                decimal_places=6,
                default=0,
                help_text="cantidad - cantidad_procesada.",
                max_digits=20,
                verbose_name="cantidad pendiente",
            ),
        ),
        migrations.AddField(
            model_name="documentoitem",
            name="estado_procesamiento",
            field=models.SmallIntegerField(
                choices=[(0, "Pendiente"), (1, "Parcial"), (2, "Completo")],
                db_index=True,
                default=0,
                verbose_name="estado procesamiento",
            ),
        ),
        migrations.AddIndex(
            model_name="documentoitem",
            index=models.Index(
                fields=["estado_procesamiento"],
                name="inm_documen_estado__proc_idx",
            ),
        ),
        migrations.CreateModel(
            name="DocumentoItemRelacion",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "activo",
                    models.BooleanField(
                        blank=False, default=True, null=False, verbose_name="activo"
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "cantidad_generada",
                    models.DecimalField(
                        decimal_places=6,
                        default=0,
                        max_digits=20,
                        verbose_name="cantidad generada",
                    ),
                ),
                (
                    "item_destino",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="relaciones_como_destino",
                        to="inventory.documentoitem",
                        verbose_name="ítem destino",
                    ),
                ),
                (
                    "item_origen",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="relaciones_como_origen",
                        to="inventory.documentoitem",
                        verbose_name="ítem origen",
                    ),
                ),
            ],
            options={
                "verbose_name": "relación ítem documento",
                "verbose_name_plural": "relaciones ítem documento",
                "db_table": "inm_documento_item_relacion",
                "ordering": ["id"],
            },
        ),
        migrations.AddIndex(
            model_name="documentoitemrelacion",
            index=models.Index(
                fields=["item_origen"], name="inm_documen_item_or_idx"
            ),
        ),
        migrations.AddIndex(
            model_name="documentoitemrelacion",
            index=models.Index(
                fields=["item_destino"], name="inm_documen_item_de_idx"
            ),
        ),
        migrations.AddConstraint(
            model_name="documentoitemrelacion",
            constraint=models.UniqueConstraint(
                fields=("item_destino",), name="uq_inm_doc_item_rel_destino"
            ),
        ),
        # Inicializar cantidad_pendiente = cantidad para ítems existentes
        migrations.RunSQL(
            sql=(
                "UPDATE inm_documento_item "
                "SET cantidad_pendiente = cantidad, "
                "cantidad_procesada = 0, "
                "estado_procesamiento = 0 "
                "WHERE cantidad_pendiente = 0 AND cantidad_procesada = 0"
            ),
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
