# Generated manually for servicio al cliente refactor

import django.core.validators
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("marketing", "0006_envio_unico_solo_exito"),
        ("common", "0019_tercero_fechas_especiales_marketing"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[],
            state_operations=[
                migrations.AlterField(
                    model_name="reglacampania",
                    name="tipo",
                    field=models.CharField(
                        choices=[
                            ("CUMPLEANOS", "Cumpleaños"),
                            ("INACTIVIDAD", "Te extrañamos"),
                            ("FECHA_ESPECIAL", "Fecha especial"),
                            ("VISITAS", "Cupones por visitas"),
                        ],
                        db_index=True,
                        max_length=20,
                        verbose_name="tipo",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="ProgramaCuponVisita",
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
                    "created_at",
                    models.DateTimeField(auto_now_add=True, verbose_name="fecha de creación"),
                ),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True, verbose_name="fecha de actualización"),
                ),
                (
                    "nombre",
                    models.CharField(max_length=150, unique=True, verbose_name="nombre"),
                ),
                (
                    "visitas_requeridas",
                    models.PositiveSmallIntegerField(
                        validators=[django.core.validators.MinValueValidator(1)],
                        verbose_name="visitas requeridas",
                    ),
                ),
                (
                    "beneficio",
                    models.CharField(
                        help_text="Descripción legible del beneficio, ej.: 15% de descuento.",
                        max_length=255,
                        verbose_name="beneficio",
                    ),
                ),
                (
                    "tipo_descuento",
                    models.CharField(
                        choices=[("PORCENTAJE", "Porcentaje"), ("VALOR", "Valor fijo")],
                        default="PORCENTAJE",
                        max_length=20,
                        verbose_name="tipo de descuento",
                    ),
                ),
                (
                    "valor_descuento",
                    models.DecimalField(
                        decimal_places=2,
                        max_digits=12,
                        validators=[django.core.validators.MinValueValidator(0)],
                        verbose_name="valor del descuento",
                    ),
                ),
                (
                    "registro_automatico",
                    models.BooleanField(
                        default=True,
                        help_text="Automático: cada venta registra visita. Manual: el equipo la registra.",
                        verbose_name="registro automático",
                    ),
                ),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                (
                    "vigencia_cupon_dias",
                    models.PositiveSmallIntegerField(
                        default=7,
                        validators=[django.core.validators.MinValueValidator(1)],
                        verbose_name="vigencia del cupón en días",
                    ),
                ),
                (
                    "plantilla",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="programas_cupon_visita",
                        to="marketing.plantillamensajemarketing",
                        verbose_name="plantilla de correo",
                    ),
                ),
            ],
            options={
                "verbose_name": "programa de cupón por visitas",
                "verbose_name_plural": "programas de cupones por visitas",
                "db_table": "mkt_programa_cupon_visita",
                "ordering": ["nombre"],
            },
        ),
        migrations.CreateModel(
            name="ProgresoCuponVisita",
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
                    "created_at",
                    models.DateTimeField(auto_now_add=True, verbose_name="fecha de creación"),
                ),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True, verbose_name="fecha de actualización"),
                ),
                (
                    "visitas_acumuladas",
                    models.PositiveSmallIntegerField(
                        default=0, verbose_name="visitas acumuladas"
                    ),
                ),
                (
                    "estado",
                    models.CharField(
                        choices=[
                            ("EN_PROGRESO", "En progreso"),
                            ("COMPLETADO", "Completado"),
                        ],
                        db_index=True,
                        default="EN_PROGRESO",
                        max_length=20,
                        verbose_name="estado",
                    ),
                ),
                (
                    "programa",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="progresos",
                        to="marketing.programacuponvisita",
                        verbose_name="programa",
                    ),
                ),
                (
                    "tercero",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="progresos_cupon_visita",
                        to="common.tercero",
                        verbose_name="cliente",
                    ),
                ),
                (
                    "ultimo_cupon",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="progresos_programa",
                        to="marketing.cupon",
                        verbose_name="último cupón emitido",
                    ),
                ),
            ],
            options={
                "verbose_name": "progreso de cupón por visitas",
                "verbose_name_plural": "progresos de cupones por visitas",
                "db_table": "mkt_progreso_cupon_visita",
            },
        ),
        migrations.AddIndex(
            model_name="progresocuponvisita",
            index=models.Index(
                fields=["programa", "estado"], name="mkt_prog_prog_est_idx"
            ),
        ),
        migrations.AddConstraint(
            model_name="progresocuponvisita",
            constraint=models.UniqueConstraint(
                fields=("programa", "tercero"), name="mkt_prog_prog_ter_uq"
            ),
        ),
    ]
