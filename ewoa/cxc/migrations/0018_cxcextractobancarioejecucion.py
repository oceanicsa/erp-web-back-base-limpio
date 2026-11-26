# Generated manually for extracto bancario CxC

from decimal import Decimal

import django.core.validators
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("cxc", "0017_alter_recibocaja_estado_interfaz_contabilidad"),
    ]

    operations = [
        migrations.CreateModel(
            name="CxcExtractoBancarioEjecucion",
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
                    models.DateTimeField(auto_now_add=True, verbose_name="fecha registro"),
                ),
                (
                    "nombre_archivo",
                    models.CharField(max_length=255, verbose_name="nombre archivo"),
                ),
                ("tipo_archivo", models.CharField(max_length=10, verbose_name="tipo archivo")),
                (
                    "estado",
                    models.CharField(
                        choices=[
                            ("procesando", "Procesando"),
                            ("listo", "Listo"),
                            ("error", "Error"),
                        ],
                        default="procesando",
                        max_length=20,
                        verbose_name="estado",
                    ),
                ),
                (
                    "error_mensaje",
                    models.TextField(blank=True, null=True, verbose_name="mensaje error"),
                ),
                ("bodega_id", models.PositiveIntegerField(verbose_name="bodega")),
                (
                    "total_movimientos",
                    models.PositiveIntegerField(default=0, verbose_name="total movimientos"),
                ),
                (
                    "total_creditos",
                    models.PositiveIntegerField(default=0, verbose_name="total créditos"),
                ),
                (
                    "total_propuestas",
                    models.PositiveIntegerField(default=0, verbose_name="total propuestas"),
                ),
                (
                    "total_sin_coincidencia",
                    models.PositiveIntegerField(
                        default=0,
                        verbose_name="total sin coincidencia",
                    ),
                ),
                (
                    "total_ambiguas",
                    models.PositiveIntegerField(default=0, verbose_name="total ambiguas"),
                ),
                (
                    "total_aprobadas",
                    models.PositiveIntegerField(default=0, verbose_name="total aprobadas"),
                ),
                (
                    "total_rechazadas",
                    models.PositiveIntegerField(default=0, verbose_name="total rechazadas"),
                ),
                (
                    "cuenta_bancaria_caja",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="extractos_bancarios",
                        to="cxc.cuentabancariacaja",
                        verbose_name="cuenta bancaria",
                    ),
                ),
                (
                    "usuario",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="cxc_extractos_bancarios",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="usuario",
                    ),
                ),
            ],
            options={
                "verbose_name": "extracto bancario CxC",
                "verbose_name_plural": "extractos bancarios CxC",
                "db_table": "cce_extracto_bancario_ejecucion",
                "ordering": ("-id",),
            },
        ),
        migrations.CreateModel(
            name="CxcExtractoBancarioMovimiento",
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
                ("linea_numero", models.PositiveIntegerField(verbose_name="línea")),
                ("fecha", models.DateField(verbose_name="fecha movimiento")),
                (
                    "valor",
                    models.DecimalField(
                        decimal_places=6,
                        max_digits=20,
                        validators=[
                            django.core.validators.MinValueValidator(Decimal("0.01"))
                        ],
                        verbose_name="valor crédito",
                    ),
                ),
                (
                    "descripcion",
                    models.TextField(blank=True, default="", verbose_name="descripción"),
                ),
                (
                    "estado",
                    models.CharField(
                        choices=[
                            ("sin_coincidencia", "Sin coincidencia"),
                            ("propuesta", "Propuesta"),
                            ("ambigua", "Ambigua"),
                            ("aprobada", "Aprobada"),
                            ("rechazada", "Rechazada"),
                            ("asignada_manual", "Asignada manual"),
                        ],
                        default="sin_coincidencia",
                        max_length=30,
                        verbose_name="estado",
                    ),
                ),
                (
                    "candidatos",
                    models.JSONField(blank=True, default=list, verbose_name="candidatos"),
                ),
                (
                    "documento_cxc",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="extracto_movimientos",
                        to="cxc.documentocxc",
                        verbose_name="factura CxC",
                    ),
                ),
                (
                    "ejecucion",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="movimientos",
                        to="cxc.cxcextractobancarioejecucion",
                        verbose_name="ejecución",
                    ),
                ),
                (
                    "recibo_caja",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="extracto_movimientos",
                        to="cxc.recibocaja",
                        verbose_name="recibo de caja",
                    ),
                ),
            ],
            options={
                "verbose_name": "movimiento extracto bancario CxC",
                "verbose_name_plural": "movimientos extracto bancario CxC",
                "db_table": "cce_extracto_bancario_movimiento",
                "ordering": ("linea_numero",),
            },
        ),
    ]
