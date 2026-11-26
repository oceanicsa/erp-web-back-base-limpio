# Generated manually for ctp_cierre_contable models

import django.db.models.deletion
import ewoa.core.utils.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("common", "0015_alter_periodo_options"),
        ("contabilidad", "0017_cuenta_base_retencion_cuenta_unica"),
    ]

    operations = [
        migrations.CreateModel(
            name="CierreContable",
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
                (
                    "descripcion",
                    models.CharField(
                        max_length=250,
                        unique=True,
                        validators=[ewoa.core.utils.validators.validar_descripcion],
                        verbose_name="descripción",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "centro_costo_de_cierre",
                    models.ForeignKey(
                        blank=True,
                        help_text="Vacío: generar un movimiento por cada centro de costo al ejecutar el cierre.",
                        null=True,
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="cierres_contables_centro_costo_cierre",
                        to="common.centrodecosto",
                        verbose_name="centro de costo de cierre",
                    ),
                ),
                (
                    "cuenta_de_cierre",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="cierres_contables_cuenta_cierre",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta de cierre",
                    ),
                ),
                (
                    "tercero_de_cierre",
                    models.ForeignKey(
                        blank=True,
                        help_text="Vacío: generar un movimiento por cada NIT al ejecutar el cierre.",
                        null=True,
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="cierres_contables_tercero_cierre",
                        to="common.tercero",
                        verbose_name="tercero de cierre",
                    ),
                ),
                (
                    "tipo_comprobante",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="cierres_contables",
                        to="contabilidad.tipocomprobante",
                        verbose_name="tipo de comprobante",
                    ),
                ),
            ],
            options={
                "verbose_name": "cierre contable",
                "verbose_name_plural": "cierres contables",
                "db_table": "ctp_cierre_contable",
                "ordering": ["descripcion"],
            },
        ),
        migrations.CreateModel(
            name="CierreContableCuentaCerrar",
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
                    "cierre_contable",
                    models.ForeignKey(
                        db_index=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="cuentas_cerrar",
                        to="contabilidad.cierrecontable",
                        verbose_name="cierre contable",
                    ),
                ),
                (
                    "cuenta_contable_cerrar",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="cierres_contables_cuenta_cerrar",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta contable a cerrar",
                    ),
                ),
            ],
            options={
                "verbose_name": "cierre contable cuenta a cerrar",
                "verbose_name_plural": "cierres contables cuentas a cerrar",
                "db_table": "ctp_cierre_contable_cuenta_cerrar",
                "ordering": ["cierre_contable_id", "cuenta_contable_cerrar_id"],
            },
        ),
    ]
