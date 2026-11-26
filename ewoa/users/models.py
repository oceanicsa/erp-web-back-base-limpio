# pylint: disable=cyclic-import
import logging
from typing import List

from django.contrib.auth.models import AbstractUser
from django.db import IntegrityError, models
from django.db.models import BooleanField, CharField
from django.db.utils import ProgrammingError
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import CampoDescripcionTipoImportar
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.users.constants.logro_oceanic_constants import TITULO_PRIMERA_VENTA

from .fields import Base64Field
from .managers import AllUsersManager, UserManager


class UsuarioImprimirMarcadoConfiguracionChoices(models.TextChoices):
    IMPRIMIR_MARCADO = "pago_doc_imprimir", "Pago documento imprimir"
    PAGO_DOC_IMPRIMIR_FACTURA = (
        "pago_doc_imprimir_fv",
        "Pago documento imprimir factura",
    )
    PAGO_DOC_IMPRIMIR_COMPROBANTE = (
        "pago_doc_imprimir_comprobante",
        "Pago documento imprimir comprobante",
    )


class User(AbstractUser):
    # Manager personalizado que filtra por empresa
    objects = UserManager()
    # Manager para ver todos los usuarios (sin filtrar)
    all_objects = AllUsersManager()

    class PermissionError(Exception):
        pass

    # First Name and Last Name do not cover name patterns
    # around the globe.
    name = CharField(_("Name of User"), blank=True, max_length=255)
    # Campos alineados con admin: misma tabla users_user en la BD compartida (default).
    es_vendedor = BooleanField(_("es vendedor"), default=False)
    codigo_vendedor = CharField(_("código vendedor"), max_length=20, blank=True)
    mostrar_lista_descuentos = BooleanField(
        _("mostrar lista de descuentos"), default=False
    )
    solo_tipos_factura_venta_compra = BooleanField(
        _("solo tipos factura venta y compra"),
        default=False,
        help_text=(
            "Si está activo, el usuario solo puede usar tipos de documento cuya "
            "clase sea factura de venta o factura de compra."
        ),
    )
    limitar_borrar_productos_facturas = BooleanField(
        _("limitar borrar productos en facturas"),
        default=False,
        help_text=(
            "Si está activo, el usuario no puede eliminar productos de "
            "los movimientos."
        ),
    )
    prohibir_descuentos_movimientos = BooleanField(
        _("prohibir descuentos en movimientos"),
        default=False,
        help_text=(
            "Si está activo, el usuario no puede aplicar descuentos en "
            "ningún movimiento."
        ),
    )
    email = models.EmailField(_("email address"), unique=True, null=False, blank=False)
    logo = Base64Field(
        _("logo"),
        null=True,
        blank=True,
    )
    # Relación con la empresa del suscriptor
    empresa = models.ForeignKey(
        "core.SuscriptorEmpresa",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="usuarios",
        verbose_name=_("empresa"),
    )
    bodega = models.ForeignKey(
        "inventory.Bodega",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="usuarios",
        verbose_name=_("bodega"),
    )
    is_deleted = models.BooleanField(
        _("eliminado (soft delete)"),
        default=False,
        help_text="En BD empresa se marca True; en admin se elimina el registro.",
    )
    acceso_todas_empresas = models.BooleanField(
        _("acceso a todas las empresas"),
        default=False,
        help_text=(
            "Si está activo, el usuario se provisiona en todas las empresas existentes "
            "y en las que se creen en el futuro."
        ),
    )

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["username"]

    def get_absolute_url(self):
        return reverse("users:detail", kwargs={"username": self.username})

    class Meta:
        permissions = [
            (
                "can_add_orders_by_other_sellers",
                "Puede agregar pedidos de otros vendedores",
            ),
        ]

    @property
    def display_name(self) -> str:
        return str(self)

    def __str__(self):
        return f"{self.username} - {self.email}"

    @staticmethod
    def _valor_sin_prefijo_empresa(valor):
        """
        Quita el prefijo 'id_empresa_' del valor (ej: '15_juan' -> 'juan').
        """
        if not valor:
            return ""
        parts = (valor or "").split("_", 1)
        return parts[-1]

    @property
    def username_sin_prefijo(self) -> str:
        """
        Usuario para mostrar en listas/exportación, sin el prefijo de empresa.
        """
        return self._valor_sin_prefijo_empresa(self.username)

    @property
    def email_sin_prefijo(self) -> str:
        """
        Email para mostrar en listas/exportación, sin el prefijo de empresa.
        """
        return self._valor_sin_prefijo_empresa(self.email)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="username_sin_prefijo", titulo="Usuario"),
            ExportarColumnaProp(llave="email_sin_prefijo", titulo="Email"),
            ExportarColumnaProp(llave="first_name", titulo="Nombre"),
            ExportarColumnaProp(llave="last_name", titulo="Apellido"),
            ExportarColumnaProp(llave="name", titulo="Nombre Completo"),
            ExportarColumnaProp(llave="is_active", titulo="Activo"),
            ExportarColumnaProp(llave="is_superuser", titulo="Superusuario"),
            ExportarColumnaProp(llave="empresa__razon_social", titulo="Empresa"),
            ExportarColumnaProp(llave="bodega.prefijo", titulo="Bodega Prefijo"),
            ExportarColumnaProp(
                llave="date_joined", titulo="Fecha de registro", es_fecha=True
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(llave="username", titulo="Usuario", tipo=str),
            CampoDescripcionTipoImportar(llave="email", titulo="Email", tipo=str),
            CampoDescripcionTipoImportar(llave="first_name", titulo="Nombre", tipo=str),
            CampoDescripcionTipoImportar(
                llave="last_name", titulo="Apellido", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="name", titulo="Nombre Completo", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="empresa_nit", titulo="Empresa (NIT)", tipo=str
            ),
            CampoDescripcionTipoImportar(llave="is_active", titulo="Activo", tipo=bool),
            CampoDescripcionTipoImportar(
                llave="is_superuser", titulo="Superusuario", tipo=bool
            ),
            CampoDescripcionTipoImportar(
                llave="bodega_descripcion", titulo="Bodega descripción", tipo=str
            ),
        ]


