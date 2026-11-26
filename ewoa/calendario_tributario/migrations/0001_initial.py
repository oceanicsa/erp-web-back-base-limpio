# Generated manually for calendario tributario (ctu_*)

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="CtuCalendarioAnio",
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
                    "anio",
                    models.PositiveSmallIntegerField(unique=True, verbose_name="año"),
                ),
                (
                    "pais",
                    models.CharField(default="CO", max_length=2, verbose_name="país"),
                ),
                ("schema_version", models.PositiveSmallIntegerField(default=1)),
                ("fuente", models.TextField(blank=True, default="", verbose_name="fuente")),
                (
                    "publicado",
                    models.BooleanField(default=False, verbose_name="publicado"),
                ),
                ("actualizado_en", models.DateTimeField(auto_now=True)),
                ("creado_en", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "verbose_name": "calendario tributario (año)",
                "verbose_name_plural": "calendarios tributarios por año",
                "db_table": "ctu_calendario_anio",
                "ordering": ["-anio"],
            },
        ),
        migrations.CreateModel(
            name="CtuObligacionGrupo",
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
                    "tipo",
                    models.CharField(
                        choices=[
                            (
                                "renta_grandes_contribuyentes",
                                "Renta grandes contribuyentes",
                            ),
                            (
                                "renta_personas_juridicas",
                                "Renta personas jurídicas",
                            ),
                            (
                                "renta_personas_naturales",
                                "Renta personas naturales",
                            ),
                            ("iva_bimestral", "IVA bimestral"),
                            ("iva_cuatrimestral", "IVA cuatrimestral"),
                            ("retefuente_declaracion", "Retefuente declaración"),
                            (
                                "exogena_grandes_contribuyentes",
                                "Exógena grandes contribuyentes",
                            ),
                            (
                                "exogena_juridicas_naturales",
                                "Exógena jurídicas y naturales",
                            ),
                            ("nomina_electronica", "Nómina electrónica"),
                        ],
                        max_length=40,
                    ),
                ),
                (
                    "criterio_tipo",
                    models.CharField(
                        choices=[
                            ("ultimo_digito", "Último dígito"),
                            (
                                "rango_ultimos_dos_digitos",
                                "Rango últimos dos dígitos",
                            ),
                            ("ninguno", "Ninguno"),
                        ],
                        max_length=32,
                    ),
                ),
                (
                    "anio_gravable",
                    models.PositiveSmallIntegerField(blank=True, null=True),
                ),
                ("documento", models.CharField(blank=True, default="", max_length=20)),
                ("regla", models.TextField(blank=True, default="")),
                (
                    "periodicidad",
                    models.CharField(blank=True, default="", max_length=40),
                ),
                (
                    "calendario_anio",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="obligacion_grupos",
                        to="calendario_tributario.ctucalendarioanio",
                    ),
                ),
            ],
            options={
                "db_table": "ctu_obligacion_grupo",
            },
        ),
        migrations.CreateModel(
            name="CtuObligacionPeriodo",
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
                ("numero", models.PositiveSmallIntegerField(blank=True, null=True)),
                ("codigo", models.CharField(blank=True, default="", max_length=10)),
                ("etiqueta", models.CharField(max_length=100)),
                (
                    "mes_presentacion",
                    models.PositiveSmallIntegerField(blank=True, null=True),
                ),
                (
                    "anio_presentacion",
                    models.PositiveSmallIntegerField(blank=True, null=True),
                ),
                (
                    "mes_obligacion",
                    models.PositiveSmallIntegerField(blank=True, null=True),
                ),
                ("mes_nomina", models.PositiveSmallIntegerField(blank=True, null=True)),
                (
                    "anio_nomina",
                    models.PositiveSmallIntegerField(blank=True, null=True),
                ),
                ("periodo_desde", models.DateField(blank=True, null=True)),
                ("periodo_hasta", models.DateField(blank=True, null=True)),
                ("orden", models.PositiveSmallIntegerField(default=0)),
                (
                    "obligacion_grupo",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="periodos",
                        to="calendario_tributario.ctuobligaciongrupo",
                    ),
                ),
            ],
            options={
                "db_table": "ctu_obligacion_periodo",
                "ordering": ["orden", "id"],
            },
        ),
        migrations.CreateModel(
            name="CtuVencimiento",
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
                ("digito", models.PositiveSmallIntegerField(blank=True, null=True)),
                (
                    "digitos_desde",
                    models.CharField(blank=True, default="", max_length=2),
                ),
                (
                    "digitos_hasta",
                    models.CharField(blank=True, default="", max_length=2),
                ),
                ("fecha", models.DateField()),
                (
                    "obligacion_grupo",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="vencimientos_grupo",
                        to="calendario_tributario.ctuobligaciongrupo",
                    ),
                ),
                (
                    "obligacion_periodo",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="vencimientos",
                        to="calendario_tributario.ctuobligacionperiodo",
                    ),
                ),
            ],
            options={
                "db_table": "ctu_vencimiento",
            },
        ),
        migrations.CreateModel(
            name="CtuRetefuenteBaseTarifa",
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
                ("codigo", models.CharField(max_length=80)),
                ("concepto", models.TextField()),
                ("declarante", models.BooleanField(blank=True, null=True)),
                (
                    "base_minima_uvt",
                    models.DecimalField(decimal_places=2, default=0, max_digits=12),
                ),
                ("base_minima_pesos", models.BigIntegerField(default=0)),
                (
                    "porcentaje_retencion",
                    models.DecimalField(decimal_places=3, max_digits=6),
                ),
                ("orden", models.PositiveSmallIntegerField(default=0)),
                (
                    "calendario_anio",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="retefuente_bases",
                        to="calendario_tributario.ctucalendarioanio",
                    ),
                ),
            ],
            options={
                "db_table": "ctu_retefuente_base_tarifa",
                "ordering": ["orden", "id"],
            },
        ),
        migrations.CreateModel(
            name="CtuCifraRecargoLaboral",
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
                ("anio_cifras", models.PositiveSmallIntegerField()),
                ("codigo", models.CharField(max_length=80)),
                ("nombre", models.CharField(max_length=200)),
                (
                    "porcentaje_recargo",
                    models.DecimalField(decimal_places=2, max_digits=6),
                ),
                ("factor", models.DecimalField(decimal_places=4, max_digits=8)),
                ("horario_desde", models.TimeField(blank=True, null=True)),
                ("horario_hasta", models.TimeField(blank=True, null=True)),
                ("nota", models.TextField(blank=True, default="")),
                ("orden", models.PositiveSmallIntegerField(default=0)),
                (
                    "calendario_anio",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="cifra_recargos",
                        to="calendario_tributario.ctucalendarioanio",
                    ),
                ),
            ],
            options={
                "db_table": "ctu_cifra_recargo_laboral",
                "ordering": ["orden", "id"],
            },
        ),
        migrations.CreateModel(
            name="CtuCifraIndicador",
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
                ("anio_cifras", models.PositiveSmallIntegerField()),
                ("clave", models.CharField(max_length=40)),
                ("valor", models.DecimalField(decimal_places=4, max_digits=18)),
                (
                    "calendario_anio",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="cifra_indicadores",
                        to="calendario_tributario.ctucalendarioanio",
                    ),
                ),
            ],
            options={
                "db_table": "ctu_cifra_indicador",
            },
        ),
        migrations.AddConstraint(
            model_name="ctuobligaciongrupo",
            constraint=models.UniqueConstraint(
                fields=("calendario_anio", "tipo"),
                name="ctu_obligacion_grupo_anio_tipo_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="cturetefuentebasetarifa",
            constraint=models.UniqueConstraint(
                fields=("calendario_anio", "codigo"),
                name="ctu_retefuente_base_codigo_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="ctucifrarecargolaboral",
            constraint=models.UniqueConstraint(
                fields=("calendario_anio", "anio_cifras", "codigo"),
                name="ctu_cifra_recargo_codigo_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="ctucifraindicador",
            constraint=models.UniqueConstraint(
                fields=("calendario_anio", "anio_cifras", "clave"),
                name="ctu_cifra_indicador_uniq",
            ),
        ),
        migrations.AddIndex(
            model_name="ctuvencimiento",
            index=models.Index(fields=["fecha"], name="ctu_vencimiento_fecha_idx"),
        ),
        migrations.AddIndex(
            model_name="ctuvencimiento",
            index=models.Index(
                fields=["obligacion_grupo"], name="ctu_vencimiento_grupo_idx"
            ),
        ),
    ]
