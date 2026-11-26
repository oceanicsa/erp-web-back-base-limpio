import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("common", "0019_tercero_fechas_especiales_marketing"),
        ("inventory", "0091_documentoitemrelacion_origen_protect"),
    ]

    operations = [
        migrations.CreateModel(
            name="ConfiguracionMarketing",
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
                    "created_at",
                    models.DateTimeField(
                        auto_now_add=True, verbose_name="fecha de creación"
                    ),
                ),
                (
                    "updated_at",
                    models.DateTimeField(
                        auto_now=True, verbose_name="fecha de actualización"
                    ),
                ),
                (
                    "remitente_email",
                    models.EmailField(
                        blank=True,
                        help_text="Debe estar verificado en el proveedor de correo.",
                        max_length=254,
                        verbose_name="correo remitente",
                    ),
                ),
                (
                    "remitente_nombre",
                    models.CharField(
                        blank=True, max_length=100, verbose_name="nombre del remitente"
                    ),
                ),
                (
                    "hora_envio",
                    models.PositiveSmallIntegerField(
                        default=9,
                        help_text="Hora local en la que se despachan las campañas del día.",
                        validators=[
                            django.core.validators.MinValueValidator(0),
                            django.core.validators.MaxValueValidator(23),
                        ],
                        verbose_name="hora de envío",
                    ),
                ),
                (
                    "tope_diario_correos",
                    models.PositiveIntegerField(
                        blank=True,
                        help_text="Freno propio de la empresa. Vacío = solo aplica el tope del plan.",
                        null=True,
                        verbose_name="tope diario de correos",
                    ),
                ),
                (
                    "fecha_especial_activo",
                    models.BooleanField(
                        default=False, verbose_name="fecha especial activa"
                    ),
                ),
                (
                    "te_extranamos_activo",
                    models.BooleanField(
                        default=False, verbose_name="te extrañamos activa"
                    ),
                ),
                (
                    "cupones_visitas_activo",
                    models.BooleanField(
                        default=False, verbose_name="cupones por visitas activos"
                    ),
                ),
                (
                    "texto_legal_baja",
                    models.TextField(
                        blank=True,
                        help_text="Aparece en el pie de todos los correos de campaña.",
                        verbose_name="texto legal de baja",
                    ),
                ),
            ],
            options={
                "verbose_name": "configuración de servicio al cliente",
                "verbose_name_plural": "configuraciones de servicio al cliente",
                "db_table": "mkt_configuracion",
            },
        ),
        migrations.CreateModel(
            name="PlantillaMensajeMarketing",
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
                    "created_at",
                    models.DateTimeField(
                        auto_now_add=True, verbose_name="fecha de creación"
                    ),
                ),
                (
                    "updated_at",
                    models.DateTimeField(
                        auto_now=True, verbose_name="fecha de actualización"
                    ),
                ),
                (
                    "codigo",
                    models.SlugField(max_length=50, unique=True, verbose_name="código"),
                ),
                ("nombre", models.CharField(max_length=150, verbose_name="nombre")),
                (
                    "tipo_campania",
                    models.CharField(
                        choices=[
                            ("FECHA_ESPECIAL", "Fecha especial"),
                            ("INACTIVIDAD", "Te extrañamos"),
                            ("VISITAS", "Cupones por visitas"),
                        ],
                        db_index=True,
                        max_length=20,
                        verbose_name="tipo de campaña",
                    ),
                ),
                ("asunto", models.CharField(max_length=200, verbose_name="asunto")),
                (
                    "cuerpo",
                    models.TextField(
                        help_text=(
                            "Texto del correo. Variables disponibles: {{cliente}}, "
                            "{{empresa}}, {{cupon}}, {{descuento}}, {{vigencia}}, "
                            "{{visitas}}, {{dias_inactividad}}"
                        ),
                        verbose_name="cuerpo",
                    ),
                ),
                ("activa", models.BooleanField(default=True, verbose_name="activa")),
            ],
            options={
                "verbose_name": "plantilla de mensaje",
                "verbose_name_plural": "plantillas de mensaje",
                "db_table": "mkt_plantilla_mensaje",
                "ordering": ["tipo_campania", "nombre"],
            },
        ),
        migrations.CreateModel(
            name="ReglaCampania",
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
                    "created_at",
                    models.DateTimeField(
                        auto_now_add=True, verbose_name="fecha de creación"
                    ),
                ),
                (
                    "updated_at",
                    models.DateTimeField(
                        auto_now=True, verbose_name="fecha de actualización"
                    ),
                ),
                (
                    "nombre",
                    models.CharField(
                        max_length=150, unique=True, verbose_name="nombre"
                    ),
                ),
                (
                    "tipo",
                    models.CharField(
                        choices=[
                            ("FECHA_ESPECIAL", "Fecha especial"),
                            ("INACTIVIDAD", "Te extrañamos"),
                            ("VISITAS", "Cupones por visitas"),
                        ],
                        db_index=True,
                        max_length=20,
                        verbose_name="tipo",
                    ),
                ),
                ("activa", models.BooleanField(default=True, verbose_name="activa")),
                (
                    "tipo_descuento",
                    models.CharField(
                        choices=[
                            ("PORCENTAJE", "Porcentaje"),
                            ("VALOR", "Valor fijo"),
                        ],
                        default="PORCENTAJE",
                        max_length=20,
                        verbose_name="tipo de descuento",
                    ),
                ),
                (
                    "valor_descuento",
                    models.DecimalField(
                        decimal_places=2,
                        max_digits=12,
                        validators=[django.core.validators.MinValueValidator(0)],
                        verbose_name="valor del descuento",
                    ),
                ),
                (
                    "vigencia_cupon_dias",
                    models.PositiveSmallIntegerField(
                        default=7,
                        validators=[django.core.validators.MinValueValidator(1)],
                        verbose_name="vigencia del cupón en días",
                    ),
                ),
                (
                    "dias_inactividad",
                    models.PositiveSmallIntegerField(
                        blank=True,
                        help_text="Solo para campañas de tipo Te extrañamos.",
                        null=True,
                        verbose_name="días de inactividad",
                    ),
                ),
                (
                    "visitas_requeridas",
                    models.PositiveSmallIntegerField(
                        blank=True,
                        help_text="Solo para campañas de tipo Cupones por visitas.",
                        null=True,
                        verbose_name="visitas requeridas",
                    ),
                ),
                (
                    "frecuencia_maxima_dias",
                    models.PositiveSmallIntegerField(
                        default=30,
                        help_text=(
                            "Mínimo de días entre dos envíos de esta campaña al mismo cliente."
                        ),
                        validators=[django.core.validators.MinValueValidator(1)],
                        verbose_name="frecuencia máxima en días",
                    ),
                ),
                (
                    "limite_redenciones_cliente",
                    models.PositiveSmallIntegerField(
                        blank=True,
                        help_text=(
                            "Máximo de cupones de esta campaña que un cliente puede redimir. "
                            "Vacío = sin límite."
                        ),
                        null=True,
                        verbose_name="límite de redenciones por cliente",
                    ),
                ),
                (
                    "plantilla",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="reglas",
                        to="marketing.plantillamensajemarketing",
                        verbose_name="plantilla",
                    ),
                ),
            ],
            options={
                "verbose_name": "regla de campaña",
                "verbose_name_plural": "reglas de campaña",
                "db_table": "mkt_regla_campania",
                "ordering": ["tipo", "nombre"],
            },
        ),
        migrations.CreateModel(
            name="Cupon",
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
                    "created_at",
                    models.DateTimeField(
                        auto_now_add=True, verbose_name="fecha de creación"
                    ),
                ),
                (
                    "updated_at",
                    models.DateTimeField(
                        auto_now=True, verbose_name="fecha de actualización"
                    ),
                ),
                (
                    "codigo",
                    models.CharField(
                        db_index=True, max_length=20, unique=True, verbose_name="código"
                    ),
                ),
                (
                    "tipo_descuento",
                    models.CharField(
                        choices=[
                            ("PORCENTAJE", "Porcentaje"),
                            ("VALOR", "Valor fijo"),
                        ],
                        max_length=20,
                        verbose_name="tipo de descuento",
                    ),
                ),
                (
                    "valor_descuento",
                    models.DecimalField(
                        decimal_places=2,
                        max_digits=12,
                        verbose_name="valor del descuento",
                    ),
                ),
                ("vigencia_desde", models.DateField(verbose_name="vigente desde")),
                ("vigencia_hasta", models.DateField(verbose_name="vigente hasta")),
                (
                    "estado",
                    models.CharField(
                        choices=[
                            ("EMITIDO", "Emitido"),
                            ("REDIMIDO", "Redimido"),
                            ("VENCIDO", "Vencido"),
                            ("ANULADO", "Anulado"),
                        ],
                        db_index=True,
                        default="EMITIDO",
                        max_length=20,
                        verbose_name="estado",
                    ),
                ),
                (
                    "redimido_en",
                    models.DateTimeField(
                        blank=True, null=True, verbose_name="fecha de redención"
                    ),
                ),
                (
                    "documento_redencion",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="cupones_redimidos",
                        to="inventory.documento",
                        verbose_name="documento de redención",
                    ),
                ),
                (
                    "regla",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="cupones",
                        to="marketing.reglacampania",
                        verbose_name="regla",
                    ),
                ),
                (
                    "tercero",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="cupones",
                        to="common.tercero",
                        verbose_name="cliente",
                    ),
                ),
            ],
            options={
                "verbose_name": "cupón",
                "verbose_name_plural": "cupones",
                "db_table": "mkt_cupon",
                "ordering": ["-created_at", "-id"],
            },
        ),
        migrations.CreateModel(
            name="EnvioMarketing",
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
                    "created_at",
                    models.DateTimeField(
                        auto_now_add=True, verbose_name="fecha de creación"
                    ),
                ),
                (
                    "updated_at",
                    models.DateTimeField(
                        auto_now=True, verbose_name="fecha de actualización"
                    ),
                ),
                (
                    "email",
                    models.EmailField(max_length=254, verbose_name="correo destino"),
                ),
                ("asunto", models.CharField(max_length=200, verbose_name="asunto")),
                (
                    "periodo_clave",
                    models.CharField(
                        help_text=(
                            "Identifica el ciclo de la campaña para evitar envíos duplicados."
                        ),
                        max_length=100,
                        verbose_name="clave de periodo",
                    ),
                ),
                (
                    "exito",
                    models.BooleanField(
                        db_index=True, default=False, verbose_name="enviado con éxito"
                    ),
                ),
                (
                    "message_id",
                    models.CharField(
                        blank=True, max_length=255, verbose_name="id del mensaje"
                    ),
                ),
                ("error", models.TextField(blank=True, verbose_name="error")),
                (
                    "cupon",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="envios",
                        to="marketing.cupon",
                        verbose_name="cupón",
                    ),
                ),
                (
                    "regla",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="envios",
                        to="marketing.reglacampania",
                        verbose_name="regla",
                    ),
                ),
                (
                    "tercero",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="envios_marketing",
                        to="common.tercero",
                        verbose_name="cliente",
                    ),
                ),
            ],
            options={
                "verbose_name": "envío de campaña",
                "verbose_name_plural": "envíos de campaña",
                "db_table": "mkt_envio_marketing",
                "ordering": ["-created_at", "-id"],
            },
        ),
        migrations.CreateModel(
            name="OptOutMarketing",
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
                    "created_at",
                    models.DateTimeField(
                        auto_now_add=True, verbose_name="fecha de creación"
                    ),
                ),
                (
                    "updated_at",
                    models.DateTimeField(
                        auto_now=True, verbose_name="fecha de actualización"
                    ),
                ),
                (
                    "email",
                    models.EmailField(
                        db_index=True,
                        max_length=254,
                        unique=True,
                        verbose_name="correo",
                    ),
                ),
                (
                    "motivo",
                    models.CharField(blank=True, max_length=200, verbose_name="motivo"),
                ),
                (
                    "tercero",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="opt_outs_marketing",
                        to="common.tercero",
                        verbose_name="cliente",
                    ),
                ),
            ],
            options={
                "verbose_name": "baja de comunicaciones",
                "verbose_name_plural": "bajas de comunicaciones",
                "db_table": "mkt_opt_out",
                "ordering": ["-created_at", "-id"],
            },
        ),
        migrations.CreateModel(
            name="VisitaCliente",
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
                    "created_at",
                    models.DateTimeField(
                        auto_now_add=True, verbose_name="fecha de creación"
                    ),
                ),
                (
                    "updated_at",
                    models.DateTimeField(
                        auto_now=True, verbose_name="fecha de actualización"
                    ),
                ),
                ("fecha", models.DateField(db_index=True, verbose_name="fecha")),
                (
                    "origen",
                    models.CharField(
                        choices=[
                            ("DOCUMENTO", "Factura o ticket"),
                            ("MANUAL", "Registro manual"),
                        ],
                        default="DOCUMENTO",
                        max_length=20,
                        verbose_name="origen",
                    ),
                ),
                (
                    "consumida_en_cupon",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="visitas_consumidas",
                        to="marketing.cupon",
                        verbose_name="consumida en cupón",
                    ),
                ),
                (
                    "documento",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="visitas_cliente",
                        to="inventory.documento",
                        verbose_name="documento",
                    ),
                ),
                (
                    "tercero",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="visitas",
                        to="common.tercero",
                        verbose_name="cliente",
                    ),
                ),
                (
                    "usuario",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="visitas_registradas",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="usuario",
                    ),
                ),
            ],
            options={
                "verbose_name": "visita de cliente",
                "verbose_name_plural": "visitas de clientes",
                "db_table": "mkt_visita_cliente",
                "ordering": ["-fecha", "-id"],
            },
        ),
        migrations.AddIndex(
            model_name="cupon",
            index=models.Index(
                fields=["tercero", "estado"], name="mkt_cupon_tercero_estado_idx"
            ),
        ),
        migrations.AddIndex(
            model_name="cupon",
            index=models.Index(
                fields=["regla", "estado"], name="mkt_cupon_regla_estado_idx"
            ),
        ),
        migrations.AddIndex(
            model_name="enviomarketing",
            index=models.Index(
                fields=["exito", "created_at"], name="mkt_envio_exito_creado_idx"
            ),
        ),
        migrations.AddConstraint(
            model_name="enviomarketing",
            constraint=models.UniqueConstraint(
                fields=("regla", "tercero", "periodo_clave"),
                name="mkt_envio_unico_por_periodo",
            ),
        ),
        migrations.AddIndex(
            model_name="visitacliente",
            index=models.Index(
                fields=["tercero", "consumida_en_cupon"],
                name="mkt_visita_tercero_cupon_idx",
            ),
        ),
        migrations.AddConstraint(
            model_name="visitacliente",
            constraint=models.UniqueConstraint(
                condition=models.Q(("documento__isnull", False)),
                fields=("documento",),
                name="mkt_visita_documento_unica",
            ),
        ),
    ]
