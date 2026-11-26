# Generated manually for nómina electrónica DIAN

import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0133_merge_20261030_1131"),
        ("nomina", "0027_conceptos_ausencia"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="NominaElectronica",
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
                    "proceso_uuid",
                    models.UUIDField(db_index=True, default=uuid.uuid4),
                ),
                (
                    "tipo_documento",
                    models.PositiveSmallIntegerField(
                        choices=[
                            (0, "Documento soporte"),
                            (1, "Nota de ajuste reemplazo"),
                            (2, "Nota de eliminación"),
                        ],
                        default=0,
                    ),
                ),
                ("prefijo", models.CharField(max_length=5)),
                ("numero", models.PositiveIntegerField()),
                (
                    "consecutivo",
                    models.CharField(blank=True, default="", max_length=50),
                ),
                (
                    "estado_envio",
                    models.PositiveSmallIntegerField(
                        choices=[
                            (0, "Sin enviar"),
                            (1, "Enviado OK"),
                            (2, "Pendiente autorización DIAN"),
                            (9, "Enviado error"),
                        ],
                        db_index=True,
                        default=0,
                    ),
                ),
                ("cune", models.CharField(blank=True, default="", max_length=100)),
                (
                    "trackid",
                    models.CharField(blank=True, default="", max_length=100),
                ),
                (
                    "response_respuesta",
                    models.CharField(blank=True, default="", max_length=20),
                ),
                (
                    "response_resultado",
                    models.CharField(blank=True, default="", max_length=50),
                ),
                (
                    "response_mensaje",
                    models.TextField(blank=True, default=""),
                ),
                (
                    "reglas_rechazo",
                    models.TextField(blank=True, default=""),
                ),
                (
                    "reglas_notificacion",
                    models.TextField(blank=True, default=""),
                ),
                ("enviado_en", models.DateTimeField(blank=True, null=True)),
                (
                    "request_object",
                    models.TextField(blank=True, default=""),
                ),
                (
                    "response_object",
                    models.TextField(blank=True, default=""),
                ),
                (
                    "documento_xml",
                    models.TextField(blank=True, default=""),
                ),
                (
                    "detalle",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="documentos_electronicos",
                        to="nomina.nominadetalle",
                    ),
                ),
                (
                    "faclatam_peticion",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="nomina_electronica_docs",
                        to="inventory.faclatampeticion",
                    ),
                ),
                (
                    "referencia",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="notas_ajuste",
                        to="nomina.nominaelectronica",
                    ),
                ),
                (
                    "usuario_envio",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="nomina_electronica_envios",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "verbose_name": "nómina electrónica",
                "verbose_name_plural": "nóminas electrónicas",
                "db_table": "nomina_electronica",
                "ordering": ["-id"],
            },
        ),
        migrations.CreateModel(
            name="NominaElectronicaLog",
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
                ("observaciones", models.TextField()),
                (
                    "nomina_electronica",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="logs",
                        to="nomina.nominaelectronica",
                    ),
                ),
            ],
            options={
                "verbose_name": "log nómina electrónica",
                "verbose_name_plural": "logs nómina electrónica",
                "db_table": "nomina_electronica_log",
                "ordering": ["-created_at"],
            },
        ),
        migrations.AddConstraint(
            model_name="nominaelectronica",
            constraint=models.UniqueConstraint(
                fields=("prefijo", "numero"),
                name="nomina_electronica_prefijo_numero_uniq",
            ),
        ),
    ]