class LogAcceso(models.Model):
    """
    Modelo para registrar accesos de usuarios (logins y logouts)
    """

    usuario = models.ForeignKey(
        "users.User",  # Referencia de string para evitar importación circular
        on_delete=models.CASCADE,
        related_name="logs_acceso",
        verbose_name="Usuario",
    )
    inicio_sesion = models.DateTimeField(
        auto_now_add=True, verbose_name="Inicio de sesión"
    )
    cierre_sesion = models.DateTimeField(
        null=True, blank=True, verbose_name="Cierre de sesión"
    )
    user_agent = models.TextField(blank=True, verbose_name="User Agent del navegador")
    ip_publica = models.GenericIPAddressField(
        null=True, blank=True, verbose_name="IP pública del cliente"
    )
    tipo_acceso = models.CharField(
        max_length=50,
        choices=[
            ("login", "Login"),
            ("logout", "Logout"),
        ],
        default="login",
        verbose_name="Tipo de acceso",
    )
    metodo = models.CharField(
        max_length=50,
        choices=[
            ("admin", "Admin Django"),
            ("api", "API REST"),
            ("google_oauth", "Google OAuth"),
            ("otro", "Otro"),
        ],
        default="otro",
        verbose_name="Método de acceso",
    )
    exitoso = models.BooleanField(default=True, verbose_name="Acceso exitoso")
    detalles_error = models.TextField(
        blank=True, verbose_name="Detalles del error (si aplica)"
    )

    class Meta:
        verbose_name = "Log de Acceso"
        verbose_name_plural = "Logs de Acceso"
        ordering = ["-inicio_sesion"]
        indexes = [
            models.Index(fields=["usuario", "-inicio_sesion"]),
            models.Index(fields=["tipo_acceso", "-inicio_sesion"]),
            models.Index(fields=["metodo", "-inicio_sesion"]),
        ]
        db_table = "log_evento"

    def __str__(self):
        if self.usuario:
            uname = getattr(self.usuario, "username_sin_prefijo", self.usuario.username)
        else:
            uname = "N/A"
        return f"{uname} - {self.tipo_acceso} - {self.inicio_sesion}"

    def cerrar_sesion(self):
        """
        Marca el cierre de sesión.
        """
        self.cierre_sesion = timezone.now()
        self.save(update_fields=["cierre_sesion"])

    @property
    def duracion_sesion(self):
        """
        Calcula la duración de la sesión.
        """
        if self.cierre_sesion:
            return self.cierre_sesion - self.inicio_sesion
        return timezone.now() - self.inicio_sesion


