import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("inventory", "0001_initial"),
        ("pos", "0028_posbodegaconfiguracion_monedero_pin"),
    ]

    operations = [
        migrations.CreateModel(
            name="PosMonederoApertura",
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
                    "origen",
                    models.CharField(
                        choices=[
                            ("apertura_dia", "Apertura de día"),
                            ("pago_pos", "Pago POS"),
                            ("wizard_configuracion", "Configuración impresoras"),
                        ],
                        db_index=True,
                        max_length=40,
                        verbose_name="origen",
                    ),
                ),
                (
                    "modo_envio",
                    models.CharField(
                        choices=[
                            ("pulso", "Pulso cajón"),
                            ("ticket_prueba", "Ticket de prueba"),
                        ],
                        default="pulso",
                        max_length=20,
                        verbose_name="modo de envío",
                    ),
                ),
                (
                    "enviado",
                    models.BooleanField(
                        default=False, verbose_name="enviado a impresora"
                    ),
                ),
                (
                    "motivo",
                    models.CharField(
                        blank=True,
                        default="",
                        max_length=64,
                        verbose_name="motivo / resultado",
                    ),
                ),
                (
                    "impresora_id",
                    models.PositiveBigIntegerField(
                        blank=True,
                        null=True,
                        verbose_name="ID impresora PrintNode",
                    ),
                ),
                (
                    "monedero_pin",
                    models.PositiveSmallIntegerField(
                        blank=True, null=True, verbose_name="pin monedero"
                    ),
                ),
                (
                    "print_job_id",
                    models.CharField(
                        blank=True,
                        default="",
                        max_length=64,
                        verbose_name="ID trabajo PrintNode",
                    ),
                ),
                (
                    "detalle",
                    models.JSONField(blank=True, default=dict, verbose_name="detalle"),
                ),
                (
                    "created_at",
                    models.DateTimeField(
                        auto_now_add=True,
                        db_index=True,
                        verbose_name="fecha y hora",
                    ),
                ),
                (
                    "bodega",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="pos_monedero_aperturas",
                        to="inventory.bodega",
                        verbose_name="bodega",
                    ),
                ),
                (
                    "control_diario",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="monedero_aperturas",
                        to="pos.poscontroldiario",
                        verbose_name="control diario",
                    ),
                ),
                (
                    "usuario",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="pos_monedero_aperturas",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="usuario",
                    ),
                ),
            ],
            options={
                "verbose_name": "apertura monedero POS",
                "verbose_name_plural": "aperturas monedero POS",
                "db_table": "pos_monedero_apertura",
                "ordering": ["-created_at"],
            },
        ),
        migrations.AddIndex(
            model_name="posmonederoapertura",
            index=models.Index(
                fields=["bodega", "created_at"],
                name="pos_moneder_bodega__a8f3c2_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="posmonederoapertura",
            index=models.Index(
                fields=["origen", "created_at"],
                name="pos_moneder_origen__4d1e91_idx",
            ),
        ),
    ]
