# Migración creada manualmente para evitar InconsistentMigrationHistory
# al ejecutar makemigrations. Tabla: inc_certificado_digital

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0013_tipodocumento_motivo_nota_dian_and_more"),
        ("core", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="CertificadoDigital",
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
                ("clave", models.CharField(max_length=250, verbose_name="clave")),
                (
                    "vigencia_desde",
                    models.DateField(
                        blank=True, null=True, verbose_name="vigencia desde"
                    ),
                ),
                (
                    "vigencia_hasta",
                    models.DateField(
                        blank=True, null=True, verbose_name="vigencia hasta"
                    ),
                ),
                (
                    "activo",
                    models.BooleanField(
                        default=True,
                        help_text="Solo un certificado activo por empresa.",
                        verbose_name="activo",
                    ),
                ),
                (
                    "archivo",
                    models.BinaryField(
                        help_text="Contenido del .p12 (almacenado cifrado con Fernet).",
                        verbose_name="archivo",
                    ),
                ),
                (
                    "emitido_por_nit",
                    models.CharField(
                        blank=True,
                        default="",
                        max_length=20,
                        verbose_name="emitido por NIT",
                    ),
                ),
                (
                    "emitido_por_nombre",
                    models.CharField(
                        blank=True,
                        default="",
                        max_length=150,
                        verbose_name="emitido por nombre",
                    ),
                ),
                (
                    "emitido_por_serial",
                    models.CharField(
                        blank=True,
                        default="",
                        max_length=50,
                        verbose_name="emitido por serial",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "creado_por",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="certificados_creados",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="creado por",
                    ),
                ),
                (
                    "empresa",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="certificados_digitales",
                        to="core.suscriptorempresa",
                        verbose_name="empresa",
                    ),
                ),
            ],
            options={
                "verbose_name": "certificado digital",
                "verbose_name_plural": "certificados digitales",
                "db_table": "inc_certificado_digital",
                "ordering": ["-created_at"],
            },
        ),
    ]