@auditlog.register()
class UsuarioFavorito(models.Model):
    usuario = models.ForeignKey(User, on_delete=models.CASCADE, null=False, blank=False)
    opcion = models.CharField(max_length=255, null=False, blank=False)

    class Meta:
        app_label = "users"
        verbose_name = _("usuario favorito")
        verbose_name_plural = _("usuarios favoritos")
        unique_together = ("usuario", "opcion")
        db_table = "usuario_favorito"


class TutorialModuleChoices(models.TextChoices):
    ONBOARDING = "onboarding", _("Onboarding")
    PRODUCTOS = "productos", _("Productos")
    FACTURA = "factura", _("Factura de venta")
    INFORMES = "informes", _("Informes")
    POS = "pos", _("POS")
    CXC = "cxc", _("CxC")


class LogroCodigoChoices(models.TextChoices):
    PRIMERA_VENTA = "primera_venta", _(TITULO_PRIMERA_VENTA)
    RACHA_10_VENTAS = "racha_10_ventas", _("Constante")
    CUMPLEANOS_3M = "cumpleanos_3m", _("3 meses con Oceanic")
    CUMPLEANOS_6M = "cumpleanos_6m", _("6 meses con Oceanic")
    CUMPLEANOS_1A = "cumpleanos_1a", _("Primer año con Oceanic")
    CUMPLEANOS_3A = "cumpleanos_3a", _("Veterano Oceanic")


class OceanicRachaVentas(models.Model):
    """
    Contador de racha de ventas consecutivas por tenant.
    """

    contador_actual = models.PositiveIntegerField(default=0)
    ultima_venta_en = models.DateTimeField(null=True, blank=True)
    rachas_completadas = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "users"
        verbose_name = _("racha de ventas Oceanic")
        verbose_name_plural = _("rachas de ventas Oceanic")
        db_table = "oceanic_racha_ventas"

    def __str__(self) -> str:
        return f"Racha {self.contador_actual} ventas ({self.rachas_completadas} hitos)"


class OceanicLogro(models.Model):
    """
    Hitos de propósito Oceanic por tenant (negocio).
    """

    codigo = models.CharField(
        max_length=64,
        choices=LogroCodigoChoices.choices,
        unique=True,
    )
    fecha_obtenido = models.DateTimeField()
    documento_id = models.IntegerField(null=True, blank=True)
    usuario_disparador = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="logros_disparados",
    )
    modal_visto = models.BooleanField(default=False)
    datos_extra = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "users"
        verbose_name = _("logro Oceanic")
        verbose_name_plural = _("logros Oceanic")
        db_table = "oceanic_logro"

    def __str__(self) -> str:
        return f"{self.codigo} ({self.fecha_obtenido.date()})"


