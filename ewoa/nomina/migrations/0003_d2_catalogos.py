import uuid
from decimal import Decimal

import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("nomina", "0002_valor_ley_fecha"),
    ]

    operations = [
        migrations.CreateModel(
            name="DiaFestivo",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("uuid", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True)),
                ("fecha", models.DateField(db_index=True, unique=True, verbose_name="fecha")),
                ("descripcion", models.CharField(max_length=300, verbose_name="descripción")),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
            ],
            options={
                "verbose_name": "día festivo",
                "verbose_name_plural": "días festivos",
                "db_table": "nop_dia_festivo",
                "ordering": ["fecha"],
            },
        ),
        migrations.CreateModel(
            name="TablaRangoLey",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("uuid", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True)),
                (
                    "codigo",
                    models.CharField(
                        choices=[("FSP", "Fondo de solidaridad pensional")],
                        db_index=True,
                        max_length=40,
                        verbose_name="código",
                    ),
                ),
                ("fecha", models.DateField(db_index=True, verbose_name="fecha de vigencia")),
                (
                    "cant_smmlv",
                    models.DecimalField(
                        decimal_places=2,
                        max_digits=10,
                        validators=[django.core.validators.MinValueValidator(Decimal("0"))],
                        verbose_name="desde (SMMLV)",
                    ),
                ),
                (
                    "porcentaje",
                    models.DecimalField(
                        decimal_places=4,
                        max_digits=8,
                        validators=[django.core.validators.MinValueValidator(Decimal("0"))],
                        verbose_name="porcentaje",
                    ),
                ),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
            ],
            options={
                "verbose_name": "rango de ley",
                "verbose_name_plural": "rangos de ley",
                "db_table": "nop_tabla_rango",
                "ordering": ["codigo", "-fecha", "cant_smmlv"],
            },
        ),
        migrations.AddConstraint(
            model_name="tablarangoley",
            constraint=models.UniqueConstraint(
                fields=("codigo", "fecha", "cant_smmlv"),
                name="nop_tabla_rango_codigo_fecha_umbral_uniq",
            ),
        ),
        migrations.CreateModel(
            name="NominaConcepto",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("uuid", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True)),
                ("codigo", models.CharField(db_index=True, max_length=40, unique=True, verbose_name="código")),
                ("nombre", models.CharField(max_length=120, verbose_name="nombre")),
                (
                    "tipo",
                    models.CharField(
                        choices=[
                            ("devengo", "Devengo"),
                            ("deduccion", "Deducción"),
                            ("aporte", "Aporte"),
                            ("provision", "Provisión"),
                        ],
                        max_length=20,
                        verbose_name="tipo",
                    ),
                ),
                (
                    "clase",
                    models.CharField(
                        choices=[
                            ("empleado", "Empleado"),
                            ("empleador", "Empleador"),
                            ("provision", "Provisión"),
                        ],
                        max_length=20,
                        verbose_name="clase",
                    ),
                ),
                ("salarial", models.BooleanField(default=False, verbose_name="salarial")),
                ("afecta_ibc", models.BooleanField(default=False, verbose_name="afecta IBC")),
                ("afecta_cesantias", models.BooleanField(default=False, verbose_name="afecta cesantías")),
                ("afecta_prima", models.BooleanField(default=False, verbose_name="afecta prima")),
                ("afecta_vacaciones", models.BooleanField(default=False, verbose_name="afecta vacaciones")),
                (
                    "tipo_valor",
                    models.CharField(
                        choices=[
                            ("automatico", "Automático"),
                            ("manual", "Manual"),
                            ("fijo", "Fijo"),
                            ("cantidad", "Cantidad"),
                        ],
                        default="automatico",
                        max_length=20,
                        verbose_name="tipo de valor",
                    ),
                ),
                (
                    "recargo_pct",
                    models.DecimalField(
                        blank=True,
                        decimal_places=4,
                        max_digits=8,
                        null=True,
                        validators=[django.core.validators.MinValueValidator(Decimal("0"))],
                        verbose_name="recargo %",
                    ),
                ),
                (
                    "valor_fijo",
                    models.DecimalField(
                        blank=True,
                        decimal_places=6,
                        max_digits=20,
                        null=True,
                        validators=[django.core.validators.MinValueValidator(Decimal("0"))],
                        verbose_name="valor fijo",
                    ),
                ),
                ("formula", models.TextField(blank=True, default="", verbose_name="fórmula")),
                ("es_sistema", models.BooleanField(default=True, verbose_name="concepto de sistema")),
                ("emite_d2", models.BooleanField(default=False, verbose_name="emite en D2")),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
            ],
            options={
                "verbose_name": "concepto de nómina",
                "verbose_name_plural": "conceptos de nómina",
                "db_table": "nomina_concepto",
                "ordering": ["codigo"],
            },
        ),
        migrations.CreateModel(
            name="NominaEmpresaConfig",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "exoneracion_114_1",
                    models.BooleanField(default=False, verbose_name="exoneración art. 114-1"),
                ),
            ],
            options={
                "verbose_name": "configuración de nómina",
                "verbose_name_plural": "configuración de nómina",
                "db_table": "nop_config_empresa",
            },
        ),
    ]
