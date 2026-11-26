# Generated manually

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("common", "0013_tercero_responsable_de_iva"),
    ]

    operations = [
        migrations.CreateModel(
            name="ParametrizacionDashboard",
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
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "codigo",
                    models.CharField(
                        max_length=64, unique=True, verbose_name="código widget"
                    ),
                ),
                (
                    "visualizar",
                    models.BooleanField(default=True, verbose_name="visualizar"),
                ),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=models.deletion.SET_NULL,
                        related_name="%(class)s_created",
                        to="users.user",
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=models.deletion.SET_NULL,
                        related_name="%(class)s_updated",
                        to="users.user",
                    ),
                ),
            ],
            options={
                "verbose_name": "parametrización dashboard",
                "verbose_name_plural": "parametrizaciones dashboard",
                "db_table": "ttp_parametrizacion_dashboard",
                "ordering": ("codigo",),
            },
        ),
    ]
