# Generated manually for HU #1 integración ERP Pyme.

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0062_contabilizacion_automatica"),
        ("inventory", "0102_documento_valor_flete"),
    ]

    operations = [
        migrations.CreateModel(
            name="ErpPymeIntegracionConfig",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("activo", models.BooleanField(default=False, verbose_name="integración activa")),
                ("url_api", models.URLField(blank=True, default="", max_length=500, verbose_name="URL API ERP Pyme")),
                (
                    "webhook_url",
                    models.URLField(
                        blank=True,
                        default="",
                        help_text="URL donde ERP Pyme notifica el resultado de la pasarela.",
                        max_length=500,
                        verbose_name="URL webhook notificación",
                    ),
                ),
                ("token_cifrado", models.TextField(blank=True, default="", verbose_name="token cifrado")),
                ("recibos_caja_habilitado", models.BooleanField(default=False, verbose_name="trasladar recibos de caja")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "verbose_name": "configuración integración ERP Pyme",
                "verbose_name_plural": "configuraciones integración ERP Pyme",
                "db_table": "ctp_erp_pyme_integracion_config",
            },
        ),
        migrations.CreateModel(
            name="ErpPymeEnvio",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("origen", models.CharField(db_index=True, max_length=20, verbose_name="origen")),
                ("documento_id", models.BigIntegerField(db_index=True, verbose_name="ID documento origen")),
                ("prefijo", models.CharField(blank=True, default="", max_length=20, verbose_name="prefijo")),
                ("numero_documento", models.CharField(blank=True, default="", max_length=30, verbose_name="número documento")),
                ("tipo_documento_codigo", models.CharField(blank=True, default="", max_length=20, verbose_name="código tipo documento")),
                ("tipo_documento_descripcion", models.CharField(blank=True, default="", max_length=120, verbose_name="descripción tipo documento")),
                ("estado", models.SmallIntegerField(db_index=True, default=0, verbose_name="estado envío")),
                ("uuid_pasarela", models.CharField(blank=True, db_index=True, default="", max_length=64, verbose_name="UUID pasarela ERP Pyme")),
                ("mensaje", models.TextField(blank=True, default="", verbose_name="resultado o error")),
                ("respuesta_api", models.JSONField(blank=True, default=dict, verbose_name="respuesta API")),
                ("fecha_envio", models.DateTimeField(auto_now_add=True, verbose_name="fecha/hora envío")),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "verbose_name": "envío ERP Pyme",
                "verbose_name_plural": "envíos ERP Pyme",
                "db_table": "ctp_erp_pyme_envio",
                "ordering": ["-fecha_envio", "-id"],
            },
        ),
        migrations.CreateModel(
            name="ErpPymeTipoDocumentoHabilitado",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "config",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="tipos_documento_habilitados",
                        to="contabilidad.erppymeintegracionconfig",
                    ),
                ),
                (
                    "tipo_documento",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="erp_pyme_habilitaciones",
                        to="inventory.tipodocumento",
                    ),
                ),
            ],
            options={
                "verbose_name": "tipo documento ERP Pyme habilitado",
                "verbose_name_plural": "tipos documento ERP Pyme habilitados",
                "db_table": "ctp_erp_pyme_tipo_documento_habilitado",
            },
        ),
        migrations.AddIndex(
            model_name="erppymeenvio",
            index=models.Index(fields=["origen", "documento_id"], name="ctp_erp_pyme_orig_doc_idx"),
        ),
        migrations.AddIndex(
            model_name="erppymeenvio",
            index=models.Index(fields=["-fecha_envio"], name="ctp_erp_pyme_fecha_idx"),
        ),
        migrations.AddConstraint(
            model_name="erppymetipodocumentohabilitado",
            constraint=models.UniqueConstraint(
                fields=("config", "tipo_documento"),
                name="uniq_erp_pyme_config_tipo_doc",
            ),
        ),
    ]
