# Generated manually — tmp_dian_exogena_nits

import uuid

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0024_dian_exogena_generar_formato"),
    ]

    operations = [
        migrations.CreateModel(
            name="TmpDianExogenaNits",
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
                "verbose_name": "temporal exógena NIT",
                "verbose_name_plural": "temporales exógena NIT",
                "db_table": "tmp_dian_exogena_nits",
            },
        ),
        migrations.AddIndex(
            model_name="tmpdianexogenanits",
            index=models.Index(
                fields=["ejecucion_uuid", "concepto_dian"],
                name="idx_tmp_dex_nits_only_ej",
            ),
        ),
        migrations.AddConstraint(
            model_name="tmpdianexogenanits",
            constraint=models.UniqueConstraint(
                fields=(
                    "ejecucion_uuid",
                    "concepto_dian",
                    "nit",
                    "identificador_columna_destino",
                ),
                name="uq_tmp_dex_nits_only_ej",
            ),
        ),
    ]
