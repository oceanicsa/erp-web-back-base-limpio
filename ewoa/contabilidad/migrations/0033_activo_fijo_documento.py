# Generated manually for HU-AF-03 — ctm_activo_fijo_documento

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0074_merge_20260710_1156"),
        ("contabilidad", "0032_activo_fijo"),
    ]

    operations = [
        migrations.CreateModel(
            name="ActivoFijoDocumento",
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
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "cantidad",
                    models.DecimalField(
                        decimal_places=6,
                        default=0,
                        max_digits=20,
                        verbose_name="cantidad",
                    ),
                ),
                (
                    "valor_unitario",
                    models.DecimalField(
                        decimal_places=6,
                        default=0,
                        max_digits=18,
                        verbose_name="valor unitario",
                    ),
                ),
                (
                    "porcentaje_iva",
                    models.DecimalField(
                        decimal_places=4,
                        default=0,
                        max_digits=8,
                        verbose_name="porcentaje IVA",
                    ),
                ),
                (
                    "valor_iva",
                    models.DecimalField(
                        decimal_places=6,
                        default=0,
                        help_text="Calculado: cantidad × valor_unitario × (% IVA / 100)",
                        max_digits=20,
                        verbose_name="valor IVA",
                    ),
                ),
                (
                    "descuento_porcentaje",
                    models.DecimalField(
                        blank=True,
                        decimal_places=4,
                        default=0,
                        max_digits=8,
                        verbose_name="descuento %",
                    ),
                ),
                (
                    "descuento_valor",
                    models.DecimalField(
                        blank=True,
                        decimal_places=6,
                        default=0,
                        max_digits=18,
                        verbose_name="descuento valor",
                    ),
                ),
                (
                    "descuento_total",
                    models.DecimalField(
                        decimal_places=6,
                        default=0,
                        help_text=(
                            "((cantidad × valor_unitario) × %descuento / 100) "
                            "+ descuento_valor"
                        ),
                        max_digits=20,
                        verbose_name="descuento total",
                    ),
                ),
                (
                    "valor_total",
                    models.DecimalField(
                        decimal_places=6,
                        default=0,
                        help_text=(
                            "(cantidad × valor_unitario) + valor_iva − descuento_total"
                        ),
                        max_digits=20,
                        verbose_name="valor total",
                    ),
                ),
                (
                    "activo_fijo",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="documentos_compra",
                        to="contabilidad.activofijo",
                        verbose_name="activo fijo",
                    ),
                ),
                (
                    "bodega",
                    models.ForeignKey(
                        help_text="Heredada de la cabecera FC (RN-09); no impacta kardex.",
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="activos_fijos_documento",
                        to="inventory.bodega",
                        verbose_name="bodega",
                    ),
                ),
                (
                    "documento",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="activos_fijos_documento",
                        to="inventory.documento",
                        verbose_name="documento",
                    ),
                ),
            ],
            options={
                "verbose_name": "activo fijo documento",
                "verbose_name_plural": "activos fijos documento",
                "db_table": "ctm_activo_fijo_documento",
                "ordering": ["id"],
            },
        ),
    ]
