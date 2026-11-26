# Generated manually — cuentas configurables proyección impuestos (tablero indicadores).

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0061_limpiar_retencion_grupos_y_reteica_default"),
    ]

    operations = [
        migrations.CreateModel(
            name="IndicadoresProyeccionImpuestoCuenta",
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
                    "clave",
                    models.CharField(
                        choices=[
                            ("iva", "IVA proyectado a pagar"),
                            ("retefuente", "Retención fuente por pagar"),
                            ("renta", "Impuesto de renta proyectado"),
                        ],
                        max_length=20,
                        verbose_name="impuesto",
                    ),
                ),
                (
                    "cuenta_contable",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="indicadores_proyeccion_impuesto_cuentas",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta contable",
                    ),
                ),
            ],
            options={
                "verbose_name": "cuenta proyección impuesto indicadores",
                "verbose_name_plural": "cuentas proyección impuesto indicadores",
                "db_table": "ct_indicadores_proyeccion_impuesto_cuenta",
            },
        ),
        migrations.AddConstraint(
            model_name="indicadoresproyeccionimpuestocuenta",
            constraint=models.UniqueConstraint(
                fields=("clave", "cuenta_contable"),
                name="uq_ind_proy_imp_clave_cuenta",
            ),
        ),
    ]
