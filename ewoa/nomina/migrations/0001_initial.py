# Generated manually for D1 nómina tenant (catálogos sync + empleados/contratos)

import uuid

import django.core.validators
import django.db.models.deletion
from decimal import Decimal
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("common", "0018_merge_20260728_0900"),
        ("cxc", "0017_alter_recibocaja_estado_interfaz_contabilidad"),
        ("inventory", "0091_documentoitemrelacion_origen_protect"),
    ]

    operations = [
        migrations.CreateModel(
            name="Cargo",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("descripcion", models.CharField(max_length=300, verbose_name="descripción")),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("uuid", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True)),
            ],
            options={
                "verbose_name": "cargo",
                "verbose_name_plural": "cargos",
                "db_table": "nop_cargo",
                "ordering": ["descripcion"],
            },
        ),
        migrations.CreateModel(
            name="EntidadNomina",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("descripcion", models.CharField(max_length=300, verbose_name="descripción")),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("uuid", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True)),
                ("es_eps", models.BooleanField(default=False, verbose_name="es EPS")),
                ("es_afp", models.BooleanField(default=False, verbose_name="es AFP")),
                ("es_cesantias", models.BooleanField(default=False, verbose_name="es cesantías")),
                ("es_arl", models.BooleanField(default=False, verbose_name="es ARL")),
                ("es_ccf", models.BooleanField(default=False, verbose_name="es CCF")),
                ("codigo_pila", models.CharField(blank=True, default="", max_length=20, verbose_name="código PILA")),
            ],
            options={
                "verbose_name": "entidad nómina",
                "verbose_name_plural": "entidades nómina",
                "db_table": "nop_entidad",
                "ordering": ["descripcion"],
            },
        ),
        migrations.CreateModel(
            name="RetiroMotivo",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("uuid", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True)),
                ("descripcion", models.CharField(max_length=250, unique=True, verbose_name="descripción")),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
            ],
            options={
                "verbose_name": "motivo de retiro",
                "verbose_name_plural": "motivos de retiro",
                "db_table": "nop_retiro_motivo",
                "ordering": ["descripcion"],
            },
        ),
        migrations.CreateModel(
            name="RiesgoArl",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("uuid", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True)),
                ("codigo", models.CharField(max_length=20, unique=True, verbose_name="código")),
                ("descripcion", models.CharField(max_length=250, unique=True, verbose_name="descripción")),
                (
                    "porcentaje",
                    models.DecimalField(
                        decimal_places=4,
                        max_digits=8,
                        validators=[django.core.validators.MinValueValidator(0)],
                        verbose_name="porcentaje",
                    ),
                ),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
            ],
            options={
                "verbose_name": "riesgo ARL",
                "verbose_name_plural": "riesgos ARL",
                "db_table": "nop_riesgo_arl",
                "ordering": ["codigo"],
            },
        ),
        migrations.CreateModel(
            name="SubTipoCotizante",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("uuid", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True)),
                ("codigo", models.CharField(max_length=2, unique=True, verbose_name="código")),
                ("descripcion", models.CharField(max_length=250, unique=True, verbose_name="descripción")),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
            ],
            options={
                "verbose_name": "subtipo cotizante",
                "verbose_name_plural": "subtipos cotizante",
                "db_table": "nop_sub_tipo_cotizante",
                "ordering": ["codigo"],
            },
        ),
        migrations.CreateModel(
            name="TipoContrato",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("descripcion", models.CharField(max_length=300, verbose_name="descripción")),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("uuid", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True)),
                (
                    "tipo_duracion",
                    models.PositiveSmallIntegerField(
                        choices=[
                            (0, "No definido"),
                            (1, "Fijo"),
                            (2, "Indefinido"),
                            (3, "Obra o labor"),
                            (4, "Ocasional"),
                            (5, "Aprendizaje"),
                            (6, "Práctica / Pasantía"),
                        ],
                        default=0,
                        verbose_name="tipo de duración",
                    ),
                ),
            ],
            options={
                "verbose_name": "tipo de contrato",
                "verbose_name_plural": "tipos de contrato",
                "db_table": "nop_tipo_contrato",
                "ordering": ["descripcion"],
            },
        ),
        migrations.CreateModel(
            name="TipoCotizante",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("uuid", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True)),
                ("codigo", models.CharField(max_length=2, unique=True, verbose_name="código")),
                ("descripcion", models.CharField(max_length=250, unique=True, verbose_name="descripción")),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
            ],
            options={
                "verbose_name": "tipo cotizante",
                "verbose_name_plural": "tipos cotizante",
                "db_table": "nop_tipo_cotizante",
                "ordering": ["codigo"],
            },
        ),
        migrations.CreateModel(
            name="TipoNomina",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("descripcion", models.CharField(max_length=300, verbose_name="descripción")),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("uuid", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True)),
                (
                    "numero_periodos_mes",
                    models.PositiveSmallIntegerField(
                        help_text="1=mensual, 2=quincenal, 3=catorcenal, 4=semanal",
                        validators=[django.core.validators.MinValueValidator(1)],
                        verbose_name="número de períodos por mes",
                    ),
                ),
            ],
            options={
                "verbose_name": "tipo de nómina",
                "verbose_name_plural": "tipos de nómina",
                "db_table": "nop_tipo_nomina",
                "ordering": ["descripcion"],
            },
        ),
        migrations.CreateModel(
            name="ValorLey",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("uuid", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "codigo",
                    models.CharField(
                        choices=[
                            ("SMLV", "Salario mínimo legal vigente"),
                            ("UVT", "Unidad de valor tributario (nómina)"),
                            ("PCT_SALUD_EMPLEADO", "% Salud empleado"),
                            ("PCT_SALUD_EMPLEADOR", "% Salud empleador"),
                            ("PCT_PENSION_EMPLEADO", "% Pensión empleado"),
                            ("PCT_PENSION_EMPLEADOR", "% Pensión empleador"),
                            ("AUXILIO_TRANSPORTE", "Auxilio de transporte"),
                            ("RECARGO_HE_DIURNA", "Recargo HE diurna"),
                            ("RECARGO_HE_NOCTURNA", "Recargo HE nocturna"),
                            ("RECARGO_DOMINICAL", "Recargo dominical / festivo"),
                            ("TOPE_IBC_MIN_SMMLV", "Tope IBC mínimo (SMMLV)"),
                            ("TOPE_IBC_MAX_SMMLV", "Tope IBC máximo (SMMLV)"),
                        ],
                        db_index=True,
                        max_length=40,
                        verbose_name="código",
                    ),
                ),
                (
                    "anio",
                    models.PositiveSmallIntegerField(
                        db_index=True,
                        validators=[
                            django.core.validators.MinValueValidator(1990),
                            django.core.validators.MaxValueValidator(2100),
                        ],
                        verbose_name="año",
                    ),
                ),
                (
                    "valor",
                    models.DecimalField(
                        decimal_places=6,
                        max_digits=20,
                        validators=[django.core.validators.MinValueValidator(Decimal("0"))],
                        verbose_name="valor",
                    ),
                ),
                ("vigencia_desde", models.DateField(blank=True, null=True, verbose_name="vigencia desde")),
                ("vigencia_hasta", models.DateField(blank=True, null=True, verbose_name="vigencia hasta")),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                ("observaciones", models.CharField(blank=True, default="", max_length=300, verbose_name="observaciones")),
            ],
            options={
                "verbose_name": "valor de ley",
                "verbose_name_plural": "valores de ley",
                "db_table": "nop_valor_ley",
                "ordering": ["-anio", "codigo"],
            },
        ),
        migrations.AddConstraint(
            model_name="valorley",
            constraint=models.UniqueConstraint(fields=("codigo", "anio"), name="nop_valor_ley_codigo_anio_uniq"),
        ),
        migrations.CreateModel(
            name="Empleado",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "identificacion",
                    models.CharField(db_index=True, max_length=20, unique=True, verbose_name="identificación"),
                ),
                ("nombre1", models.CharField(max_length=30, verbose_name="primer nombre")),
                ("nombre2", models.CharField(blank=True, default="", max_length=30, verbose_name="segundo nombre")),
                ("apellido1", models.CharField(max_length=30, verbose_name="primer apellido")),
                ("apellido2", models.CharField(blank=True, default="", max_length=30, verbose_name="segundo apellido")),
                (
                    "nombre_completo",
                    models.CharField(blank=True, default="", max_length=120, verbose_name="nombre completo"),
                ),
                ("email", models.EmailField(blank=True, default="", max_length=200, verbose_name="email")),
                ("telefono", models.CharField(blank=True, default="", max_length=50, verbose_name="teléfono")),
                ("direccion", models.CharField(blank=True, default="", max_length=150, verbose_name="dirección")),
                ("fecha_nacimiento", models.DateField(blank=True, null=True, verbose_name="fecha de nacimiento")),
                (
                    "fecha_expedicion_documento",
                    models.DateField(blank=True, null=True, verbose_name="fecha de expedición del documento"),
                ),
                (
                    "sexo",
                    models.CharField(
                        blank=True,
                        choices=[
                            ("M", "Masculino"),
                            ("F", "Femenino"),
                            ("X", "Prefiere no decir"),
                            ("NB", "No binario"),
                            ("T", "Transgénero"),
                        ],
                        default="",
                        max_length=2,
                        verbose_name="sexo",
                    ),
                ),
                (
                    "grupo_sanguineo",
                    models.CharField(
                        blank=True,
                        choices=[("A", "A"), ("B", "B"), ("AB", "AB"), ("O", "O")],
                        default="",
                        max_length=2,
                        verbose_name="grupo sanguíneo",
                    ),
                ),
                (
                    "rh",
                    models.CharField(
                        blank=True,
                        choices=[("+", "+"), ("-", "-")],
                        default="",
                        max_length=1,
                        verbose_name="RH",
                    ),
                ),
                (
                    "estado_civil",
                    models.CharField(
                        blank=True,
                        choices=[
                            ("S", "Soltero(a)"),
                            ("C", "Casado(a)"),
                            ("U", "Unión libre"),
                            ("P", "Divorciado/Separado(a)"),
                            ("V", "Viudo(a)"),
                        ],
                        default="",
                        max_length=1,
                        verbose_name="estado civil",
                    ),
                ),
                ("observaciones", models.TextField(blank=True, default="", verbose_name="observaciones")),
                (
                    "tipo_identificacion",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="empleados_nomina",
                        to="common.tipodeidentificacion",
                        verbose_name="tipo de identificación",
                    ),
                ),
                (
                    "ciudad_residencia",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="empleados_residencia",
                        to="common.ciudad",
                        verbose_name="ciudad de residencia",
                    ),
                ),
                (
                    "ciudad_nacimiento",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="empleados_nacimiento",
                        to="common.ciudad",
                        verbose_name="ciudad de nacimiento",
                    ),
                ),
                (
                    "ciudad_expedicion_documento",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="empleados_expedicion_documento",
                        to="common.ciudad",
                        verbose_name="ciudad de expedición del documento",
                    ),
                ),
                (
                    "tercero",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="empleados_nomina",
                        to="common.tercero",
                        verbose_name="tercero",
                    ),
                ),
            ],
            options={
                "verbose_name": "empleado",
                "verbose_name_plural": "empleados",
                "db_table": "nop_empleado",
                "ordering": ["apellido1", "nombre1"],
            },
        ),
        migrations.CreateModel(
            name="ContratoEmpleado",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "numero_contrato",
                    models.CharField(db_index=True, max_length=20, unique=True, verbose_name="número de contrato"),
                ),
                ("fecha_ingreso", models.DateField(verbose_name="fecha de ingreso")),
                ("fecha_vencimiento", models.DateField(blank=True, null=True, verbose_name="fecha de vencimiento")),
                ("fecha_retiro", models.DateField(blank=True, null=True, verbose_name="fecha de retiro")),
                (
                    "tipo_salario",
                    models.CharField(
                        choices=[("Fijo", "Fijo"), ("Variable", "Variable"), ("Integral", "Integral")],
                        max_length=12,
                        verbose_name="tipo de salario",
                    ),
                ),
                (
                    "salario_basico",
                    models.DecimalField(
                        decimal_places=2,
                        max_digits=18,
                        validators=[django.core.validators.MinValueValidator(0)],
                        verbose_name="salario básico",
                    ),
                ),
                ("posee_salario_minimo", models.BooleanField(default=False, verbose_name="posee salario mínimo")),
                ("modalidad_remoto", models.BooleanField(default=False, verbose_name="modalidad remoto")),
                ("cuenta_bancaria", models.CharField(blank=True, default="", max_length=20, verbose_name="cuenta bancaria")),
                (
                    "tipo_cuenta",
                    models.CharField(
                        blank=True,
                        choices=[("A", "Ahorros"), ("C", "Corriente")],
                        default="",
                        max_length=1,
                        verbose_name="tipo de cuenta",
                    ),
                ),
                ("sabado_habil", models.BooleanField(default=False, verbose_name="sábado hábil")),
                (
                    "estado_contrato",
                    models.CharField(
                        choices=[
                            ("Activo", "Activo"),
                            ("Retirado", "Retirado"),
                            ("Suspendido", "Suspendido"),
                        ],
                        db_index=True,
                        default="Activo",
                        max_length=12,
                        verbose_name="estado del contrato",
                    ),
                ),
                ("observaciones", models.TextField(blank=True, default="", verbose_name="observaciones")),
                (
                    "empleado",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="contratos",
                        to="nomina.empleado",
                        verbose_name="empleado",
                    ),
                ),
                (
                    "tipo_nomina",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="contratos",
                        to="nomina.tiponomina",
                        verbose_name="tipo de nómina",
                    ),
                ),
                (
                    "tipo_contrato",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="contratos",
                        to="nomina.tipocontrato",
                        verbose_name="tipo de contrato",
                    ),
                ),
                (
                    "tipo_cotizante",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="contratos",
                        to="nomina.tipocotizante",
                        verbose_name="tipo cotizante",
                    ),
                ),
                (
                    "sub_tipo_cotizante",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="contratos",
                        to="nomina.subtipocotizante",
                        verbose_name="subtipo cotizante",
                    ),
                ),
                (
                    "centro_costo",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="contratos_nomina",
                        to="common.centrodecosto",
                        verbose_name="centro de costo",
                    ),
                ),
                (
                    "ciudad_laboral",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="contratos_laborales",
                        to="common.ciudad",
                        verbose_name="ciudad laboral",
                    ),
                ),
                (
                    "banco",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="contratos_nomina",
                        to="cxc.bancocaja",
                        verbose_name="banco",
                    ),
                ),
                (
                    "medio_pago",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="contratos_nomina",
                        to="inventory.mediopagodian",
                        verbose_name="medio de pago DIAN",
                    ),
                ),
                (
                    "entidad_eps",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="contratos_eps",
                        to="nomina.entidadnomina",
                        verbose_name="EPS",
                    ),
                ),
                (
                    "entidad_afp",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="contratos_afp",
                        to="nomina.entidadnomina",
                        verbose_name="AFP",
                    ),
                ),
                (
                    "entidad_cesantia",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="contratos_cesantia",
                        to="nomina.entidadnomina",
                        verbose_name="fondo de cesantías",
                    ),
                ),
                (
                    "entidad_ccf",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="contratos_ccf",
                        to="nomina.entidadnomina",
                        verbose_name="caja de compensación",
                    ),
                ),
                (
                    "riesgo_arl",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="contratos",
                        to="nomina.riesgoarl",
                        verbose_name="riesgo ARL",
                    ),
                ),
                (
                    "cargo",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="contratos",
                        to="nomina.cargo",
                        verbose_name="cargo",
                    ),
                ),
                (
                    "retiro_motivo",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="contratos",
                        to="nomina.retiromotivo",
                        verbose_name="motivo de retiro",
                    ),
                ),
            ],
            options={
                "verbose_name": "contrato de empleado",
                "verbose_name_plural": "contratos de empleado",
                "db_table": "nop_contrato_empleado",
                "ordering": ["-fecha_ingreso", "-id"],
            },
        ),
        migrations.CreateModel(
            name="SueldoEmpleado",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("fecha", models.DateField(verbose_name="fecha")),
                (
                    "basico",
                    models.DecimalField(
                        decimal_places=2,
                        max_digits=18,
                        validators=[django.core.validators.MinValueValidator(0)],
                        verbose_name="básico",
                    ),
                ),
                (
                    "contrato",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="sueldos",
                        to="nomina.contratoempleado",
                        verbose_name="contrato",
                    ),
                ),
            ],
            options={
                "verbose_name": "sueldo de empleado",
                "verbose_name_plural": "sueldos de empleado",
                "db_table": "nop_sueldo_empleado",
                "ordering": ["-fecha", "-id"],
            },
        ),
        migrations.AddConstraint(
            model_name="contratoempleado",
            constraint=models.UniqueConstraint(
                condition=models.Q(("estado_contrato", "Activo")),
                fields=("empleado",),
                name="nop_contrato_un_activo_por_empleado",
            ),
        ),
    ]
