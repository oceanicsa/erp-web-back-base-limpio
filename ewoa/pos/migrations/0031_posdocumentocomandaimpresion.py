import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0071_estandar_delete_documento_permiso"),
        ("pos", "0030_rename_pos_moneder_bodega__a8f3c2_idx_pos_moneder_bodega__617512_idx_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="PosDocumentoComandaImpresion",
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
                        default=True,
                        help_text="Indica si el registro está activo",
                        verbose_name="activo",
                    ),
                ),
                (
                    "created_at",
                    models.DateTimeField(
                        auto_now_add=True, verbose_name="fecha de creación"
                    ),
                ),
                (
                    "updated_at",
                    models.DateTimeField(
                        auto_now=True, verbose_name="fecha de actualización"
                    ),
                ),
                (
                    "ultimo_lote_item_ids",
                    models.JSONField(
                        blank=True,
                        default=list,
                        help_text="Lista de PK de DocumentoItem incluidos en la última impresión de comanda.",
                        verbose_name="ids ítems último lote impreso",
                    ),
                ),
                (
                    "historico_impresion_item_ids",
                    models.JSONField(
                        blank=True,
                        default=list,
                        help_text="Acumulado de DocumentoItem que ya salieron en alguna comanda impresa.",
                        verbose_name="ids ítems ya impresos alguna vez",
                    ),
                ),
                (
                    "documento",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="comanda_impresion_estado",
                        to="inventory.documento",
                        verbose_name="documento",
                    ),
                ),
            ],
            options={
                "verbose_name": "estado impresión comanda",
                "verbose_name_plural": "estados impresión comanda",
                "db_table": "pos_documento_comanda_impresion",
            },
        ),
    ]
