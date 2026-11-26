# Generated manually — singleton conceptos de venta.

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0062_contabilizacion_automatica"),
    ]

    operations = [
        migrations.CreateModel(
            name="ConfigConceptosVentaEmpresa",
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
                    "registro_unico",
                    models.BooleanField(
                        default=True,
                        editable=False,
                        verbose_name="registro único",
                    ),
                ),
                (
                    "cuenta_propina",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="config_conceptos_venta_propina",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta propina",
                    ),
                ),
                (
                    "cuenta_bolsa",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="config_conceptos_venta_bolsa",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta bolsa",
                    ),
                ),
                (
                    "cuenta_domicilio",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="config_conceptos_venta_domicilio",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta domicilio",
                    ),
                ),
                (
                    "cuenta_flete",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="config_conceptos_venta_flete",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta flete",
                    ),
                ),
            ],
            options={
                "verbose_name": "config conceptos venta empresa",
                "verbose_name_plural": "config conceptos venta empresa",
                "db_table": "ttp_config_conceptos_venta_empresa",
                "ordering": ["id"],
                "permissions": [
                    (
                        "configconceptosventaempresa_export",
                        "Exportar config conceptos venta",
                    ),
                    (
                        "configconceptosventaempresa_print",
                        "Imprimir config conceptos venta",
                    ),
                ],
            },
        ),
        migrations.AddConstraint(
            model_name="configconceptosventaempresa",
            constraint=models.UniqueConstraint(
                fields=("registro_unico",),
                name="uq_ttp_config_conceptos_venta_singleton",
            ),
        ),
    ]
