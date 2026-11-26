import uuid

import django.db.models.deletion
from django.db import migrations, models


VALOR_LEY_CHOICES = [
    ("SMLV", "Salario mínimo legal vigente"),
    ("PCT_SALUD_EMPLEADO", "% Salud empleado"),
    ("PCT_SALUD_EMPLEADOR", "% Salud empleador"),
    ("PCT_PENSION_EMPLEADO", "% Pensión empleado"),
    ("PCT_PENSION_EMPLEADOR", "% Pensión empleador"),
    ("AUXILIO_TRANSPORTE", "Auxilio de transporte"),
    ("RECARGO_HE_DIURNA", "Recargo HE diurna"),
    ("RECARGO_HE_NOCTURNA", "Recargo HE nocturna"),
    ("RECARGO_DOMINICAL", "Recargo dominical / festivo"),
    ("TOPE_IBC_MIN_SMMLV", "Tope IBC mínimo (SMMLV)"),
    ("TOPE_IBC_MAX_SMMLV", "Tope IBC máximo (SMMLV)"),
    ("TOPE_AUXILIO_SMMLV", "Tope auxilio transporte (SMMLV)"),
    ("PCT_INTEGRAL_IBC", "% IBC salario integral"),
    ("JORNADA_SEMANAL_HORAS", "Jornada semanal (horas)"),
    ("PCT_SENA", "% SENA"),
    ("PCT_ICBF", "% ICBF"),
    ("PCT_CCF", "% Caja de compensación"),
]


