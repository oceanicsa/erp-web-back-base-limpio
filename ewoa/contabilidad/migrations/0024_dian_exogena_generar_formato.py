# Generated manually for exógena generación

import uuid

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0023_dian_exogena_cuenta_export_print_permissions"),
    ]

    operations = [
        migrations.CreateModel(
            name="TmpDianExogenaNitsCuenta",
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
                    "ejecucion_uuid",
                    models.UUIDField(db_index=True, default=uuid.uuid4, verbose_name="ejecución"),
                ),
                (
                    "concepto_dian",
                    models.PositiveIntegerField(db_index=True, verbose_name="concepto DIAN"),
                ),
                ("nit", models.CharField(db_index=True, max_length=20, verbose_name="NIT")),
                (
                    "cuenta",
                    models.CharField(max_length=30, verbose_name="cuenta contable"),
                ),
                (
                    "identificador_columna_destino",
                    models.PositiveSmallIntegerField(
                        default=0,
                        verbose_name="identificador columna destino",
                    ),
                ),
                (
                    "valor",
                    models.DecimalField(
                        decimal_places=6,
                        default=0,
                        max_digits=20,
                        verbose_name="valor",
                    ),
                ),
                (
                    "valor_base",
                    models.DecimalField(
                        decimal_places=6,
                        default=0,
                        max_digits=20,
                        verbose_name="valor base",
                    ),
                ),
                (
                    "valor_devolucion",
                    models.DecimalField(
                        decimal_places=6,
                        default=0,
                        max_digits=20,
                        verbose_name="valor devolución",
                    ),
                ),
                (
                    "bandera",
                    models.PositiveSmallIntegerField(
                        default=0,
                        verbose_name="bandera cuantía",
                    ),
                ),
            ],
            options={
                "verbose_name": "temporal exógena NIT cuenta",
                "verbose_name_plural": "temporales exógena NIT cuenta",
                "db_table": "tmp_dian_exogena_nits_cuentas",
            },
        ),
        migrations.AddIndex(
            model_name="tmpdianexogenanitscuenta",
            index=models.Index(
                fields=["ejecucion_uuid", "concepto_dian"],
                name="idx_tmp_dex_nits_ej_con",
            ),
        ),
        migrations.AddConstraint(
            model_name="tmpdianexogenanitscuenta",
            constraint=models.UniqueConstraint(
                fields=("ejecucion_uuid", "concepto_dian", "nit", "cuenta"),
                name="uq_tmp_dex_nits_ej_cta",
            ),
        ),
        migrations.AlterModelOptions(
            name="dianexogenaformato",
            options={
                "ordering": ["formato"],
                "permissions": [
                    ("dianexogenaformato_export", "Exportar formatos exógena"),
                    ("dianexogenaformato_print", "Imprimir formatos exógena"),
                    (
                        "dianexogenaformato_generate",
                        "Generar formatos exógena",
                    ),
                ],
                "verbose_name": "formato exógena DIAN",
                "verbose_name_plural": "formatos exógena DIAN",
            },
        ),
    ]