class OceanicPropositoEntrega(models.Model):
    class Tipo(models.TextChoices):
        TIP = "tip", _("Tip semanal")
        PREGUNTA = "pregunta", _("Pregunta reflexiva")

    tipo = models.CharField(max_length=16, choices=Tipo.choices)
    contenido_id = models.PositiveSmallIntegerField()
    semana_key = models.CharField(max_length=12)
    texto = models.TextField()
    entregado_en = models.DateTimeField()
    push_enviado = models.BooleanField(default=False)

    class Meta:
        app_label = "users"
        verbose_name = _("entrega proposito semanal")
        verbose_name_plural = _("entregas proposito semanal")
        db_table = "oceanic_proposito_entrega"
        constraints = [
            models.UniqueConstraint(
                fields=["tipo", "semana_key"],
                name="uniq_oceanic_proposito_entrega_tipo_semana",
            )
        ]

    def __str__(self) -> str:
        return f"{self.tipo} #{self.contenido_id} ({self.semana_key})"


class OceanicPropositoVisto(models.Model):
    usuario = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="proposito_vistos",
    )
    entrega = models.ForeignKey(
        OceanicPropositoEntrega,
        on_delete=models.CASCADE,
        related_name="vistos",
    )
    visto_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "users"
        verbose_name = _("proposito visto")
        verbose_name_plural = _("propositos vistos")
        db_table = "oceanic_proposito_visto"
        unique_together = ("usuario", "entrega")


class OceanicPreguntaRespuestaPrivada(models.Model):
    usuario = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="preguntas_reflexivas_respuestas",
    )
    entrega = models.ForeignKey(
        OceanicPropositoEntrega,
        on_delete=models.CASCADE,
        related_name="respuestas_privadas",
    )
    respuesta = models.TextField(blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "users"
        verbose_name = _("respuesta reflexiva privada")
        verbose_name_plural = _("respuestas reflexivas privadas")
        db_table = "oceanic_pregunta_respuesta_privada"
        unique_together = ("usuario", "entrega")


class OceanicWrappedEntrega(models.Model):
    """
    Resumen mensual tipo Wrapped generado al cerrar cada mes.
    """

    mes_key = models.CharField(max_length=7, unique=True)
    mes_nombre = models.CharField(max_length=32)
    mes_siguiente_nombre = models.CharField(max_length=32)
    datos = models.JSONField(default=dict)
    entregado_en = models.DateTimeField()
    movimientos_mes = models.PositiveIntegerField(default=0)

    class Meta:
        app_label = "users"
        verbose_name = _("Oceanic Wrapped mensual")
        verbose_name_plural = _("Oceanic Wrapped mensuales")
        db_table = "oceanic_wrapped_entrega"

    def __str__(self) -> str:
        return f"Wrapped {self.mes_key}"


class OceanicWrappedVisto(models.Model):
    usuario = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="oceanic_wrapped_vistos",
    )
    entrega = models.ForeignKey(
        OceanicWrappedEntrega,
        on_delete=models.CASCADE,
        related_name="vistos",
    )
    visto_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "users"
        verbose_name = _("Oceanic Wrapped visto")
        verbose_name_plural = _("Oceanic Wrapped vistos")
        db_table = "oceanic_wrapped_visto"
        unique_together = ("usuario", "entrega")


class OceanicDiplomaPrimerMes(models.Model):
    class Estado(models.TextChoices):
        ENTREGADO = "entregado", _("Diploma entregado")
        REACTIVACION = "reactivacion", _("Reactivación sin diploma")

    estado = models.CharField(max_length=16, choices=Estado.choices)
    nombre_negocio = models.CharField(max_length=255)
    fecha_inicio = models.DateField()
    movimientos_periodo = models.PositiveIntegerField(default=0)
    procesado_en = models.DateTimeField()
    datos_extra = models.JSONField(default=dict, blank=True)

    class Meta:
        app_label = "users"
        verbose_name = _("diploma primer mes Oceanic")
        verbose_name_plural = _("diplomas primer mes Oceanic")
        db_table = "oceanic_diploma_primer_mes"

    def __str__(self) -> str:
        return f"Diploma primer mes ({self.estado})"