class Migration(migrations.Migration):

    dependencies = [
        ("nomina", "0009_alter_entidadnomina_nit_alter_valorley_valor"),
    ]

    operations = [
        migrations.CreateModel(
            name="TipoNovedadPila",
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
                    "uuid",
                    models.UUIDField(
                        db_index=True,
                        default=uuid.uuid4,
                        editable=False,
                        unique=True,
                    ),
                ),
                (
                    "codigo",
                    models.CharField(
                        max_length=8, unique=True, verbose_name="código"
                    ),
                ),
                (
                    "descripcion",
                    models.CharField(
                        max_length=250, unique=True, verbose_name="descripción"
                    ),
                ),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
            ],
            options={
                "verbose_name": "tipo de novedad PILA",
                "verbose_name_plural": "tipos de novedad PILA",
                "db_table": "nop_tipo_novedad_pila",
                "ordering": ["codigo"],
            },
        ),
        migrations.AlterField(
            model_name="valorley",
            name="codigo",
            field=models.CharField(
                choices=VALOR_LEY_CHOICES,
                db_index=True,
                max_length=40,
                verbose_name="código",
            ),
        ),
        migrations.CreateModel(
            name="PilaPlanilla",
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
                    "uuid",
                    models.UUIDField(
                        db_index=True,
                        default=uuid.uuid4,
                        editable=False,
                        unique=True,
                    ),
                ),
                ("anio", models.PositiveSmallIntegerField(verbose_name="año")),
                ("mes", models.PositiveSmallIntegerField(verbose_name="mes")),
                (
                    "estado",
                    models.CharField(
                        choices=[
                            ("borrador", "Borrador"),
                            ("liquidada", "Liquidada"),
                            ("obsoleta", "Obsoleta"),
                        ],
                        db_index=True,
                        default="borrador",
                        max_length=20,
                        verbose_name="estado",
                    ),
                ),
                (
                    "operador",
                    models.CharField(
                        blank=True, default="", max_length=80, verbose_name="operador"
                    ),
                ),
                (
                    "version_pila",
                    models.PositiveIntegerField(default=1, verbose_name="versión"),
                ),
                (
                    "advertencia",
                    models.TextField(
                        blank=True, default="", verbose_name="advertencia"
                    ),
                ),
                (
                    "nominas",
                    models.ManyToManyField(
                        blank=True,
                        related_name="pilas",
                        to="nomina.nominaencabezado",
                        verbose_name="nóminas incluidas",
                    ),
                ),
            ],
            options={
                "verbose_name": "planilla PILA",
                "verbose_name_plural": "planillas PILA",
                "db_table": "pila_planilla",
                "ordering": ["-anio", "-mes", "-version_pila"],
            },
        ),
        migrations.AddConstraint(
            model_name="pilaplanilla",
            constraint=models.UniqueConstraint(
                fields=("anio", "mes", "version_pila"),
                name="pila_planilla_periodo_version_uniq",
            ),
        ),
        migrations.CreateModel(
            name="PilaDetalle",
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
                ("secuencia", models.PositiveIntegerField(default=1, verbose_name="secuencia")),
                (
                    "es_linea_base",
                    models.BooleanField(default=True, verbose_name="línea base"),
                ),
                (
                    "devengado_salarial",
                    models.DecimalField(
                        decimal_places=6,
                        default=0,
                        max_digits=20,
                        verbose_name="devengado salarial",
                    ),
                ),
                (
                    "ibc_calculado",
                    models.DecimalField(
                        decimal_places=6,
                        default=0,
                        max_digits=20,
                        verbose_name="IBC calculado",
                    ),
                ),
                (
                    "dias_netos",
                    models.DecimalField(
                        decimal_places=4,
                        default=0,
                        max_digits=10,
                        verbose_name="días netos",
                    ),
                ),
                (
                    "dias_pension",
                    models.PositiveSmallIntegerField(default=0, verbose_name="días pensión"),
                ),
                (
                    "dias_salud",
                    models.PositiveSmallIntegerField(default=0, verbose_name="días salud"),
                ),
                (
                    "dias_riesgos",
                    models.PositiveSmallIntegerField(default=0, verbose_name="días riesgos"),
                ),
                (
                    "dias_ccf",
                    models.PositiveSmallIntegerField(default=0, verbose_name="días CCF"),
                ),
                (
                    "fsp",
                    models.DecimalField(
                        decimal_places=6,
                        default=0,
                        max_digits=20,
                        verbose_name="fondo de solidaridad",
                    ),
                ),
                ("novedad_ing", models.BooleanField(default=False, verbose_name="ingreso")),
                ("novedad_ret", models.BooleanField(default=False, verbose_name="retiro")),
                (
                    "novedad_ige",
                    models.BooleanField(default=False, verbose_name="incapacidad"),
                ),
                ("novedad_sln", models.BooleanField(default=False, verbose_name="SLN")),
                (
                    "novedad_vst",
                    models.BooleanField(
                        default=False, verbose_name="variación de salario"
                    ),
                ),
                (
                    "novedad_vac",
                    models.BooleanField(default=False, verbose_name="vacaciones"),
                ),
                (
                    "contrato",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="pilas_detalle",
                        to="nomina.contratoempleado",
                        verbose_name="contrato",
                    ),
                ),
                (
                    "empleado",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="pilas_detalle",
                        to="nomina.empleado",
                        verbose_name="empleado",
                    ),
                ),
                (
                    "planilla",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="detalles",
                        to="nomina.pilaplanilla",
                        verbose_name="planilla",
                    ),
                ),
            ],
            options={
                "verbose_name": "detalle PILA",
                "verbose_name_plural": "detalles PILA",
                "db_table": "pila_detalle",
                "ordering": ["secuencia", "id"],
            },
        ),
        migrations.CreateModel(
            name="NominaNovedadPila",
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
                ("anio", models.PositiveSmallIntegerField(verbose_name="año")),
                ("mes", models.PositiveSmallIntegerField(verbose_name="mes")),
                ("fecha_inicio", models.DateField(verbose_name="fecha inicio")),
                ("fecha_fin", models.DateField(verbose_name="fecha fin")),
                ("dias", models.PositiveSmallIntegerField(verbose_name="días")),
                (
                    "empleado",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="novedades_pila",
                        to="nomina.empleado",
                        verbose_name="empleado",
                    ),
                ),
                (
                    "tipo",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="novedades",
                        to="nomina.tiponovedadpila",
                        verbose_name="tipo",
                    ),
                ),
            ],
            options={
                "verbose_name": "novedad PILA",
                "verbose_name_plural": "novedades PILA",
                "db_table": "nomina_novedad_pila",
                "ordering": ["-anio", "-mes", "empleado_id", "id"],
            },
        ),
    ]
