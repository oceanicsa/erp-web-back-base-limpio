import logging
from datetime import date
from typing import List

from cryptography.fernet import Fernet
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.common.models.actividad_economica import ActividadEconomica
from ewoa.common.models.pais import Ciudad
from ewoa.common.models.regimen import Regimen
from ewoa.core.models.configuracion_general import (
    ConfiguracionGeneral,
    ConfiguracionGeneralOpciones,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.core.utils.suscriptor_utils import (
    obtener_datos_empresa,
    obtener_datos_suscriptor,
)
from ewoa.core.utils.validators import validar_identificacion
from ewoa.utils.subdomain_service import SubdomainService
from ewoa.utils.subdomain_utils import limpiar_nombre_subdominio

from .mixins import CampoDescripcionTipoImportar, ModeloImportableExportable

logger = logging.getLogger(__name__)


LBL_ACTIVIDAD = "Actividad Económica"
LBL_BODEGAS = "Bodegas Contratadas"
LBL_CODIGO_POSTAL = "Código Postal"
LBL_DIRECCION = "Dirección"
LBL_EMPLEADOS = "Empleados Contratados"
LBL_EMPRESAS = "Empresas Contratadas"
LBL_FACTURA_MENSUAL = "Factura Mensual"
LBL_FECHA_REGISTRO = "Fecha Registro"
LBL_IDENTIFICACION = "Identificación"
LBL_ID_SUSCRIPTOR = "Identificación Suscriptor"
LBL_RAZON_SOCIAL = "Razón Social"
LBL_TELEFONO = "Teléfono"
LBL_TELEFONO_MIN = "teléfono"
LBL_USUARIOS = "Usuarios Contratados"
LLAVE_SUSCRIPTOR_ID = "suscriptor.identificacion"


def obtener_config_texto(opcion: str) -> str:
    valor = (
        ConfiguracionGeneral.objects.filter(configuracion=opcion)
        .values_list("valor_texto", flat=True)
        .first()
    )

    if valor is None:
        raise ValidationError(
            {
                opcion: (
                    f"No se encontró el valor para {opcion} "
                    "en la configuración general"
                )
            }
        )
    return valor


class TipoPersonaEmpresaChoices(models.TextChoices):
    """
    Naturaleza de la empresa suscriptora (registro / retenciones).
    """

    NATURAL = "natural", _("Persona natural")
    JURIDICA = "juridica", _("Persona jurídica")


class EstadoSuscriptorChoices(models.IntegerChoices):
    ACTIVO = 0, "Activo"
    SUSPENDIDO = 1, "Suspendido"
    CANCELADO = 2, "Cancelado"
    VENCIDO = 3, "Vencido"


@auditlog.register()
class Suscriptor(ModeloImportableExportable):

    subdominio = models.CharField(
        _("subdominio"), max_length=250, unique=True, null=False
    )
    bd_host = models.CharField(
        _("host de la base de datos"), max_length=200, null=False
    )
    bd_schema = models.CharField(
        _("esquema de la base de datos"), max_length=200, null=False
    )
    bd_password_user = models.CharField(
        _("contraseña de la base de datos"), max_length=250, null=False
    )
    bd_port = models.CharField(
        _("puerto de la base de datos"), max_length=10, null=False
    )
    bd_user_name = models.CharField(
        _("usuario de la base de datos"), max_length=250, null=False
    )
    identificacion = models.CharField(
        _("identificación"),
        max_length=50,
        null=False,
        unique=True,
        validators=[validar_identificacion],
    )
    nombre = models.CharField(_("nombre"), max_length=250, null=False)
    telefono = models.CharField(
        _(LBL_TELEFONO_MIN), max_length=100, null=True, blank=True
    )
    email = models.EmailField(_("email"), max_length=100, unique=True, null=False)
    direccion = models.CharField(_("dirección"), max_length=200, null=True, blank=True)
    ciudad = models.ForeignKey(
        to=Ciudad,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
    )
    codigo_postal = models.CharField(
        _("código postal"), max_length=20, null=True, blank=True
    )
    regimen = models.ForeignKey(
        to=Regimen,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
    )
    actividad_economica = models.ForeignKey(
        to=ActividadEconomica,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
    )
    fecha_registro = models.DateTimeField(
        _("fecha de registro"), null=True, blank=True, default=timezone.now
    )
    estado = models.IntegerField(
        _("estado"),
        default=EstadoSuscriptorChoices.ACTIVO,
        choices=EstadoSuscriptorChoices.choices,
    )
    demo_activo = models.BooleanField(_("demo activo"), default=False)
    demo_fecha_inicio = models.DateField(
        _("demo fecha inicio"), null=True, blank=True, default=timezone.now
    )
    demo_fecha_fin = models.DateField(_("demo fecha fin"), null=True, blank=True)

    class Meta:
        app_label = "core"
        verbose_name = _("suscriptor")
        verbose_name_plural = _("suscriptores")

    class MetaForm:
        fields = {
            "identificacion": {
                "posicion": 1,
                "tooltip": LBL_IDENTIFICACION,
                "row": 1,
                "cols": 6,
            },
            "nombre": {
                "posicion": 2,
                "tooltip": "Nombre",
                "row": 1,
                "cols": 6,
            },
            "email": {
                "posicion": 3,
                "tooltip": "Email",
            },
            "telefono": {
                "posicion": 4,
                "tooltip": LBL_TELEFONO,
                "row": 2,
                "cols": 6,
            },
            "direccion": {
                "posicion": 5,
                "tooltip": LBL_DIRECCION,
                "row": 2,
                "cols": 6,
            },
            "ciudad": {
                "posicion": 6,
                "tooltip": "Ciudad",
                "row": 3,
                "cols": 6,
                "foreign_key_service": "ciudad",
                "incluir_choices": False,
            },
            "codigo_postal": {
                "posicion": 7,
                "tooltip": LBL_CODIGO_POSTAL,
                "row": 3,
                "cols": 6,
            },
            "regimen": {
                "posicion": 8,
                "tooltip": "Regimen",
                "row": 4,
                "cols": 6,
                "incluir_choices": True,
            },
            "actividad_economica": {
                "posicion": 9,
                "tooltip": LBL_ACTIVIDAD,
                "row": 4,
                "cols": 6,
                "incluir_choices": True,
            },
        }

    def __str__(self) -> str:
        return f"{self.identificacion} - {self.nombre}"

    @property
    def display_name(self) -> str:
        return str(self)

    def _obtener_credenciales_admin_para_correo(self):
        """Credenciales de administrador desde el entorno.

        Misma fuente que DatabaseService.
        """
        import os

        return {
            "username": os.environ.get("ADMIN_USERNAME", "adminOceanic"),
            "email": os.environ.get("ADMIN_EMAIL", "admin@empresa.com"),
            "password": os.environ.get("ADMIN_PASSWORD", "ocsxxi"),
        }

    def save(self, *args, **kwargs):
        self.identificacion = self.identificacion.upper()

        # Guardar si es una nueva instancia
        is_new = self._state.adding

        if is_new:
            fernet = Fernet(settings.FERNET_KEY)
            self.subdominio = self.identificacion
            self.bd_host = obtener_config_texto(
                ConfiguracionGeneralOpciones.DBHost.value
            )
            self.bd_schema = f"s{self.identificacion}{date.today().strftime('%Y%m%d')}"
            self.bd_user_name = f"s{self.identificacion}_user"
            password = (
                f"Pass{self.identificacion}{self.nombre[:5]}"
                f"{timezone.now().strftime('%Y%m%d%H%M%S')}"
            )
            self.bd_password_user = fernet.encrypt(password.encode()).decode()
            self.bd_port = obtener_config_texto(
                ConfiguracionGeneralOpciones.DBPort.value
            )

        super().save(*args, **kwargs)

        # Crear subdominio en AWS Route53 después de guardar
        if is_new:
            self._crear_subdominio_aws()

    def _crear_subdominio_aws(self):
        """
        Crea el subdominio en AWS Route53 automáticamente usando SubdomainService.
        """
        try:
            # Limpiar el nombre del subdominio usando la función compartida
            clean_subdomain = limpiar_nombre_subdominio(self.subdominio)

            # Crear el subdominio usando el servicio SubdomainService
            service = SubdomainService()
            result = service.crear_subdominio(
                subdominio=clean_subdomain,
                ip_destino=getattr(settings, "DEFAULT_IP_DESTINO", ""),
                ttl=300,
            )

            if result["success"]:
                logger.info(
                    "Subdominio creado exitosamente para suscriptor %s: %s.%s → %s",
                    self.identificacion,
                    clean_subdomain,
                    getattr(settings, "DOMAIN_NAME", ""),
                    getattr(settings, "DEFAULT_IP_DESTINO", ""),
                )
                if "change_id" in result:
                    logger.info("Change ID: %s", result["change_id"])
            else:
                logger.error(
                    "Error creando subdominio para suscriptor %s: %s",
                    self.identificacion,
                    result["message"],
                )

        except Exception as e:  # pylint: disable=broad-exception-caught
            logger.error(
                "Error creando subdominio para suscriptor %s: %s",
                self.identificacion,
                e,
            )
            # No lanzar la excepción para que el suscriptor se cree igual

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="identificacion", titulo=LBL_IDENTIFICACION, ancho_porcentaje=20
            ),
            ExportarColumnaProp(llave="nombre", titulo="Nombre", ancho_porcentaje=20),
            ExportarColumnaProp(llave="email", titulo="Email", ancho_porcentaje=20),
            ExportarColumnaProp(
                llave="telefono", titulo=LBL_TELEFONO, ancho_porcentaje=20
            ),
            ExportarColumnaProp(
                llave="direccion", titulo=LBL_DIRECCION, ancho_porcentaje=20
            ),
            ExportarColumnaProp(
                llave="ciudad.descripcion", titulo="Ciudad", ancho_porcentaje=20
            ),
            ExportarColumnaProp(
                llave="codigo_postal", titulo=LBL_CODIGO_POSTAL, ancho_porcentaje=20
            ),
            ExportarColumnaProp(
                llave="regimen.descripcion", titulo="Regimen", ancho_porcentaje=20
            ),
            ExportarColumnaProp(
                llave="actividad_economica.descripcion",
                titulo=LBL_ACTIVIDAD,
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(
                llave="fecha_registro", titulo=LBL_FECHA_REGISTRO, ancho_porcentaje=20
            ),
            ExportarColumnaProp(llave="estado", titulo="Estado", ancho_porcentaje=20),
            ExportarColumnaProp(
                llave="demo_activo", titulo="Demo Activo", ancho_porcentaje=20
            ),
            ExportarColumnaProp(
                llave="demo_fecha_inicio",
                titulo="Demo Fecha Inicio",
                ancho_porcentaje=20,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="identificacion", titulo=LBL_IDENTIFICACION, tipo=str
            ),
            CampoDescripcionTipoImportar(llave="nombre", titulo="Nombre", tipo=str),
            CampoDescripcionTipoImportar(llave="email", titulo="Email", tipo=str),
            CampoDescripcionTipoImportar(
                llave="telefono", titulo=LBL_TELEFONO, tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="direccion", titulo=LBL_DIRECCION, tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="ciudad_codigo", titulo="Ciudad", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="codigo_postal", titulo=LBL_CODIGO_POSTAL, tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="regimen_descripcion", titulo="Regimen", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="actividad_economica_codigo",
                titulo=LBL_ACTIVIDAD,
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="fecha_registro", titulo=LBL_FECHA_REGISTRO, tipo=date
            ),
            CampoDescripcionTipoImportar(llave="estado", titulo="Estado", tipo=bool),
            CampoDescripcionTipoImportar(
                llave="demo_activo", titulo="Demo Activo", tipo=bool
            ),
            CampoDescripcionTipoImportar(
                llave="demo_fecha_inicio", titulo="Demo Fecha Inicio", tipo=date
            ),
            CampoDescripcionTipoImportar(
                llave="demo_fecha_fin", titulo="Demo Fecha Fin", tipo=date
            ),
        ]

    def validar_suscriptor_activo(self):
        if self.estado != EstadoSuscriptorChoices.ACTIVO:
            raise ValidationError(f"El suscriptor {self.nombre} está inactivo")

    def fusionar_empresas_en(self, suscriptor_destino):
        """
        Transfiere las empresas activas a otro suscriptor y elimina este.
        """
        if self.id == suscriptor_destino.id:
            raise ValidationError(
                "El suscriptor origen y destino no pueden ser el mismo"
            )
        self.validar_suscriptor_activo()
        suscriptor_destino.validar_suscriptor_activo()

        empresas_origen = self.empresas.all()
        if not empresas_origen.exists():
            raise ValidationError(
                "El suscriptor origen no tiene empresas activas para fusionar"
            )

        for empresa in empresas_origen:
            datos_empresa = obtener_datos_empresa(empresa, suscriptor_destino)
            empresa.delete()
            SuscriptorEmpresa.objects.create(**datos_empresa)

        self.delete()


