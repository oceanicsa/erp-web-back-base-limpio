# Generated manually for UsuarioTutorialProgreso

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0012_sync_role_groups_tenant"),
    ]

    operations = [
        migrations.CreateModel(
            name="UsuarioTutorialProgreso",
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
                    "onboarding_prompt_views",
                    models.PositiveSmallIntegerField(default=0),
                ),
                (
                    "onboarding_step_id",
                    models.CharField(default="welcome", max_length=64),
                ),
                ("onboarding_completed", models.BooleanField(default=False)),
                (
                    "productos_step_id",
                    models.CharField(default="welcome", max_length=64),
                ),
                ("productos_completed", models.BooleanField(default=False)),
                (
                    "productos_product_id",
                    models.IntegerField(blank=True, null=True),
                ),
                (
                    "factura_step_id",
                    models.CharField(default="welcome", max_length=64),
                ),
                ("factura_completed", models.BooleanField(default=False)),
                (
                    "informes_step_id",
                    models.CharField(default="welcome", max_length=64),
                ),
                ("informes_completed", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "usuario",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="tutorial_progreso",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "verbose_name": "progreso tutorial usuario",
                "verbose_name_plural": "progresos tutorial usuarios",
                "db_table": "usuario_tutorial_progreso",
            },
        ),
    ]
