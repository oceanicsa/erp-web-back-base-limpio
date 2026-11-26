import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("core", "0021_delete_erppymewebhookindex"),
    ]

    operations = [
        migrations.CreateModel(
            name="ParametrizacionAgenteSesion",
            fields=[
                (
                    "id",
                    models.AutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "estado",
                    models.CharField(
                        choices=[
                            ("en_curso", "En curso"),
                            ("finalizada", "Finalizada"),
                        ],
                        default="en_curso",
                        max_length=16,
                        verbose_name="estado",
                    ),
                ),
                (
                    "slots",
                    models.JSONField(blank=True, default=dict, verbose_name="slots"),
                ),
                (
                    "interacciones_usadas",
                    models.PositiveIntegerField(
                        default=0,
                        verbose_name="interacciones usadas",
                    ),
                ),
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True, verbose_name="creado"),
                ),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True, verbose_name="actualizado"),
                ),
                (
                    "usuario",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="parametrizacion_agente_sesiones",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="usuario",
                    ),
                ),
            ],
            options={
                "verbose_name": "sesión agente parametrización",
                "verbose_name_plural": "sesiones agente parametrización",
                "db_table": "core_parametrizacion_agente_sesion",
                "ordering": ("-updated_at", "-id"),
            },
        ),
        migrations.CreateModel(
            name="ParametrizacionAgenteMensaje",
            fields=[
                (
                    "id",
                    models.AutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "rol",
                    models.CharField(
                        choices=[
                            ("user", "Usuario"),
                            ("assistant", "Asistente"),
                        ],
                        max_length=16,
                        verbose_name="rol",
                    ),
                ),
                ("contenido", models.TextField(verbose_name="contenido")),
                (
                    "metadata",
                    models.JSONField(
                        blank=True, default=dict, verbose_name="metadata"
                    ),
                ),
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True, verbose_name="creado"),
                ),
                (
                    "sesion",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="mensajes",
                        to="core.parametrizacionagentesesion",
                        verbose_name="sesión",
                    ),
                ),
            ],
            options={
                "verbose_name": "mensaje agente parametrización",
                "verbose_name_plural": "mensajes agente parametrización",
                "db_table": "core_parametrizacion_agente_mensaje",
                "ordering": ("id",),
            },
        ),
        migrations.AddIndex(
            model_name="parametrizacionagentesesion",
            index=models.Index(
                fields=["usuario", "estado"],
                name="par_ag_sesion_usr_est_idx",
            ),
        ),
    ]