@auditlog.register()
class SuscriptorEmpresa(ModeloImportableExportable):

    suscriptor = models.ForeignKey(
        to=Suscriptor, on_delete=models.CASCADE, null=False, related_name="empresas"
    )
    es_empresa_principal = models.BooleanField(_("es empresa principal"), default=False)
    nit = models.CharField(
        _("nit"),
        max_length=12,
        null=False,
        validators=[validar_identificacion],
        unique=True,
    )
    razon_social = models.CharField(
        _("razón social"),
        max_length=250,
        null=False,
    )
    tipo_persona = models.CharField(
        _("tipo de persona"),
        max_length=16,
        choices=TipoPersonaEmpresaChoices.choices,
        default=TipoPersonaEmpresaChoices.NATURAL,
        db_index=True,
        help_text=_(
            "Natural o jurídica según el registro. Usado en retenciones y DIAN."
        ),
    )
    es_agente_retenedor = models.BooleanField(
        _("es agente retenedor"),
        default=True,
        help_text=_(
            "Si la empresa practica retención en la fuente en compras (FC/Doc soporte)."
        ),
    )
    es_exenta_retencion = models.BooleanField(
        _("exenta de retención"),
        default=False,
        help_text=_(
            "Si es True, en ventas (FV) no se calcula retención automática "
            "(no le practican)."
        ),
    )
    practicar_retencion_regimen_simple = models.BooleanField(
        _("practicar retención a régimen simple"),
        default=False,
        help_text=_(
            "Si es False (default), no se retiene a terceros O-47 / régimen simple."
        ),
    )
    telefono = models.CharField(
        _(LBL_TELEFONO_MIN),
        max_length=100,
        null=True,
        blank=True,
    )
    email = models.EmailField(
        _("email"),
        max_length=100,
        null=False,
    )
    direccion = models.CharField(
        _("dirección"),
        max_length=200,
        null=True,
        blank=True,
    )
    ciudad = models.ForeignKey(
        to=Ciudad,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
    )
    regimen = models.ForeignKey(
        to=Regimen,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
    )
    actividad_economica = models.ForeignKey(
        to=ActividadEconomica,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    activo = models.BooleanField(_("activo"), default=True)
    bd_host = models.CharField(
        _("host de la base de datos"), max_length=200, null=False
    )
    bd_schema = models.CharField(
        _("esquema de la base de datos"), max_length=200, null=False
    )
    bd_port = models.CharField(
        _("puerto de la base de datos"), max_length=10, null=False
    )
    fecha_registro = models.DateTimeField(
        _("fecha de registro"), null=True, blank=True, default=timezone.now
    )
    ia_consultas_activo = models.BooleanField(
        _("consultas IA activas"),
        default=False,
        help_text=_("Habilita OceanicIA para la empresa."),
    )
    ia_limite_consultas_mensual = models.PositiveIntegerField(
        _("límite consultas IA por periodo"),
        null=True,
        blank=True,
        help_text=_("Máximo de consultas IA ejecutables en el periodo de vigencia."),
    )
    ia_consultas_vigencia_hasta = models.DateField(
        _("vigencia consultas IA hasta"),
        null=True,
        blank=True,
        help_text=_("Fecha fin del periodo de cupo de consultas IA."),
    )
    correo_fc_buzon_activo = models.BooleanField(
        _("buzón correo FC activo"),
        default=False,
        db_index=True,
        help_text=_(
            "Espejo de catálogo (core_suscriptorempresa). Índice para cron; "
            "se actualiza al activar el buzón en inventory del tenant."
        ),
    )
    agenda_recordatorios_cron_activo = models.BooleanField(
        _("recordatorios agenda cron activo"),
        default=False,
        db_index=True,
        help_text=_(
            "Espejo de catálogo (core_suscriptorempresa). "
            "Cron enviar_recordatorios_agenda."
        ),
    )
    integraciones_conexiones_programadas_activo = models.BooleanField(
        _("conexiones integraciones programadas activas"),
        default=False,
        db_index=True,
        help_text=_(
            "Índice catálogo: job pull/envío programado solo revisa empresas "
            "con este flag (se sincroniza desde integraciones en el tenant)."
        ),
    )

    class Meta:
        app_label = "core"
        verbose_name = _("suscriptor empresa")
        verbose_name_plural = _("suscriptores empresas")
        unique_together = ("suscriptor", "nit")

    class MetaForm:
        fields = {
            "nit": {
                "posicion": 1,
                "tooltip": "NIT",
                "row": 1,
                "cols": 6,
            },
            "razon_social": {
                "posicion": 2,
                "tooltip": LBL_RAZON_SOCIAL,
                "row": 1,
                "cols": 6,
            },
            "tipo_persona": {
                "posicion": 3,
                "tooltip": "Tipo de persona (natural / jurídica)",
                "row": 2,
                "cols": 6,
                "incluir_choices": True,
            },
            "telefono": {
                "posicion": 4,
                "tooltip": LBL_TELEFONO,
                "row": 2,
                "cols": 6,
            },
            "email": {
                "posicion": 5,
                "tooltip": "Email",
                "row": 3,
                "cols": 6,
            },
            "direccion": {
                "posicion": 6,
                "tooltip": LBL_DIRECCION,
                "row": 3,
                "cols": 6,
            },
            "ciudad": {
                "posicion": 7,
                "tooltip": "Ciudad",
                "row": 4,
                "cols": 6,
                "foreign_key_service": "ciudad",
                "incluir_choices": False,
            },
            "regimen": {
                "posicion": 8,
                "tooltip": "Regimen",
                "row": 4,
                "cols": 6,
                "incluir_choices": True,
            },
            "actividad_economica": {
                "posicion": 9,
                "tooltip": LBL_ACTIVIDAD,
                "row": 5,
                "cols": 6,
                "incluir_choices": True,
            },
            "suscriptor": {
                "posicion": 10,
                "tooltip": "Suscriptor",
                "row": 5,
                "cols": 6,
                "foreign_key_service": "suscriptor",
                "incluir_choices": False,
            },
            "ia_consultas_activo": {
                "posicion": 11,
                "tooltip": "Consultas IA activas",
                "row": 6,
                "cols": 4,
            },
            "ia_limite_consultas_mensual": {
                "posicion": 12,
                "tooltip": "Límite consultas IA por periodo",
                "row": 6,
                "cols": 4,
            },
            "ia_consultas_vigencia_hasta": {
                "posicion": 13,
                "tooltip": "Vigencia consultas IA hasta",
                "row": 6,
                "cols": 4,
            },
        }

    def __str__(self) -> str:
        return f"{self.nit} - {self.suscriptor.nombre}"

    @property
    def display_name(self) -> str:
        return str(self)

    def _enviar_correo_bienvenida_empresa(self, credenciales_admin=None):
        # El envío real del correo de bienvenida aún no está en este modelo.
        return None

    def _asignar_datos_conexion_bd(self) -> None:
        self.bd_host = obtener_config_texto(ConfiguracionGeneralOpciones.DBHost.value)
        self.bd_port = obtener_config_texto(ConfiguracionGeneralOpciones.DBPort.value)
        self.bd_schema = "s" + self.nit + date.today().strftime("%Y%m%d")

    def save(self, *args, **kwargs):
        self.nit = self.nit.upper()

        # Solo al crear: bd_schema es el nombre real de la base de datos y lleva
        # la fecha de creación, así que recalcularlo en cada save apuntaría una
        # empresa existente a una base de datos inexistente.
        if self._state.adding:
            self._asignar_datos_conexion_bd()
            es_empresa_principal_cambiando = self.es_empresa_principal
        else:
            empresa_actual = SuscriptorEmpresa.objects.get(id=self.id)
            es_empresa_principal_cambiando = (
                empresa_actual.es_empresa_principal != self.es_empresa_principal
            )

        if (
            es_empresa_principal_cambiando
            and self.es_empresa_principal
            and not self.activo
        ):
            raise ValidationError(
                "No se puede marcar como principal una empresa inactiva. "
                "La empresa principal debe estar activa."
            )

        self._manejar_empresa_principal_activa()

        super().save(*args, **kwargs)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave=LLAVE_SUSCRIPTOR_ID,
                titulo=LBL_ID_SUSCRIPTOR,
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(llave="nit", titulo="NIT", ancho_porcentaje=20),
            ExportarColumnaProp(
                llave="razon_social", titulo=LBL_RAZON_SOCIAL, ancho_porcentaje=20
            ),
            ExportarColumnaProp(
                llave="telefono", titulo=LBL_TELEFONO, ancho_porcentaje=20
            ),
            ExportarColumnaProp(llave="email", titulo="Email", ancho_porcentaje=20),
            ExportarColumnaProp(
                llave="direccion", titulo=LBL_DIRECCION, ancho_porcentaje=20
            ),
            ExportarColumnaProp(
                llave="ciudad.descripcion", titulo="Ciudad", ancho_porcentaje=20
            ),
            ExportarColumnaProp(
                llave="regimen.descripcion", titulo="Regimen", ancho_porcentaje=20
            ),
            ExportarColumnaProp(
                llave="actividad_economica.descripcion",
                titulo=LBL_ACTIVIDAD,
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(
                llave="fecha_registro", titulo=LBL_FECHA_REGISTRO, ancho_porcentaje=20
            ),
            ExportarColumnaProp(llave="activo", titulo="Activo", ancho_porcentaje=20),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="suscriptor_identificacion",
                titulo=LBL_ID_SUSCRIPTOR,
                tipo=str,
            ),
            CampoDescripcionTipoImportar(llave="nit", titulo="NIT", tipo=str),
            CampoDescripcionTipoImportar(
                llave="razon_social", titulo=LBL_RAZON_SOCIAL, tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="telefono", titulo=LBL_TELEFONO, tipo=str
            ),
            CampoDescripcionTipoImportar(llave="email", titulo="Email", tipo=str),
            CampoDescripcionTipoImportar(
                llave="direccion", titulo=LBL_DIRECCION, tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="ciudad_codigo", titulo="Ciudad", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="codigo_postal", titulo=LBL_CODIGO_POSTAL, tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="regimen_codigo", titulo="Regimen", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="actividad_economica_codigo",
                titulo=LBL_ACTIVIDAD,
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="fecha_registro", titulo=LBL_FECHA_REGISTRO, tipo=date
            ),
        ]

    def _manejar_empresa_principal_activa(self):
        if self.es_empresa_principal:
            empresa_principal_existente = (
                SuscriptorEmpresa.objects.filter(
                    suscriptor=self.suscriptor, es_empresa_principal=True
                )
                .exclude(id=self.id)
                .first()
            )

            if empresa_principal_existente:
                SuscriptorEmpresa.objects.filter(
                    id=empresa_principal_existente.id
                ).update(es_empresa_principal=False)

        if not self.activo and self.id:
            if not self._state.adding:
                empresa_anterior = SuscriptorEmpresa.objects.get(id=self.id)
                era_principal = empresa_anterior.es_empresa_principal
            else:
                era_principal = False

            if era_principal:
                empresas_activas = (
                    SuscriptorEmpresa.objects.filter(
                        suscriptor=self.suscriptor, activo=True
                    )
                    .exclude(id=self.id)
                    .count()
                )

                if empresas_activas < 1:
                    raise ValidationError(
                        "No se puede desactivar la empresa principal "
                        "porque no hay otras empresas activas."
                    )

                siguiente_empresa = (
                    SuscriptorEmpresa.objects.filter(
                        suscriptor=self.suscriptor, activo=True
                    )
                    .exclude(id=self.id)
                    .order_by("id")
                    .first()
                )

                if siguiente_empresa:
                    SuscriptorEmpresa.objects.filter(id=siguiente_empresa.id).update(
                        es_empresa_principal=True
                    )

                    self.es_empresa_principal = False
                else:
                    raise ValidationError(
                        "No se puede desactivar la empresa principal "
                        "porque no hay otras empresas activas."
                    )

    def validar_empresa_transformacion(self, proceso):
        if not self.activo:
            raise ValidationError(f"La empresa está inactiva y no puede {proceso}")

        if self.suscriptor.estado != EstadoSuscriptorChoices.ACTIVO:
            raise ValidationError(
                f"El suscriptor {self.suscriptor.nombre} está inactivo "
                f"y no puede {proceso} la empresa"
            )

        empresas_suscriptores = SuscriptorEmpresa.objects.filter(
            suscriptor=self.suscriptor,
            activo=True,
        )

        if empresas_suscriptores.count() <= 2:
            raise ValidationError(
                f"Para {proceso} la empresa, debe tener al menos dos empresas activas"
            )

    def mover_empresa_a_suscriptor(self, suscriptor_destino):
        self.validar_empresa_transformacion("mover")
        datos_empresa = obtener_datos_empresa(self, suscriptor_destino)
        self.delete()
        empresa_creada = SuscriptorEmpresa.objects.create(**datos_empresa)
        return empresa_creada

    def transformar_empresa(self):
        self.validar_empresa_transformacion("transformar")

        data = obtener_datos_suscriptor(self)
        suscriptor = Suscriptor.objects.create(**data)

        self.activo = False
        self.save()

        return suscriptor


