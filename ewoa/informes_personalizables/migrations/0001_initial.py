from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion

import ewoa.informes_personalizables.catalogo


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="EstructuraInforme",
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
                ("nombre", models.CharField(max_length=150, verbose_name="nombre")),
                (
                    "tabla_base",
                    models.CharField(
                        choices=[
                            ("terceros", "Terceros"),
                            ("productos", "Productos"),
                            ("formas_pago", "Formas de pago"),
                            ("facturas_venta", "Facturas de venta"),
                            ("facturas_compra", "Facturas de compra"),
                        ],
                        max_length=32,
                        verbose_name="tabla base",
                    ),
                ),
                ("campos", models.JSONField(default=list, verbose_name="campos")),
                (
                    "filtros_default",
                    models.JSONField(
                        default=dict, verbose_name="filtros por defecto"
                    ),
                ),
                (
                    "layout_pdf",
                    models.JSONField(
                        default=ewoa.informes_personalizables.catalogo.layout_pdf_default,
                        verbose_name="layout PDF",
                    ),
                ),
                (
                    "ultima_ejecucion_at",
                    models.DateTimeField(
                        blank=True, null=True, verbose_name="última ejecución"
                    ),
                ),
                (
                    "usuario",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="estructuras_informe",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="usuario",
                    ),
                ),
            ],
            options={
                "verbose_name": "estructura de informe",
                "verbose_name_plural": "estructuras de informe",
                "db_table": "inf_estructura_informe",
                "ordering": ["-updated_at"],
            },
        ),
        migrations.AddConstraint(
            model_name="estructurainforme",
            constraint=models.UniqueConstraint(
                fields=("usuario", "nombre"),
                condition=models.Q(activo=True),
                name="uniq_estructura_informe_usuario_nombre_activo",
            ),
        ),
    ]