class OceanicDiplomaNotificacionVisto(models.Model):
    usuario = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="diploma_notificaciones_vistas",
    )
    diploma = models.ForeignKey(
        OceanicDiplomaPrimerMes,
        on_delete=models.CASCADE,
        related_name="notificaciones_vistas",
    )
    visto_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "users"
        verbose_name = _("notificación diploma vista")
        verbose_name_plural = _("notificaciones diploma vistas")
        db_table = "oceanic_diploma_notificacion_visto"
        unique_together = ("usuario", "diploma")


@auditlog.register()
class UsuarioTutorialProgreso(models.Model):
    """
    Progreso del modo tutorial por usuario (persistencia centralizada).
    """

    usuario = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="tutorial_progreso",
    )
    onboarding_prompt_views = models.PositiveSmallIntegerField(default=0)
    onboarding_step_id = models.CharField(max_length=64, default="welcome")
    onboarding_completed = models.BooleanField(default=False)
    productos_step_id = models.CharField(max_length=64, default="welcome")
    productos_completed = models.BooleanField(default=False)
    productos_product_id = models.IntegerField(null=True, blank=True)
    factura_step_id = models.CharField(max_length=64, default="welcome")
    factura_completed = models.BooleanField(default=False)
    informes_step_id = models.CharField(max_length=64, default="welcome")
    informes_completed = models.BooleanField(default=False)
    pos_step_id = models.CharField(max_length=64, default="welcome")
    pos_completed = models.BooleanField(default=False)
    cxc_step_id = models.CharField(max_length=64, default="welcome")
    cxc_completed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "users"
        verbose_name = _("progreso tutorial usuario")
        verbose_name_plural = _("progresos tutorial usuarios")
        db_table = "usuario_tutorial_progreso"

    def __str__(self) -> str:
        return f"Tutorial {self.usuario_id}"


@auditlog.register()
class LogEstadisticaFuncionalidad(models.Model):
    usuario = models.ForeignKey(User, on_delete=models.CASCADE, null=False, blank=False)
    opcion = models.CharField(max_length=255, null=False, blank=False)
    contador = models.IntegerField(null=False, blank=False, default=0)

    class Meta:
        app_label = "users"
        verbose_name = _("log estadistica funcionalidad")
        verbose_name_plural = _("logs estadistica funcionalidad")
        unique_together = ("usuario", "opcion")
        db_table = "log_estadistica_funcionalidad"

    def __str__(self):
        return f"{self.usuario} - {self.opcion} - {self.contador}"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def sumar_contador(cls, request):
        opcion = request.query_params.get("option-key", None)
        usuario = request.user
        if not opcion or not getattr(usuario, "is_authenticated", False):
            return
        try:
            from ewoa.users.utils import sync_user_to_company_db

            # La fila users_user debe existir en la BD empresa (FK);
            # request.user viene de default.
            sync_user_to_company_db(usuario)
            log, _ = cls.objects.get_or_create(usuario=usuario, opcion=opcion)
            log.contador += 1
            log.save()
        except ProgrammingError as exc:
            # En BD de empresa: migrate en curso o dump antiguo sin DDL completo.
            msg = str(exc)
            if "does not exist" in msg and (
                "log_estadistica_funcionalidad" in msg or "audit_logentry" in msg
            ):
                logging.getLogger(__name__).warning(
                    "Tabla de estadísticas/auditoría ausente en BD tenant "
                    "(migrate pendiente o python manage.py migrate_empresa <id>): %s",
                    exc,
                )
                return
            raise
        except IntegrityError as exc:
            # Usuario aún no replicado en tenant (sesión/token antigua, etc.).
            if "users_user" in str(exc) or "log_estadistica_funcionalidad" in str(exc):
                logging.getLogger(__name__).warning(
                    "No se pudo registrar estadística de uso "
                    "(usuario_id=%s, opcion=%s): %s",
                    getattr(usuario, "pk", None),
                    opcion,
                    exc,
                )
                return
            raise


