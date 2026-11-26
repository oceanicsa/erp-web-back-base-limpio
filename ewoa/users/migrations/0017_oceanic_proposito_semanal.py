# Generated manually for proposito semanal

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0016_oceaniclogro_aniversario"),
    ]

    operations = [
        migrations.CreateModel(
            name="OceanicPropositoCiclo",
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
                ("tips_pendientes", models.JSONField(default=list)),
                ("preguntas_pendientes", models.JSONField(default=list)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "verbose_name": "ciclo contenido proposito",
                "verbose_name_plural": "ciclos contenido proposito",
                "db_table": "oceanic_proposito_ciclo",
            },
        ),
        migrations.CreateModel(
            name="OceanicPropositoEntrega",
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
                            ("tip", "Tip semanal"),
                            ("pregunta", "Pregunta reflexiva"),
                        ],
                        max_length=16,
                    ),
                ),
                ("contenido_id", models.PositiveSmallIntegerField()),
                ("semana_key", models.CharField(max_length=12)),
                ("texto", models.TextField()),
                ("entregado_en", models.DateTimeField()),
                ("push_enviado", models.BooleanField(default=False)),
            ],
            options={
                "verbose_name": "entrega proposito semanal",
                "verbose_name_plural": "entregas proposito semanal",
                "db_table": "oceanic_proposito_entrega",
            },
        ),
        migrations.AddConstraint(
            model_name="oceanicpropositoentrega",
            constraint=models.UniqueConstraint(
                fields=("tipo", "semana_key"),
                name="uniq_oceanic_proposito_entrega_tipo_semana",
            ),
        ),
        migrations.CreateModel(
            name="OceanicPropositoVisto",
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
                ("visto_en", models.DateTimeField(auto_now_add=True)),
                (
                    "entrega",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="vistos",
                        to="users.oceanicpropositoentrega",
                    ),
                ),
                (
                    "usuario",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="proposito_vistos",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "verbose_name": "proposito visto",
                "verbose_name_plural": "propositos vistos",
                "db_table": "oceanic_proposito_visto",
                "unique_together": {("usuario", "entrega")},
            },
        ),
        migrations.CreateModel(
            name="OceanicPreguntaRespuestaPrivada",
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
                ("respuesta", models.TextField(blank=True, default="")),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "entrega",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="respuestas_privadas",
                        to="users.oceanicpropositoentrega",
                    ),
                ),
                (
                    "usuario",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="preguntas_reflexivas_respuestas",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "verbose_name": "respuesta reflexiva privada",
                "verbose_name_plural": "respuestas reflexivas privadas",
                "db_table": "oceanic_pregunta_respuesta_privada",
                "unique_together": {("usuario", "entrega")},
            },
        ),
    ]
