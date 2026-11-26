import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("nomina", "0003_d2_catalogos"),
    ]

    operations = [
        migrations.CreateModel(
            name="NominaEncabezado",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("fecha_inicio", models.DateField(verbose_name="fecha inicio")),
                ("fecha_fin", models.DateField(verbose_name="fecha fin")),
                (
                    "estado",
                    models.CharField(
                        choices=[
                            ("borrador", "Borrador"),
                            ("liquidada", "Liquidada"),
                            ("enviada_dian", "Enviada DIAN"),
                        ],
                        db_index=True,
                        default="borrador",
                        max_length=20,
                        verbose_name="estado",
                    ),
                ),
                ("liquidado_en", models.DateTimeField(blank=True, null=True, verbose_name="liquidado en")),
                ("version_motor", models.CharField(default="v1", max_length=20, verbose_name="versión motor")),
                (
                    "liquidado_por",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="nominas_liquidadas",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="liquidado por",
                    ),
                ),
                (
                    "tipo_nomina",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="nominas",
                        to="nomina.tiponomina",
                        verbose_name="tipo de nómina",
                    ),
                ),
            ],
            options={
                "verbose_name": "nómina encabezado",
                "verbose_name_plural": "nóminas encabezado",
                "db_table": "nomina_encabezado",
                "ordering": ["-fecha_fin", "-id"],
                "permissions": [("liquidar", "Puede liquidar nómina")],
            },
        ),
        migrations.AddConstraint(
            model_name="nominaencabezado",
            constraint=models.UniqueConstraint(
                fields=("tipo_nomina", "fecha_inicio", "fecha_fin"),
                name="nomina_encabezado_periodo_uniq",
            ),
        ),
        migrations.CreateModel(
            name="NominaDetalle",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "estado",
                    models.CharField(
                        choices=[
                            ("borrador", "Borrador"),
                            ("liquidada", "Liquidada"),
                            ("enviada_dian", "Enviada DIAN"),
                        ],
                        db_index=True,
                        default="borrador",
                        max_length=20,
                        verbose_name="estado",
                    ),
                ),
                (
                    "dias_netos",
                    models.DecimalField(blank=True, decimal_places=4, max_digits=10, null=True, verbose_name="días netos"),
                ),
                (
                    "salario_base_periodo",
                    models.DecimalField(
                        blank=True,
                        decimal_places=6,
                        max_digits=20,
                        null=True,
                        verbose_name="salario base período",
                    ),
                ),
                (
                    "devengado_salarial",
                    models.DecimalField(
                        blank=True,
                        decimal_places=6,
                        max_digits=20,
                        null=True,
                        verbose_name="devengado salarial",
                    ),
                ),
                (
                    "ibc_empleado",
                    models.DecimalField(
                        blank=True, decimal_places=6, max_digits=20, null=True, verbose_name="IBC empleado"
                    ),
                ),
                (
                    "ibc_empleador",
                    models.DecimalField(
                        blank=True, decimal_places=6, max_digits=20, null=True, verbose_name="IBC empleador"
                    ),
                ),
                (
                    "neto",
                    models.DecimalField(blank=True, decimal_places=6, max_digits=20, null=True, verbose_name="neto"),
                ),
                ("bases_liquidacion", models.JSONField(blank=True, default=dict, verbose_name="bases liquidación")),
                (
                    "empleado",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="nominas_detalle",
                        to="nomina.empleado",
                        verbose_name="empleado",
                    ),
                ),
                (
                    "encabezado",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="detalles",
                        to="nomina.nominaencabezado",
                        verbose_name="encabezado",
                    ),
                ),
            ],
            options={
                "verbose_name": "nómina detalle",
                "verbose_name_plural": "nóminas detalle",
                "db_table": "nomina_detalle",
                "ordering": ["id"],
            },
        ),
        migrations.AddConstraint(
            model_name="nominadetalle",
            constraint=models.UniqueConstraint(
                fields=("encabezado", "empleado"),
                name="nomina_detalle_encabezado_empleado_uniq",
            ),
        ),
        migrations.CreateModel(
            name="NominaConceptoCalculado",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("codigo", models.CharField(db_index=True, max_length=40, verbose_name="código")),
                ("nombre", models.CharField(max_length=120, verbose_name="nombre")),
                ("tipo", models.CharField(max_length=20, verbose_name="tipo")),
                ("clase", models.CharField(max_length=20, verbose_name="clase")),
                ("valor", models.DecimalField(decimal_places=6, max_digits=20, verbose_name="valor")),
                ("salarial", models.BooleanField(default=False)),
                ("afecta_ibc", models.BooleanField(default=False)),
                ("afecta_cesantias", models.BooleanField(default=False)),
                ("afecta_prima", models.BooleanField(default=False)),
                ("afecta_vacaciones", models.BooleanField(default=False)),
                (
                    "concepto",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="calculados",
                        to="nomina.nominaconcepto",
                        verbose_name="concepto",
                    ),
                ),
                (
                    "detalle",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="conceptos_calculados",
                        to="nomina.nominadetalle",
                        verbose_name="detalle",
                    ),
                ),
            ],
            options={
                "verbose_name": "concepto calculado",
                "verbose_name_plural": "conceptos calculados",
                "db_table": "nomina_concepto_calculado",
                "ordering": ["id"],
            },
        ),
    ]