class PermissionEspanol(models.Model):
    """
    Modelo personalizado para permisos con traducción en español.
    """

    permission = models.OneToOneField(
        "auth.Permission", on_delete=models.CASCADE, related_name="traduccion_espanol"
    )

    nombre_espanol = models.CharField(
        _("Nombre en Español"), max_length=255, blank=True
    )

    fecha_traduccion = models.DateTimeField(_("Fecha de Traducción"), auto_now=True)

    class Meta:
        verbose_name = _("Traducción de Permiso")
        verbose_name_plural = _("Traducciones de Permisos")

    def __str__(self):
        return f"{self.permission.name} → {self.nombre_espanol}"


class AppLabelEspanol(models.Model):
    """
    Modelo para persistir traducciones de app labels (cabeceras)
    """

    app_label = models.CharField(
        _("App Label"), max_length=100, unique=True, db_index=True
    )

    nombre_espanol = models.CharField(
        _("Nombre en Español"), max_length=255, blank=True
    )

    fecha_traduccion = models.DateTimeField(_("Fecha de Traducción"), auto_now=True)

    class Meta:
        verbose_name = _("Traducción de App Label")
        verbose_name_plural = _("Traducciones de App Labels")
        ordering = ["app_label"]

    def __str__(self):
        return f"{self.app_label} → {self.nombre_espanol}"


class ModeloEspanol(models.Model):
    """
    Modelo para persistir traducciones de nombres de modelos.
    """

    app_label = models.CharField(_("App Label"), max_length=100, db_index=True)
    modelo = models.CharField(_("Modelo"), max_length=100, db_index=True)

    nombre_espanol = models.CharField(
        _("Nombre en Español"), max_length=255, blank=True
    )

    fecha_traduccion = models.DateTimeField(_("Fecha de Traducción"), auto_now=True)

    class Meta:
        verbose_name = _("Traducción de Modelo")
        verbose_name_plural = _("Traducciones de Modelos")
        unique_together = [["app_label", "modelo"]]
        ordering = ["app_label", "modelo"]
        indexes = [
            models.Index(fields=["app_label", "modelo"]),
        ]

    def __str__(self):
        return f"{self.app_label}.{self.modelo} → {self.nombre_espanol}"


class UsuarioImprimirMarcado(models.Model):

    usuario = models.ForeignKey(User, on_delete=models.CASCADE, null=False, blank=False)
    configuracion = models.CharField(
        max_length=100, choices=UsuarioImprimirMarcadoConfiguracionChoices.choices
    )
    valor_texto = models.CharField(max_length=250, null=True, blank=True)
    valor_numerico = models.IntegerField(null=True, blank=True)
    valor_booleano = models.BooleanField(null=True, blank=True, default=None)
    observacion = models.TextField(null=True, blank=True)

    class Meta:
        app_label = "users"
        verbose_name = _("usuario imprimir marcado")
        verbose_name_plural = _("usuarios imprimir marcado")
        db_table = "ttp_usuario_valor"

    def __str__(self):
        return (
            f"{self.usuario} - {self.configuracion} - {self.valor_texto} - "
            f"{self.valor_numerico} - {self.valor_booleano} - {self.observacion}"
        )

    def __repr__(self):
        return (
            "UsuarioImprimirMarcado("
            f"usuario={self.usuario}, configuracion={self.configuracion}, "
            f"valor_texto={self.valor_texto}, valor_numerico={self.valor_numerico}, "
            f"valor_booleano={self.valor_booleano}, observacion={self.observacion})"
        )

    @property
    def display_name(self) -> str:
        return str(self)


class UsuarioPreferenciaUi(models.Model):
    """
    Preferencias de UI persistidas por usuario (filtros, orden, etc.).
    """

    usuario = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="preferencias_ui",
    )
    clave = models.CharField(max_length=100)
    valor = models.JSONField(default=dict)

    class Meta:
        app_label = "users"
        verbose_name = _("preferencia UI de usuario")
        verbose_name_plural = _("preferencias UI de usuario")
        db_table = "ttp_usuario_preferencia"
        unique_together = [["usuario", "clave"]]

    def __str__(self) -> str:
        return f"{self.usuario_id}:{self.clave}"

    @property
    def display_name(self) -> str:
        return str(self)