@auditlog.register()
class SuscriptorContacto(ModeloImportableExportable):

    suscriptor = models.ForeignKey(
        to=Suscriptor,
        on_delete=models.CASCADE,
        null=False,
    )
    nombre = models.CharField(_("nombre"), max_length=200, null=False)

    telefono = models.CharField(
        _(LBL_TELEFONO_MIN), max_length=100, null=True, blank=True
    )

    email = models.EmailField(_("email"), max_length=100, null=True, blank=True)

    cargo = models.CharField(_("cargo"), max_length=250, null=True, blank=True)

    activo = models.BooleanField(_("activo"), default=True)

    class Meta:
        app_label = "core"
        verbose_name = _("suscriptor contacto")
        verbose_name_plural = _("suscriptores contactos")
        unique_together = ("suscriptor", "email")

    class MetaForm:
        fields = {
            "nombre": {
                "posicion": 1,
                "tooltip": "Nombre",
                "row": 1,
                "cols": 6,
            },
            "telefono": {
                "posicion": 2,
                "tooltip": LBL_TELEFONO,
                "row": 1,
                "cols": 6,
            },
            "email": {
                "posicion": 3,
                "tooltip": "Email",
                "row": 2,
                "cols": 6,
            },
            "cargo": {
                "posicion": 4,
                "tooltip": "Cargo",
                "row": 2,
                "cols": 6,
            },
            "suscriptor": {
                "posicion": 5,
                "tooltip": "Suscriptor",
                "row": 3,
                "cols": 6,
                "foreign_key_service": "suscriptor",
                "incluir_choices": False,
            },
        }

    def __str__(self) -> str:
        return f"{self.suscriptor.identificacion} - {self.nombre}"

    def __repr__(self) -> str:
        return f"{self.id} - {self.nombre}"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave=LLAVE_SUSCRIPTOR_ID,
                titulo=LBL_ID_SUSCRIPTOR,
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(llave="nombre", titulo="Nombre", ancho_porcentaje=20),
            ExportarColumnaProp(
                llave="telefono", titulo=LBL_TELEFONO, ancho_porcentaje=20
            ),
            ExportarColumnaProp(llave="email", titulo="Email", ancho_porcentaje=20),
            ExportarColumnaProp(llave="cargo", titulo="Cargo", ancho_porcentaje=20),
            ExportarColumnaProp(llave="activo", titulo="Activo", ancho_porcentaje=20),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="suscriptor_identificacion",
                titulo=LBL_ID_SUSCRIPTOR,
                tipo=str,
            ),
            CampoDescripcionTipoImportar(llave="nombre", titulo="Nombre", tipo=str),
            CampoDescripcionTipoImportar(
                llave="telefono", titulo=LBL_TELEFONO, tipo=str
            ),
            CampoDescripcionTipoImportar(llave="email", titulo="Email", tipo=str),
            CampoDescripcionTipoImportar(llave="cargo", titulo="Cargo", tipo=str),
        ]


