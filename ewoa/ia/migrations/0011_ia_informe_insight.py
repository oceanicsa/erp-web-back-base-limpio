import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("ia", "0010_alter_iaconsultaauditoria_canal"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="IaInformeInsight",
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
                    "informe_codigo",
                    models.CharField(max_length=120, verbose_name="código informe"),
                ),
                (
                    "informe_titulo",
                    models.CharField(max_length=255, verbose_name="título informe"),
                ),
                (
                    "filtros_resumen",
                    models.TextField(
                        blank=True, default="", verbose_name="resumen filtros"
                    ),
                ),
                (
                    "retroalimentacion",
                    models.TextField(verbose_name="retroalimentación"),
                ),
                (
                    "acciones",
                    models.JSONField(
                        default=list, verbose_name="acciones recomendadas"
                    ),
                ),
                (
                    "resumen_corto",
                    models.TextField(
                        blank=True, default="", verbose_name="resumen para copiar"
                    ),
                ),
                (
                    "metadata",
                    models.JSONField(blank=True, default=dict, verbose_name="metadata"),
                ),
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True, verbose_name="fecha"),
                ),
                (
                    "usuario",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="ia_informe_insights",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="usuario",
                    ),
                ),
            ],
            options={
                "verbose_name": "insight informe IA",
                "verbose_name_plural": "insights informes IA",
                "db_table": "cia_informe_insight",
                "ordering": ("-created_at", "-id"),
            },
        ),
        migrations.AddIndex(
            model_name="iainformeinsight",
            index=models.Index(
                fields=["usuario", "-created_at"],
                name="cia_informe_insight_user_dt",
            ),
        ),
        migrations.AlterField(
            model_name="iaconsultaauditoria",
            name="action_type",
            field=models.CharField(
                choices=[
                    ("sql", "Consulta SQL"),
                    ("dashboard", "Dashboard"),
                    ("report", "Informe"),
                    ("documento", "Documento"),
                    ("chat", "Chat sin ejecución"),
                    ("clarify", "Aclaración"),
                    ("lectura_factura", "Lectura factura OCR"),
                    ("lectura_extracto", "Lectura extracto bancario"),
                    ("informe_analisis", "Análisis IA sobre informe"),
                ],
                default="chat",
                max_length=32,
                verbose_name="tipo de acción",
            ),
        ),
    ]
