# Generated manually for tabla de auditoría verificación saldos CxC

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("cxc", "0010_alter_recibocaja_options_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="CxcVerificacionSaldoEjecucion",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="fecha registro")),
                ("anio", models.PositiveSmallIntegerField(verbose_name="año período")),
                ("mes", models.PositiveSmallIntegerField(verbose_name="mes período")),
                ("modo_corregir", models.BooleanField(default=False, verbose_name="modo corregir")),
                ("documentos_revisados", models.PositiveIntegerField(default=0, verbose_name="documentos revisados")),
                (
                    "documentos_corregidos",
                    models.PositiveIntegerField(
                        default=0,
                        verbose_name="documentos corregidos o con diferencia",
                    ),
                ),
                (
                    "filtros_documento_ids",
                    models.JSONField(blank=True, default=None, null=True, verbose_name="filtro ids documento"),
                ),
                ("detalle", models.JSONField(default=list, verbose_name="detalle diferencias")),
                (
                    "usuario",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="cxc_verificaciones_saldo",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="usuario",
                    ),
                ),
            ],
            options={
                "verbose_name": "verificación saldo CxC",
                "verbose_name_plural": "verificaciones saldo CxC",
                "db_table": "cce_verificacion_saldo_cxc_ejecucion",
                "ordering": ("-id",),
            },
        ),
    ]
