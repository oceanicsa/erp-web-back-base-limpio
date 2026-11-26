from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("inventory", "0072_estandar_delete_documentoitem_permiso"),
        ("cxc", "0015_cuentabancariacaja_numero_cuenta_opcional"),
    ]

    operations = [
        migrations.CreateModel(
            name="ImportacionCarteraEjecucion",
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
                    "modulo",
                    models.CharField(
                        choices=[("cxc", "CxC"), ("cxp", "CxP")], max_length=3
                    ),
                ),
                ("cant_procesados", models.PositiveIntegerField(default=0)),
                ("cant_creados", models.PositiveIntegerField(default=0)),
                ("cant_con_error", models.PositiveIntegerField(default=0)),
                (
                    "bodega",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="importaciones_cartera",
                        to="inventory.bodega",
                    ),
                ),
                (
                    "usuario",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="importaciones_cartera",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "verbose_name": "importación cartera",
                "verbose_name_plural": "importaciones cartera",
                "db_table": "cxc_importacion_cartera_ejecucion",
                "ordering": ["-created_at"],
            },
        ),
    ]