@auditlog.register()
class SuscriptorRestriccion(ModeloImportableExportable):

    suscriptor = models.ForeignKey(
        to=Suscriptor,
        on_delete=models.CASCADE,
        null=False,
    )
    empresas_contratadas = models.IntegerField(
        _("empresas contratadas"), null=False, default=1
    )
    usuarios_contratados = models.IntegerField(
        _("usuarios contratados"), null=False, default=1
    )
    bodegas_contratadas = models.IntegerField(
        _("bodegas contratadas"), null=False, default=1
    )
    empleados_contratados = models.IntegerField(
        _("empleados contratados"), null=False, default=20
    )
    factura_contratadas = models.IntegerField(
        _("factura mensual"), null=False, default=-1
    )
    activo = models.BooleanField(_("activo"), default=True)

    class Meta:
        app_label = "core"
        verbose_name = _("suscriptor restricción")
        verbose_name_plural = _("suscriptores restricciones")

    class MetaForm:
        fields = {
            "empresas_contratadas": {
                "posicion": 1,
                "tooltip": LBL_EMPRESAS,
                "row": 1,
                "cols": 6,
            },
            "usuarios_contratados": {
                "posicion": 2,
                "tooltip": LBL_USUARIOS,
                "row": 1,
                "cols": 6,
            },
            "bodegas_contratadas": {
                "posicion": 3,
                "tooltip": LBL_BODEGAS,
                "row": 2,
                "cols": 6,
            },
            "empleados_contratados": {
                "posicion": 4,
                "tooltip": LBL_EMPLEADOS,
                "row": 2,
                "cols": 6,
            },
            "factura_contratadas": {
                "posicion": 5,
                "tooltip": LBL_FACTURA_MENSUAL,
                "row": 3,
                "cols": 6,
            },
            "suscriptor": {
                "posicion": 6,
                "tooltip": "Suscriptor",
                "row": 3,
                "cols": 6,
                "foreign_key_service": "suscriptor",
                "incluir_choices": False,
            },
        }

    def __str__(self) -> str:
        return f"{self.id} - {self.suscriptor.identificacion}"

    def __repr__(self) -> str:
        return f"{self.id}"

    @property
    def display_name(self) -> str:
        return str(self)

    def save(self, *args, **kwargs):
        if not self._validar_y_actualizar_restriccion():
            super().save(*args, **kwargs)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave=LLAVE_SUSCRIPTOR_ID,
                titulo=LBL_ID_SUSCRIPTOR,
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(
                llave="empresas_contratadas",
                titulo=LBL_EMPRESAS,
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(
                llave="usuarios_contratados",
                titulo=LBL_USUARIOS,
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(
                llave="bodegas_contratadas",
                titulo=LBL_BODEGAS,
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(
                llave="empleados_contratados",
                titulo=LBL_EMPLEADOS,
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(
                llave="factura_contratadas",
                titulo=LBL_FACTURA_MENSUAL,
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(llave="activo", titulo="Activo", ancho_porcentaje=20),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="suscriptor_identificacion",
                titulo=LBL_ID_SUSCRIPTOR,
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="empresas_contratadas", titulo=LBL_EMPRESAS, tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="usuarios_contratados", titulo=LBL_USUARIOS, tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="bodegas_contratadas", titulo=LBL_BODEGAS, tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="empleados_contratados", titulo=LBL_EMPLEADOS, tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="factura_contratadas", titulo=LBL_FACTURA_MENSUAL, tipo=int
            ),
            CampoDescripcionTipoImportar(llave="activo", titulo="Activo", tipo=bool),
        ]

    def _validar_y_actualizar_restriccion(self):
        campos_numericos = [
            "empresas_contratadas",
            "usuarios_contratados",
            "bodegas_contratadas",
            "empleados_contratados",
            "factura_contratadas",
        ]

        suscriptor_restriccion_existente = (
            SuscriptorRestriccion.objects.filter(suscriptor=self.suscriptor)
            .exclude(id=self.id)
            .first()
        )

        if suscriptor_restriccion_existente:
            campos_en_peticion = {}
            for campo in campos_numericos:
                valor = getattr(self, campo)
                valor_por_defecto = self._meta.get_field(campo).default
                if valor is not None and valor != valor_por_defecto:
                    campos_en_peticion[campo] = valor

            for campo, valor in campos_en_peticion.items():
                if valor == 0:
                    raise ValidationError(f"El campo {campo} no puede ser 0")

            if campos_en_peticion:
                SuscriptorRestriccion.objects.filter(
                    id=suscriptor_restriccion_existente.id
                ).update(**campos_en_peticion)

            self.pk = suscriptor_restriccion_existente.id
            return True

        for campo in campos_numericos:
            valor = getattr(self, campo)
            if valor == 0 or valor < -1:
                raise ValidationError(f"El campo {campo} no puede ser 0")

        return False


class TipoCompraCertificadoChoices(models.IntegerChoices):
    """
    Tipo de compra del certificado digital.
    """

    COMPRA = 0, _("Compra")
    RENOVACION = 1, _("Renovación")


@auditlog.register(exclude_fields=["archivo", "clave"])
class EmpresaCertificadoDigital(models.Model):
    """Certificado digital (.p12) asociado a una empresa del suscriptor.

    Misma estructura y db_table que en erp-web-admin-back (empresa_certificado_digital).
    """

    suscriptor_empresa = models.ForeignKey(
        to=SuscriptorEmpresa,
        on_delete=models.CASCADE,
        null=False,
        related_name="certificados_digitales",
        db_index=True,
        verbose_name=_("suscriptor empresa"),
    )
    tipo_compra = models.SmallIntegerField(
        _("tipo de compra"),
        choices=TipoCompraCertificadoChoices.choices,
        default=TipoCompraCertificadoChoices.COMPRA,
        null=False,
    )
    clave = models.CharField(_("clave"), max_length=250, null=False)
    vigencia_desde = models.DateField(_("vigencia desde"), null=True, blank=True)
    vigencia_hasta = models.DateField(_("vigencia hasta"), null=True, blank=True)
    activo = models.BooleanField(_("activo"), default=True, null=False)
    archivo = models.BinaryField(
        _("archivo"),
        null=False,
        help_text=_("Archivo .p12 del certificado digital"),
    )
    emitido_por_nit = models.CharField(
        _("emitido por NIT"), max_length=20, blank=True, default=""
    )
    emitido_por_nombre = models.CharField(
        _("emitido por nombre"), max_length=150, blank=True, default=""
    )
    emitido_por_serial = models.CharField(
        _("emitido por serial"), max_length=50, blank=True, default=""
    )
    created_at = models.DateTimeField(_("fecha de creación"), auto_now_add=True)
    updated_at = models.DateTimeField(_("fecha de actualización"), auto_now=True)

    class Meta:
        app_label = "core"
        verbose_name = _("certificado digital de empresa")
        verbose_name_plural = _("certificados digitales de empresa")
        ordering = ["-created_at"]
        db_table = "empresa_certificado_digital"

    def __str__(self):
        return (
            f"{self.suscriptor_empresa_id} - "
            f"{self.get_tipo_compra_display()} ({self.created_at.date()})"
        )
