# Generated manually for PrintBridge MVP

import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("pos", "0034_poscontroldiario_conteo_efectivo"),
    ]

    operations = [
        migrations.CreateModel(
            name="PrintBridgeAgente",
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
                    "agent_uuid",
                    models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
                ),
                ("nombre_equipo", models.CharField(blank=True, default="", max_length=200)),
                (
                    "machine_fingerprint",
                    models.CharField(blank=True, default="", max_length=128),
                ),
                (
                    "estado",
                    models.CharField(
                        choices=[("activo", "Activo"), ("revocado", "Revocado")],
                        default="activo",
                        max_length=20,
                    ),
                ),
                (
                    "refresh_token_hash",
                    models.CharField(blank=True, default="", max_length=128),
                ),
                (
                    "version_agente",
                    models.CharField(blank=True, default="", max_length=40),
                ),
                ("ultimo_ping", models.DateTimeField(blank=True, null=True)),
                ("ultima_ip", models.GenericIPAddressField(blank=True, null=True)),
                (
                    "channel_group",
                    models.CharField(blank=True, default="", max_length=120),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "bodega",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="print_bridge_agentes",
                        to="inventory.bodega",
                    ),
                ),
                (
                    "registered_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="print_bridge_agentes_registrados",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "db_table": "pos_print_bridge_agente",
            },
        ),
        migrations.CreateModel(
            name="PrintBridgeEnrollCode",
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
                ("code", models.CharField(max_length=8, unique=True)),
                ("expires_at", models.DateTimeField()),
                ("used_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "bodega",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        to="inventory.bodega",
                    ),
                ),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "db_table": "pos_print_bridge_enroll_code",
            },
        ),
        migrations.CreateModel(
            name="PrintBridgeImpresora",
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
                ("local_printer_id", models.CharField(max_length=512)),
                ("nombre", models.CharField(max_length=300)),
                ("descripcion", models.CharField(blank=True, default="", max_length=500)),
                ("activa", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "agente",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="impresoras",
                        to="pos.printbridgeagente",
                    ),
                ),
            ],
            options={
                "db_table": "pos_print_bridge_impresora",
                "unique_together": {("agente", "local_printer_id")},
            },
        ),
        migrations.CreateModel(
            name="PrintBridgeJob",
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
                ("titulo", models.CharField(default="Oceanic POS", max_length=200)),
                ("content_base64", models.TextField()),
                ("tipo", models.CharField(blank=True, default="raw", max_length=40)),
                ("documento_id", models.IntegerField(blank=True, null=True)),
                (
                    "estado",
                    models.CharField(
                        choices=[
                            ("queued", "En cola"),
                            ("sent", "Enviado WS"),
                            ("printing", "Imprimiendo"),
                            ("done", "OK"),
                            ("failed", "Fallido"),
                        ],
                        default="queued",
                        max_length=20,
                    ),
                ),
                ("error_message", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "agente",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="jobs",
                        to="pos.printbridgeagente",
                    ),
                ),
                (
                    "impresora",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="jobs",
                        to="pos.printbridgeimpresora",
                    ),
                ),
            ],
            options={
                "db_table": "pos_print_bridge_job",
            },
        ),
        migrations.AddIndex(
            model_name="printbridgeagente",
            index=models.Index(
                fields=["bodega", "estado"], name="pos_print_b_bodega__a1b2c3_idx"
            ),
        ),
        migrations.AddIndex(
            model_name="printbridgejob",
            index=models.Index(
                fields=["agente", "estado"], name="pos_print_b_agente__d4e5f6_idx"
            ),
        ),
    ]
