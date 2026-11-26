from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0014_suscriptorempresa_consultas_ia"),
    ]

    operations = [
        migrations.CreateModel(
            name="EventoCola",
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
                    "dominio",
                    models.CharField(
                        db_index=True,
                        help_text="Área de negocio: contabilidad, notificaciones, etc.",
                        max_length=64,
                        verbose_name="dominio",
                    ),
                ),
                (
                    "event_type",
                    models.CharField(
                        db_index=True,
                        max_length=128,
                        verbose_name="tipo de evento",
                    ),
                ),
                (
                    "tenant_id",
                    models.PositiveIntegerField(
                        db_index=True,
                        verbose_name="empresa (id)",
                    ),
                ),
                (
                    "correlation_id",
                    models.CharField(max_length=128, verbose_name="id correlación"),
                ),
                (
                    "stream",
                    models.CharField(max_length=255, verbose_name="stream Redis"),
                ),
                (
                    "payload",
                    models.JSONField(
                        blank=True,
                        default=dict,
                        verbose_name="payload mínimo",
                    ),
                ),
                (
                    "origen",
                    models.CharField(
                        blank=True,
                        db_index=True,
                        default="",
                        help_text="Módulo emisor: inventory, cxc, cxp, pos, …",
                        max_length=32,
                        verbose_name="origen",
                    ),
                ),
                (
                    "referencia_id",
                    models.BigIntegerField(
                        blank=True,
                        db_index=True,
                        help_text="Id del agregado origen (ej. documento_id).",
                        null=True,
                        verbose_name="id referencia",
                    ),
                ),
                (
                    "estado",
                    models.PositiveSmallIntegerField(
                        choices=[
                            (0, "Pendiente publicar"),
                            (1, "Publicado en cola"),
                            (2, "Procesando"),
                            (3, "Completado"),
                            (4, "Error"),
                            (5, "Fallo publicación Redis"),
                        ],
                        db_index=True,
                        default=0,
                        verbose_name="estado",
                    ),
                ),
                (
                    "intentos",
                    models.PositiveSmallIntegerField(
                        default=0,
                        verbose_name="intentos consumo",
                    ),
                ),
                (
                    "redis_message_id",
                    models.CharField(
                        blank=True,
                        default="",
                        max_length=64,
                        verbose_name="id mensaje Redis",
                    ),
                ),
                (
                    "ultimo_error",
                    models.TextField(
                        blank=True,
                        default="",
                        verbose_name="último error",
                    ),
                ),
                (
                    "publicado_en",
                    models.DateTimeField(
                        blank=True,
                        null=True,
                        verbose_name="publicado en",
                    ),
                ),
                (
                    "procesado_en",
                    models.DateTimeField(
                        blank=True,
                        null=True,
                        verbose_name="procesado en",
                    ),
                ),
                (
                    "created_at",
                    models.DateTimeField(
                        auto_now_add=True,
                        db_index=True,
                        verbose_name="creado en",
                    ),
                ),
                (
                    "updated_at",
                    models.DateTimeField(
                        auto_now=True,
                        verbose_name="actualizado en",
                    ),
                ),
            ],
            options={
                "verbose_name": "evento de cola",
                "verbose_name_plural": "eventos de cola",
                "db_table": "core_evento_cola",
                "ordering": ("-created_at",),
            },
        ),
        migrations.AddConstraint(
            model_name="eventocola",
            constraint=models.UniqueConstraint(
                fields=("tenant_id", "correlation_id"),
                name="core_evento_cola_tenant_correlation_uniq",
            ),
        ),
        migrations.AddIndex(
            model_name="eventocola",
            index=models.Index(
                fields=["dominio", "estado", "created_at"],
                name="core_evtcola_dom_est_cre_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="eventocola",
            index=models.Index(
                fields=["origen", "referencia_id"],
                name="core_evtcola_orig_ref_idx",
            ),
        ),
    ]
