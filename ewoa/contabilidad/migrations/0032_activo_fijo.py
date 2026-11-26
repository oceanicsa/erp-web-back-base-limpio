# Maestro Activos Fijos (HU-AF-02) — ctm_activo_fijo

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("contabilidad", "0031_tipo_activo_fijo"),
    ]

    operations = [
        migrations.CreateModel(
            name="ActivoFijo",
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
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "codigo",
                    models.CharField(
                        db_index=True,
                        editable=False,
                        max_length=50,
                        unique=True,
                        verbose_name="código",
                    ),
                ),
                (
                    "descripcion",
                    models.CharField(max_length=255, verbose_name="descripción"),
                ),
                (
                    "vida_util",
                    models.PositiveIntegerField(
                        blank=True,
                        help_text="Opcional. Si se omite al crear, puede tomarse del tipo.",
                        null=True,
                        verbose_name="vida útil (meses)",
                    ),
                ),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="activos_fijos_creados",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="usuario creación",
                    ),
                ),
                (
                    "tipo_activo_fijo",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="activos_fijos",
                        to="contabilidad.tipoactivofijo",
                        verbose_name="tipo de activo fijo",
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="activos_fijos_modificados",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="usuario modificación",
                    ),
                ),
            ],
            options={
                "verbose_name": "activo fijo",
                "verbose_name_plural": "activos fijos",
                "db_table": "ctm_activo_fijo",
                "ordering": ["codigo"],
                "permissions": [
                    ("activo_fijo_export", "Exportar activos fijos"),
                    ("activo_fijo_print", "Imprimir activos fijos"),
                ],
            },
        ),
    ]
