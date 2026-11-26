from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0102_documento_valor_flete"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.CreateModel(
                    name="CorreoFacturaCompraConfig",
                    fields=[
                        ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                        ("created_at", models.DateTimeField(auto_now_add=True)),
                        ("updated_at", models.DateTimeField(auto_now=True)),
                        (
                            "tipo_conexion",
                            models.CharField(
                                choices=[
                                    ("imap", "IMAP"),
                                    ("gmail_oauth", "Gmail (OAuth)"),
                                    ("outlook_oauth", "Outlook (OAuth)"),
                                ],
                                default="imap",
                                max_length=32,
                            ),
                        ),
                        ("email", models.CharField(blank=True, default="", max_length=254)),
                        ("activo", models.BooleanField(default=False)),
                        ("imap_host", models.CharField(blank=True, default="", max_length=255)),
                        ("imap_port", models.PositiveIntegerField(default=993)),
                        ("imap_use_ssl", models.BooleanField(default=True)),
                        ("credenciales_cifradas", models.TextField(blank=True, default="")),
                        ("oauth_provider_user_id", models.CharField(blank=True, default="", max_length=255)),
                        ("oauth_access_token_cifrado", models.TextField(blank=True, default="")),
                        ("ultimo_uid_procesado", models.CharField(blank=True, default="", max_length=64)),
                        ("gmail_history_id", models.CharField(blank=True, default="", max_length=64)),
                        ("ultima_sincronizacion_at", models.DateTimeField(blank=True, null=True)),
                        (
                            "estado_conexion",
                            models.CharField(
                                choices=[
                                    ("desconectado", "Desconectado"),
                                    ("conectado", "Conectado"),
                                    ("error", "Error"),
                                ],
                                default="desconectado",
                                max_length=32,
                            ),
                        ),
                        ("ultimo_error", models.TextField(blank=True, default="")),
                        (
                            "tipo_documento",
                            models.ForeignKey(
                                blank=True,
                                null=True,
                                on_delete=django.db.models.deletion.SET_NULL,
                                related_name="correo_factura_configs",
                                to="inventory.tipodocumento",
                            ),
                        ),
                    ],
                    options={
                        "verbose_name": "configuración correo factura compra",
                        "verbose_name_plural": "configuraciones correo factura compra",
                        "db_table": "inc_correo_factura_compra_config",
                    },
                ),
                migrations.CreateModel(
                    name="CorreoFacturaCompraLog",
                    fields=[
                        ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                        ("message_id", models.CharField(max_length=512, unique=True)),
                        ("remitente", models.CharField(blank=True, default="", max_length=512)),
                        ("asunto", models.CharField(blank=True, default="", max_length=1024)),
                        ("fecha_correo", models.DateTimeField(blank=True, null=True)),
                        (
                            "estado",
                            models.CharField(
                                choices=[
                                    ("descartado", "Descartado"),
                                    ("procesado", "Procesado"),
                                    ("error", "Error"),
                                    ("revision_manual", "Revisión manual"),
                                ],
                                max_length=32,
                            ),
                        ),
                        ("motivo_descarte", models.CharField(blank=True, default="", max_length=255)),
                        ("error_detalle", models.TextField(blank=True, default="")),
                        ("adjunto_nombre", models.CharField(blank=True, default="", max_length=512)),
                        ("adjunto_tipo", models.CharField(blank=True, default="", max_length=128)),
                        ("created_at", models.DateTimeField(auto_now_add=True)),
                        (
                            "documento",
                            models.ForeignKey(
                                blank=True,
                                null=True,
                                on_delete=django.db.models.deletion.SET_NULL,
                                related_name="correos_factura_origen",
                                to="inventory.documento",
                            ),
                        ),
                    ],
                    options={
                        "verbose_name": "log correo factura compra",
                        "verbose_name_plural": "logs correo factura compra",
                        "db_table": "inc_correo_factura_compra_log",
                        "ordering": ("-created_at",),
                    },
                ),
                migrations.AddField(
                    model_name="documento",
                    name="requiere_revision_correo",
                    field=models.BooleanField(
                        default=False,
                        help_text="True cuando la factura llegó por correo pero la lectura IA falló o quedó incompleta.",
                        verbose_name="requiere revisión por correo",
                    ),
                ),
                migrations.AddField(
                    model_name="documento",
                    name="clasificacion_compra_estado",
                    field=models.SmallIntegerField(
                        choices=[(0, "Sin clasificar"), (1, "Propuesta"), (2, "Confirmada")],
                        default=0,
                        verbose_name="estado clasificación compra",
                    ),
                ),
                migrations.AddField(
                    model_name="documento",
                    name="correo_message_id",
                    field=models.CharField(
                        blank=True,
                        db_index=True,
                        max_length=512,
                        null=True,
                        verbose_name="Message-ID correo origen",
                    ),
                ),
                migrations.AlterField(
                    model_name="documento",
                    name="origen",
                    field=models.SmallIntegerField(
                        blank=True,
                        choices=[
                            (0, "NA"),
                            (1, "Digitado"),
                            (2, "Duplicado"),
                            (3, "Importado"),
                            (4, "QR"),
                            (5, "Explosion Kit"),
                            (6, "Recibida por correo"),
                        ],
                        default=0,
                        null=True,
                    ),
                ),
            ],
            database_operations=[
                migrations.RunSQL(
                    sql="""
                        CREATE TABLE IF NOT EXISTS inc_correo_factura_compra_config (
                            id bigserial PRIMARY KEY,
                            created_at timestamptz NOT NULL DEFAULT now(),
                            updated_at timestamptz NOT NULL DEFAULT now(),
                            tipo_conexion varchar(32) NOT NULL DEFAULT 'imap',
                            email varchar(254) NOT NULL DEFAULT '',
                            activo boolean NOT NULL DEFAULT false,
                            imap_host varchar(255) NOT NULL DEFAULT '',
                            imap_port integer NOT NULL DEFAULT 993,
                            imap_use_ssl boolean NOT NULL DEFAULT true,
                            credenciales_cifradas text NOT NULL DEFAULT '',
                            oauth_provider_user_id varchar(255) NOT NULL DEFAULT '',
                            oauth_access_token_cifrado text NOT NULL DEFAULT '',
                            ultimo_uid_procesado varchar(64) NOT NULL DEFAULT '',
                            gmail_history_id varchar(64) NOT NULL DEFAULT '',
                            ultima_sincronizacion_at timestamptz NULL,
                            estado_conexion varchar(32) NOT NULL DEFAULT 'desconectado',
                            ultimo_error text NOT NULL DEFAULT '',
                            tipo_documento_id bigint NULL REFERENCES inp_tipo_documento(id) ON DELETE SET NULL
                        );
                        CREATE TABLE IF NOT EXISTS inc_correo_factura_compra_log (
                            id bigserial PRIMARY KEY,
                            message_id varchar(512) NOT NULL UNIQUE,
                            remitente varchar(512) NOT NULL DEFAULT '',
                            asunto varchar(1024) NOT NULL DEFAULT '',
                            fecha_correo timestamptz NULL,
                            estado varchar(32) NOT NULL,
                            motivo_descarte varchar(255) NOT NULL DEFAULT '',
                            error_detalle text NOT NULL DEFAULT '',
                            adjunto_nombre varchar(512) NOT NULL DEFAULT '',
                            adjunto_tipo varchar(128) NOT NULL DEFAULT '',
                            created_at timestamptz NOT NULL DEFAULT now(),
                            documento_id bigint NULL REFERENCES inm_documento(id) ON DELETE SET NULL
                        );
                        ALTER TABLE inm_documento ADD COLUMN IF NOT EXISTS requiere_revision_correo boolean NOT NULL DEFAULT false;
                        ALTER TABLE inm_documento ADD COLUMN IF NOT EXISTS clasificacion_compra_estado smallint NOT NULL DEFAULT 0;
                        ALTER TABLE inm_documento ADD COLUMN IF NOT EXISTS correo_message_id varchar(512) NULL;
                        CREATE INDEX IF NOT EXISTS inm_documento_correo_message_id_idx ON inm_documento (correo_message_id);
                    """,
                    reverse_sql="""
                        DROP TABLE IF EXISTS inc_correo_factura_compra_log;
                        DROP TABLE IF EXISTS inc_correo_factura_compra_config;
                        ALTER TABLE inm_documento DROP COLUMN IF EXISTS requiere_revision_correo;
                        ALTER TABLE inm_documento DROP COLUMN IF EXISTS clasificacion_compra_estado;
                        DROP INDEX IF EXISTS inm_documento_correo_message_id_idx;
                        ALTER TABLE inm_documento DROP COLUMN IF EXISTS correo_message_id;
                    """,
                ),
            ],
        ),
    ]
