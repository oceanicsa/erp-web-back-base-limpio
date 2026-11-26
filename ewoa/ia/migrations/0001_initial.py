# Generated manually for módulo consultas IA

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="IaConfiguracionEmpresa",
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
                    "contexto_negocio",
                    models.TextField(
                        blank=True,
                        default="",
                        help_text="Descripción del negocio para contextualizar preguntas (máx. 750 caracteres).",
                        max_length=750,
                        verbose_name="contexto de negocio",
                    ),
                ),
                (
                    "habilitado_empresa",
                    models.BooleanField(
                        default=False,
                        help_text="Debe activarse desde soporte/admin cuando el plan lo incluye.",
                        verbose_name="IA habilitada en la empresa",
                    ),
                ),
                (
                    "usuarios_habilitados_ids",
                    models.JSONField(
                        blank=True,
                        default=list,
                        help_text="Lista de IDs de usuario con permiso de uso. Vacía = nadie (HU-007).",
                        verbose_name="IDs de usuarios con acceso",
                    ),
                ),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True, verbose_name="actualizado"),
                ),
            ],
            options={
                "verbose_name": "configuración IA empresa",
                "verbose_name_plural": "configuraciones IA empresa",
                "db_table": "cia_configuracion_empresa",
            },
        ),
        migrations.CreateModel(
            name="IaConversacion",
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
                    "modulo_activo",
                    models.CharField(
                        choices=[
                            ("general", "General"),
                            ("facturacion", "Facturación"),
                            ("inventario", "Inventario"),
                            ("contabilidad", "Contabilidad"),
                            ("cxc", "CxC"),
                            ("cxp", "CxP"),
                            ("pos", "POS"),
                            ("nomina", "Nómina"),
                            ("reportes", "Reportes"),
                        ],
                        default="general",
                        max_length=32,
                        verbose_name="módulo activo",
                    ),
                ),
                (
                    "titulo",
                    models.CharField(
                        blank=True, default="", max_length=200, verbose_name="título"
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
                        related_name="ia_conversaciones",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="usuario",
                    ),
                ),
            ],
            options={
                "verbose_name": "conversación IA",
                "verbose_name_plural": "conversaciones IA",
                "db_table": "cia_conversacion",
                "ordering": ("-updated_at", "-id"),
                "permissions": [
                    ("use_agente_ia", "Puede usar el agente de IA Oceanic"),
                ],
            },
        ),
        migrations.CreateModel(
            name="IaMensaje",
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
                    "rol",
                    models.CharField(
                        choices=[
                            ("user", "Usuario"),
                            ("assistant", "Asistente"),
                            ("system", "Sistema"),
                        ],
                        max_length=16,
                        verbose_name="rol",
                    ),
                ),
                ("contenido", models.TextField(verbose_name="contenido")),
                (
                    "metadata",
                    models.JSONField(
                        blank=True,
                        default=dict,
                        help_text="SQL propuesto, acción, parámetros de informe, etc.",
                        verbose_name="metadata",
                    ),
                ),
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True, verbose_name="creado"),
                ),
                (
                    "conversacion",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="mensajes",
                        to="ia.iaconversacion",
                        verbose_name="conversación",
                    ),
                ),
            ],
            options={
                "verbose_name": "mensaje IA",
                "verbose_name_plural": "mensajes IA",
                "db_table": "cia_mensaje",
                "ordering": ("created_at", "id"),
            },
        ),
        migrations.CreateModel(
            name="IaConsultaAuditoria",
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
                    "canal",
                    models.CharField(
                        choices=[("erp", "ERP"), ("whatsapp", "WhatsApp")],
                        default="erp",
                        max_length=16,
                        verbose_name="canal",
                    ),
                ),
                (
                    "action_type",
                    models.CharField(
                        choices=[
                            ("sql", "Consulta SQL"),
                            ("dashboard", "Dashboard"),
                            ("report", "Informe"),
                            ("chat", "Chat sin ejecución"),
                            ("clarify", "Aclaración"),
                        ],
                        default="chat",
                        max_length=16,
                        verbose_name="tipo de acción",
                    ),
                ),
                (
                    "pregunta",
                    models.TextField(blank=True, default="", verbose_name="pregunta"),
                ),
                (
                    "sql_ejecutado",
                    models.TextField(blank=True, default="", verbose_name="SQL ejecutado"),
                ),
                (
                    "filas_devueltas",
                    models.PositiveIntegerField(
                        blank=True, null=True, verbose_name="filas devueltas"
                    ),
                ),
                (
                    "resultado_resumen",
                    models.TextField(blank=True, default="", verbose_name="resumen resultado"),
                ),
                (
                    "error_message",
                    models.TextField(blank=True, default="", verbose_name="error"),
                ),
                (
                    "metadata",
                    models.JSONField(blank=True, default=dict, verbose_name="metadata"),
                ),
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True, verbose_name="fecha"),
                ),
                (
                    "conversacion",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="auditorias",
                        to="ia.iaconversacion",
                        verbose_name="conversación",
                    ),
                ),
                (
                    "mensaje",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="auditorias",
                        to="ia.iamensaje",
                        verbose_name="mensaje",
                    ),
                ),
                (
                    "usuario",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="ia_consultas_auditoria",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="usuario",
                    ),
                ),
            ],
            options={
                "verbose_name": "auditoría consulta IA",
                "verbose_name_plural": "auditorías consultas IA",
                "db_table": "cia_consulta_auditoria",
                "ordering": ("-id",),
            },
        ),
    ]
