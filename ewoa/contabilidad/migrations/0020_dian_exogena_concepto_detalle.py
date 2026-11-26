import django.core.validators
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0019_dian_exogena_formato_export_print_permissions"),
    ]

    operations = [
        migrations.CreateModel(
            name="DianExogenaConceptoCuentaDevolucion",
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
                    "concepto",
                    models.ForeignKey(
                        db_index=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="cuentas_devolucion",
                        to="contabilidad.dianexogenaconcepto",
                        verbose_name="concepto",
                    ),
                ),
                (
                    "cuenta_contable",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="dian_exogena_conceptos_devolucion",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta contable",
                    ),
                ),
            ],
            options={
                "verbose_name": "concepto exógena cuenta devolución",
                "verbose_name_plural": "conceptos exógena cuentas devolución",
                "db_table": "ctp_dian_exogena_concepto_cuenta_devolucion",
                "ordering": ["concepto_id", "cuenta_contable_id"],
            },
        ),
        migrations.CreateModel(
            name="DianExogenaConceptoComprobanteExcluir",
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
                    "concepto",
                    models.ForeignKey(
                        db_index=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="comprobantes_excluir",
                        to="contabilidad.dianexogenaconcepto",
                        verbose_name="concepto",
                    ),
                ),
                (
                    "tipo_comprobante",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="dian_exogena_conceptos_excluidos",
                        to="contabilidad.tipocomprobante",
                        verbose_name="tipo comprobante",
                    ),
                ),
            ],
            options={
                "verbose_name": "concepto exógena comprobante excluir",
                "verbose_name_plural": "conceptos exógena comprobantes excluir",
                "db_table": "ctp_dian_exogena_concepto_comprobante_excluir",
                "ordering": ["concepto_id", "tipo_comprobante_id"],
            },
        ),
        migrations.CreateModel(
            name="DianExogenaCuentaContable",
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
                    "identificador_columna_destino",
                    models.PositiveSmallIntegerField(
                        validators=[django.core.validators.MinValueValidator(1)],
                        verbose_name="identificador columna destino",
                    ),
                ),
                (
                    "modo_calculo_valor",
                    models.CharField(
                        choices=[
                            ("I", "Interno"),
                            ("D", "Débitos"),
                            ("C", "Créditos"),
                            ("DC", "Débitos - Créditos"),
                            ("CD", "Créditos - Débitos"),
                        ],
                        max_length=2,
                        verbose_name="modo cálculo valor",
                    ),
                ),
                (
                    "concepto",
                    models.ForeignKey(
                        db_index=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="cuentas_contables",
                        to="contabilidad.dianexogenaconcepto",
                        verbose_name="concepto",
                    ),
                ),
                (
                    "cuenta_contable",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="dian_exogena_cuentas_contables",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta contable",
                    ),
                ),
            ],
            options={
                "verbose_name": "cuenta contable exógena",
                "verbose_name_plural": "cuentas contables exógena",
                "db_table": "ctp_dian_exogena_cuenta_contable",
                "ordering": ["concepto_id", "cuenta_contable_id"],
            },
        ),
        migrations.AddConstraint(
            model_name="dianexogenaconceptocuentadevolucion",
            constraint=models.UniqueConstraint(
                fields=("concepto", "cuenta_contable"),
                name="uq_ctp_dex_con_cuenta_dev_concepto_cuenta",
            ),
        ),
        migrations.AddConstraint(
            model_name="dianexogenaconceptocomprobanteexcluir",
            constraint=models.UniqueConstraint(
                fields=("concepto", "tipo_comprobante"),
                name="uq_ctp_dex_con_comp_exc_concepto_tipo",
            ),
        ),
        migrations.AddConstraint(
            model_name="dianexogenacuentacontable",
            constraint=models.UniqueConstraint(
                fields=("concepto", "cuenta_contable"),
                name="uq_ctp_dex_cuenta_cont_concepto_cuenta",
            ),
        ),
    ]
