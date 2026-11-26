from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0022_merge_20260813_1021"),
    ]

    operations = [
        migrations.CreateModel(
            name="UsuarioPreferenciaUi",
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
                ("clave", models.CharField(max_length=100)),
                ("valor", models.JSONField(default=dict)),
                (
                    "usuario",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="preferencias_ui",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "verbose_name": "preferencia UI de usuario",
                "verbose_name_plural": "preferencias UI de usuario",
                "db_table": "ttp_usuario_preferencia",
                "unique_together": {("usuario", "clave")},
            },
        ),
    ]
