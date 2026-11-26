# Generated manually — tmp_dian_exogena_formato_1647

import uuid

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0025_tmp_dian_exogena_nits"),
    ]

    operations = [
        migrations.CreateModel(
            name="TmpDianExogenaFormato1647",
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
                (
                    "tercero_origen_nit",
                    models.CharField(max_length=20, verbose_name="NIT origen"),
                ),
                (
                    "tercero_origen_dv",
                    models.CharField(blank=True, default="", max_length=1, verbose_name="DV origen"),
                ),
                (
                    "tercero_origen_tipo_ident",
                    models.CharField(blank=True, default="", max_length=5),
                ),
                ("tercero_origen_apellido1", models.CharField(blank=True, default="", max_length=30)),
                ("tercero_origen_apellido2", models.CharField(blank=True, default="", max_length=30)),
                ("tercero_origen_nombre1", models.CharField(blank=True, default="", max_length=30)),
                ("tercero_origen_nombre2", models.CharField(blank=True, default="", max_length=30)),
                ("tercero_origen_razon_social", models.CharField(blank=True, default="", max_length=250)),
                ("tercero_origen_pais", models.CharField(blank=True, default="", max_length=3)),
                (
                    "valor_operacion",
                    models.DecimalField(decimal_places=6, default=0, max_digits=20),
                ),
                (
                    "valor_reintegro",
                    models.DecimalField(decimal_places=6, default=0, max_digits=20),
                ),
                (
                    "valor_retencion",
                    models.DecimalField(decimal_places=6, default=0, max_digits=20),
                ),
                (
                    "tercero_destino_nit",
                    models.CharField(max_length=20, verbose_name="NIT destino"),
                ),
                ("tercero_destino_tipo_ident", models.CharField(blank=True, default="", max_length=5)),
                ("tercero_destino_apellido1", models.CharField(blank=True, default="", max_length=30)),
                ("tercero_destino_apellido2", models.CharField(blank=True, default="", max_length=30)),
                ("tercero_destino_nombre1", models.CharField(blank=True, default="", max_length=30)),
                ("tercero_destino_nombre2", models.CharField(blank=True, default="", max_length=30)),
                ("tercero_destino_razon_social", models.CharField(blank=True, default="", max_length=250)),
                ("tercero_destino_direccion", models.CharField(blank=True, default="", max_length=200)),
                ("tercero_destino_departamento", models.CharField(blank=True, default="", max_length=2)),
                ("tercero_destino_municipio", models.CharField(blank=True, default="", max_length=3)),
                ("tercero_destino_pais", models.CharField(blank=True, default="", max_length=3)),
            ],
            options={
                "verbose_name": "temporal exógena formato 1647",
                "verbose_name_plural": "temporales exógena formato 1647",
                "db_table": "tmp_dian_exogena_formato_1647",
            },
        ),
        migrations.AddIndex(
            model_name="tmpdianexogenaformato1647",
            index=models.Index(
                fields=["ejecucion_uuid", "concepto_dian"],
                name="idx_tmp_dex_fmt1647_ej",
            ),
        ),
        migrations.AddConstraint(
            model_name="tmpdianexogenaformato1647",
            constraint=models.UniqueConstraint(
                fields=(
                    "ejecucion_uuid",
                    "concepto_dian",
                    "tercero_origen_nit",
                    "tercero_destino_nit",
                ),
                name="uq_tmp_dex_fmt1647_ej",
            ),
        ),
    ]
