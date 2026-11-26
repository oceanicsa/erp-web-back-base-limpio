# Generated manually — conceptos CxP (ajuste al peso, anticipo proveedor).

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0078_config_conceptos_venta_cartera"),
    ]

    operations = [
        migrations.CreateModel(
            name="ConfigConceptosCxpEmpresa",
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
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "registro_unico",
                    models.BooleanField(
                        default=True, editable=False, verbose_name="registro único"
                    ),
                ),
                (
                    "cuenta_ajuste_al_peso",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="config_conceptos_cxp_ajuste_peso",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta ajuste al peso (CxP)",
                    ),
                ),
                (
                    "cuenta_anticipo_proveedor",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="config_conceptos_cxp_anticipo_proveedor",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta anticipo proveedor (CxP)",
                    ),
                ),
            ],
            options={
                "verbose_name": "config conceptos CxP empresa",
                "verbose_name_plural": "config conceptos CxP empresa",
                "db_table": "ttp_config_conceptos_cxp_empresa",
                "ordering": ["id"],
                "permissions": [
                    (
                        "configconceptoscxpempresa_export",
                        "Exportar config conceptos CxP",
                    ),
                    (
                        "configconceptoscxpempresa_print",
                        "Imprimir config conceptos CxP",
                    ),
                ],
            },
        ),
        migrations.AddConstraint(
            model_name="configconceptoscxpempresa",
            constraint=models.UniqueConstraint(
                fields=("registro_unico",),
                name="uq_ttp_config_conceptos_cxp_singleton",
            ),
        ),
    ]
