"""Migración manual: ampliaciones Servicio al Cliente (segmentos, eventos, tracking)."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("common", "0019_tercero_fechas_especiales_marketing"),
        ("marketing", "0002_configuracionmarketing_permisos_custom"),
    ]

    operations = [
        migrations.CreateModel(
            name="SegmentoMarketing",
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
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="fecha de creación")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="fecha de actualización")),
                ("nombre", models.CharField(max_length=150, unique=True, verbose_name="nombre")),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                (
                    "compras_minimas",
                    models.PositiveSmallIntegerField(
                        blank=True,
                        help_text="Mínimo de compras en el periodo indicado.",
                        null=True,
                        verbose_name="compras mínimas",
                    ),
                ),
                (
                    "dias_periodo_compras",
                    models.PositiveSmallIntegerField(
                        blank=True,
                        help_text="Ventana hacia atrás para contar compras mínimas.",
                        null=True,
                        verbose_name="días del periodo de compras",
                    ),
                ),
                (
                    "monto_minimo_ultima_compra",
                    models.DecimalField(
                        blank=True,
                        decimal_places=2,
                        max_digits=14,
                        null=True,
                        verbose_name="monto mínimo última compra",
                    ),
                ),
                (
                    "solo_con_marketing",
                    models.BooleanField(default=True, verbose_name="solo con consentimiento comercial"),
                ),
                (
                    "ciudad",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="segmentos_marketing",
                        to="common.ciudad",
                        verbose_name="ciudad",
                    ),
                ),
                (
                    "etiquetas",
                    models.ManyToManyField(
                        blank=True,
                        related_name="segmentos_marketing",
                        to="common.etiqueta",
                        verbose_name="etiquetas",
                    ),
                ),
            ],
            options={
                "verbose_name": "segmento de marketing",
                "verbose_name_plural": "segmentos de marketing",
                "db_table": "mkt_segmento",
                "ordering": ["nombre"],
            },
        ),
        migrations.CreateModel(
            name="EventoCampaniaMarketing",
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
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="fecha de creación")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="fecha de actualización")),
                (
                    "tipo",
                    models.CharField(
                        choices=[
                            ("ENVIO", "Envío"),
                            ("ENTREGA", "Entrega"),
                            ("APERTURA", "Apertura"),
                            ("CLIC", "Clic"),
                            ("CUPON_EMITIDO", "Cupón emitido"),
                            ("CUPON_REDIMIDO", "Cupón redimido"),
                            ("VISITA", "Visita registrada"),
                            ("BAJA", "Baja comercial"),
                        ],
                        db_index=True,
                        max_length=30,
                        verbose_name="tipo",
                    ),
                ),
                ("detalle", models.JSONField(blank=True, default=dict, verbose_name="detalle")),
                (
                    "cupon",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="eventos",
                        to="marketing.cupon",
                        verbose_name="cupón",
                    ),
                ),
                (
                    "envio",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="eventos",
                        to="marketing.enviomarketing",
                        verbose_name="envío",
                    ),
                ),
                (
                    "regla",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="eventos",
                        to="marketing.reglacampania",
                        verbose_name="regla",
                    ),
                ),
                (
                    "tercero",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="eventos_marketing",
                        to="common.tercero",
                        verbose_name="cliente",
                    ),
                ),
            ],
            options={
                "verbose_name": "evento de campaña",
                "verbose_name_plural": "eventos de campaña",
                "db_table": "mkt_evento_campania",
                "ordering": ["-created_at", "-id"],
            },
        ),
        migrations.AddIndex(
            model_name="eventocampaniamarketing",
            index=models.Index(fields=["tipo", "created_at"], name="mkt_evento_tipo_creado_idx"),
        ),
        migrations.AddField(
            model_name="enviomarketing",
            name="entregado_en",
            field=models.DateTimeField(blank=True, null=True, verbose_name="entregado en"),
        ),
        migrations.AddField(
            model_name="enviomarketing",
            name="abierto_en",
            field=models.DateTimeField(blank=True, null=True, verbose_name="abierto en"),
        ),
        migrations.AddField(
            model_name="enviomarketing",
            name="abierto_veces",
            field=models.PositiveIntegerField(default=0, verbose_name="aperturas"),
        ),
        migrations.AddField(
            model_name="enviomarketing",
            name="clic_en",
            field=models.DateTimeField(blank=True, null=True, verbose_name="clic en"),
        ),
        migrations.AddField(
            model_name="enviomarketing",
            name="clic_veces",
            field=models.PositiveIntegerField(default=0, verbose_name="clics"),
        ),
        migrations.AddField(
            model_name="enviomarketing",
            name="es_excedente",
            field=models.BooleanField(
                default=False,
                help_text="Correo enviado por encima del cupo incluido en el plan.",
                verbose_name="envío excedente",
            ),
        ),
        migrations.AddField(
            model_name="enviomarketing",
            name="token_seguimiento",
            field=models.CharField(
                blank=True,
                db_index=True,
                max_length=64,
                verbose_name="token de seguimiento",
            ),
        ),
        migrations.AddField(
            model_name="reglacampania",
            name="canal",
            field=models.CharField(
                choices=[("EMAIL", "Correo electrónico"), ("SMS", "SMS (fase 2)")],
                default="EMAIL",
                max_length=10,
                verbose_name="canal",
            ),
        ),
        migrations.AddField(
            model_name="reglacampania",
            name="segmento",
            field=models.ForeignKey(
                blank=True,
                help_text="Si se define, solo aplica a clientes del segmento.",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="reglas",
                to="marketing.segmentomarketing",
                verbose_name="segmento",
            ),
        ),
    ]
