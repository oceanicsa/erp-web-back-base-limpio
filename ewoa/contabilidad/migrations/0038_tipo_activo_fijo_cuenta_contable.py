# Parametrización contable por tipo de activo fijo (HU-AF-05).

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0037_activo_fijo_depreciacion_related_name_y_fk"),
    ]

    operations = [
        migrations.CreateModel(
            name="TipoActivoFijoCuentaContable",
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
                    "activo",
                    models.BooleanField(default=True, verbose_name="activo"),
                ),
                (
                    "cuenta_contable_activo",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="tipos_activo_fijo_cuenta_activo",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta contable activo",
                    ),
                ),
                (
                    "cuenta_contable_iva",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="tipos_activo_fijo_cuenta_iva",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta contable IVA",
                    ),
                ),
                (
                    "tipo_activo_fijo",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="parametrizacion_contable",
                        to="contabilidad.regladepreciacionactivofijo",
                        verbose_name="tipo de activo fijo",
                    ),
                ),
            ],
            options={
                "verbose_name": "parametrización contable tipo activo fijo",
                "verbose_name_plural": "parametrizaciones contables tipo activo fijo",
                "db_table": "ctp_tipo_activo_fijo_cuenta_contable",
                "ordering": ["tipo_activo_fijo__orden", "tipo_activo_fijo__codigo"],
                "permissions": [
                    (
                        "tipoactivofijocuentacontable_export",
                        "Exportar parametrización contable tipo activo fijo",
                    ),
                    (
                        "tipoactivofijocuentacontable_print",
                        "Imprimir parametrización contable tipo activo fijo",
                    ),
                ],
            },
        ),
    ]
