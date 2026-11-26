import uuid
from typing import Any, Dict, List

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.common.models.actividad_economica import ActividadEconomica
from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.models.vendedor import Vendedores
from ewoa.core.models.mixins import (
    CampoDescripcionTipoImportar,
    CodigoDescripcionActivoModel,
    CodigoDescripcionModel,
    CreateUpdateMixin,
    DescripcionCreateUpdateMixin,
    DescripcionModel,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp

from .pais import Ciudad


@auditlog.register()
class TipoDeIdentificacion(DescripcionCreateUpdateMixin):
    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    codigo_dian = models.CharField(
        _("código dian"), max_length=2, blank=True, null=True
    )
    requiere_nombre_completo = models.BooleanField(
        _("requiere nombre completo"), default=True, null=False, blank=False
    )
    reportar_direccion = models.BooleanField(
        _("reportar dirección"), default=True, null=False, blank=False
    )

    faclatam_id = models.IntegerField(
        _("ID Faclatam"), validators=[MinValueValidator(1)], null=True, blank=True
    )

    class Meta:
        app_label = "common"
        verbose_name = _("tipo de identificación")
        verbose_name_plural = _("tipos de identificación")
        ordering = ["descripcion"]
        db_table = "ttp_dian_tipo_identificacion"
        indexes = [
            models.Index(fields=["descripcion"]),
        ]

    def __str__(self):
        return self.descripcion

    def __repr__(self):
        return f"TipoDeIdentificacion(descripcion={self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="descripcion", titulo="Descripción"),
            ExportarColumnaProp(llave="codigo_dian", titulo="Código Dian"),
            ExportarColumnaProp(
                llave="requiere_nombre_completo",
                titulo="Requiere Nombre Completo",
            ),
            ExportarColumnaProp(
                llave="reportar_direccion",
                titulo="Reportar Dirección",
            ),
            ExportarColumnaProp(llave="activo", titulo="Activo"),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Descripción", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="codigo_dian", titulo="Código Dian", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="requiere_nombre_completo",
                titulo="Requiere Nombre Completo",
                tipo=bool,
            ),
            CampoDescripcionTipoImportar(
                llave="reportar_direccion", titulo="Reportar Dirección", tipo=bool
            ),
        ]


@auditlog.register()
class TipoTercero(DescripcionCreateUpdateMixin):
    class Meta:
        app_label = "common"
        verbose_name = _("tipo de tercero")
        verbose_name_plural = _("tipos de tercero")
        ordering = ["descripcion"]
        db_table = "ttp_tipo_tercero"

    def __str__(self):
        return self.descripcion

    def __repr__(self):
        return f"TipoTercero(descripcion={self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="descripcion", titulo="Descripción"),
            ExportarColumnaProp(llave="activo", titulo="Activo"),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Fecha creación",
                es_fecha=True,
            ),
            ExportarColumnaProp(
                llave="updated_at",
                titulo="Fecha actualización",
                es_fecha=True,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Descripción", tipo=str
            )
        ]


class NaturalezaJuridica(models.TextChoices):
    NATURAL = "N", _("Natural")
    JURIDICA = "J", _("Jurídica")


class SiNo(models.TextChoices):
    SI = "S", _("Sí")
    NO = "N", _("No")


class Etiqueta(DescripcionModel):
    class Meta:
        app_label = "common"
        verbose_name = _("etiqueta")
        verbose_name_plural = _("etiquetas")

    def __str__(self):
        return self.descripcion

    @property
    def display_name(self) -> str:
        return str(self)

    def obtener_columnas_exportar(self):
        """Obtener columnas para exportar"""
        return ["id", "descripcion"]

    def obtener_campos_importar(self):
        """Obtener campos para importar"""
        return ["descripcion"]


@auditlog.register()
class Tercero(DescripcionCreateUpdateMixin):
    identificacion = models.CharField(_("identificacion"), max_length=20, unique=True)
    digito_verificacion = models.CharField(
        _("digito verificacion"), max_length=1, blank=True, null=True
    )
    nombre_1 = models.CharField(_("nombre 1"), max_length=30, blank=True, null=True)
    nombre_2 = models.CharField(_("nombre 2"), max_length=30, blank=True, null=True)
    apellido_1 = models.CharField(_("apellido 1"), max_length=30, blank=True, null=True)
    apellido_2 = models.CharField(_("apellido 2"), max_length=30, blank=True, null=True)
    tipo_identificacion = models.ForeignKey(
        to=TipoDeIdentificacion,
        on_delete=models.PROTECT,
        verbose_name=_("tipo de identificación"),
    )
    tipo_tercero = models.ForeignKey(
        to=TipoTercero,
        on_delete=models.PROTECT,
        verbose_name=_("tipo de tercero"),
        null=True,
        blank=True,
    )
    centro_costo = models.ForeignKey(
        to=CentroDeCosto,
        on_delete=models.PROTECT,
        verbose_name=_("centro de costo"),
        null=True,
        blank=True,
    )
    vendedor = models.ForeignKey(
        to=Vendedores,
        on_delete=models.PROTECT,
        verbose_name=_("vendedor"),
        null=True,
        related_name="vendedores_terceros",
        blank=True,
    )
    ciudad = models.ForeignKey(
        to=Ciudad,
        on_delete=models.PROTECT,
        verbose_name=_("ciudad"),
        null=True,
        blank=True,
    )
    forma_de_pago_predeterminada = models.ForeignKey(
        to="inventory.FormaDePago",
        on_delete=models.PROTECT,
        verbose_name=_("forma de pago predeterminada"),
        related_name="terceros_predeterminada",
        null=True,
        blank=True,
    )
    forma_de_pago_proveedor = models.ForeignKey(
        to="inventory.FormaDePago",
        on_delete=models.PROTECT,
        verbose_name=_("forma de pago proveedor"),
        related_name="terceros_proveedor",
        null=True,
        blank=True,
    )
    responsable_de_iva = models.BooleanField(_("responsable de IVA"), default=False)
    actividad_economica = models.ForeignKey(
        to=ActividadEconomica,
        on_delete=models.PROTECT,
        verbose_name=_("actividad económica"),
        null=True,
        blank=True,
    )
    es_cliente = models.BooleanField(_("es cliente"), default=False)
    es_proveedor = models.BooleanField(_("es proveedor"), default=False)
    es_declarante = models.BooleanField(_("es declarante"), default=False)
    pagina_web = models.CharField(_("pagina web"), max_length=50, blank=True, null=True)
    naturaleza_juridica = models.CharField(
        _("naturaleza juridica"),
        max_length=1,
        choices=NaturalezaJuridica.choices,
        default=NaturalezaJuridica.NATURAL,
    )
    autorretenedor_en_compra = models.CharField(
        _("autoretenedor en compra"),
        max_length=1,
        choices=SiNo.choices,
        default=SiNo.NO,
    )
    agente_retenedor_en_venta = models.CharField(
        _("agente retenedor en venta"),
        max_length=1,
        choices=SiNo.choices,
        default=SiNo.NO,
    )
    observaciones = models.CharField(_("observaciones"), max_length=200, blank=True)
    direccion = models.CharField(_("direccion"), max_length=200, blank=True, null=True)
    contacto = models.CharField(_("contacto"), max_length=100, blank=True, null=True)
    fecha_nacimiento = models.DateField(_("fecha de nacimiento"), blank=True, null=True)
    etiquetas = models.ManyToManyField(
        to=Etiqueta,
        verbose_name=_("etiquetas"),
        related_name="terceros_etiqueta",
    )

    class Meta:
        app_label = "common"
        ordering = ["nombre_1", "apellido_1"]
        verbose_name = _("tercero")
        verbose_name_plural = _("terceros")

    @property
    def nombre_completo(self):
        return self._calcular_descripcion()

    @property
    def nombre_persona_o_empresa(self) -> str:
        tipo = self.tipo_identificacion
        if tipo and tipo.requiere_nombre_completo:
            name = self._calcular_descripcion()
            if not name:
                name = (self.descripcion or "").strip() or self.identificacion
            return name
        return (self.descripcion or "").strip() or self.identificacion

    @property
    def display_name(self) -> str:
        return str(self)

    @property
    def nombres_export(self) -> str:
        """Nombres para exportación PDF/Excel (nombre 1 + nombre 2)."""
        partes = [p.strip() for p in (self.nombre_1, self.nombre_2) if p and p.strip()]
        return " ".join(partes)

    @property
    def apellidos_export(self) -> str:
        """Apellidos para exportación PDF/Excel (apellido 1 + apellido 2)."""
        partes = [
            p.strip() for p in (self.apellido_1, self.apellido_2) if p and p.strip()
        ]
        return " ".join(partes)

    # This is done in order to have translations on custom property:
    nombre_completo.fget.short_description = _("nombre completo")

    def _calcular_descripcion(self) -> str:
        """Calcula la descripción: nombres primero, luego apellidos."""
        partes = []
        if self.nombre_1:
            partes.append(self.nombre_1)
        if self.nombre_2:
            partes.append(self.nombre_2)
        if self.apellido_1:
            partes.append(self.apellido_1)
        if self.apellido_2:
            partes.append(self.apellido_2)
        return " ".join(partes).strip()

    def save(self, *args, **kwargs):
        """Sobrescribe save para calcular descripcion automáticamente"""
        descripcion_calculada = self._calcular_descripcion()
        tipo = self.tipo_identificacion
        actual = (self.descripcion or "").strip()
        identificacion = str(self.identificacion or "").strip()

        if tipo and tipo.requiere_nombre_completo:
            if descripcion_calculada:
                self.descripcion = descripcion_calculada
            elif not actual:
                self.descripcion = identificacion
        elif descripcion_calculada:
            if not actual or actual == identificacion:
                self.descripcion = descripcion_calculada
        elif not actual:
            self.descripcion = identificacion
        super().save(*args, **kwargs)

    def __str__(self):
        nombre = (self.nombre_persona_o_empresa or "").strip()
        identificacion = str(self.identificacion or "").strip()

        if nombre and identificacion:
            return f"{nombre}-{identificacion}"
        return nombre or identificacion

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="tipo_identificacion.descripcion",
                titulo="Tipo de Identificación",
            ),
            ExportarColumnaProp(
                llave="identificacion",
                titulo="Identificación",
            ),
            ExportarColumnaProp(
                llave="descripcion",
                titulo="Razón Social",
            ),
            ExportarColumnaProp(
                llave="direccion",
                titulo="Dirección",
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="tipo_identificacion_codigo",
                titulo="Tipo De Identificación",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="identificacion", titulo="Identificación", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="nombre_1", titulo="Primer Nombre", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="nombre_2", titulo="Segundo Nombre", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="apellido_1", titulo="Primer Apellido", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="apellido_2", titulo="Segundo Apellido", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Razón Social", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="observaciones", titulo="Observaciones", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="es_cliente", titulo="Es Cliente", tipo=bool
            ),
            CampoDescripcionTipoImportar(
                llave="es_proveedor", titulo="Es Proveedor", tipo=bool
            ),
            CampoDescripcionTipoImportar(
                llave="correo_electronico", titulo="Correo Electrónico", tipo=str
            ),
            CampoDescripcionTipoImportar(llave="telefono", titulo="Teléfono", tipo=str),
            CampoDescripcionTipoImportar(
                llave="ciudad_descripcion", titulo="Ciudad", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="direccion", titulo="Dirección", tipo=str
            ),
        ]

    @classmethod
    def obtener_filas_ejemplo_importar(cls) -> List[Dict[str, Any]]:
        return [
            {
                "tipo_identificacion_codigo": "13",
                "identificacion": "1234567890",
                "nombre_1": "Juan",
                "nombre_2": "Carlos",
                "apellido_1": "Pérez",
                "apellido_2": "García",
                "descripcion": "",
                "observaciones": "Cliente persona natural (ejemplo)",
                "es_cliente": True,
                "es_proveedor": False,
                "correo_electronico": "juan.perez@ejemplo.com",
                "telefono": "3001234567",
                "ciudad_descripcion": "Bogotá / Cundinamarca",
                "direccion": "Calle 123 #45-67",
            },
            {
                "tipo_identificacion_codigo": "31",
                "identificacion": "900123456",
                "nombre_1": "",
                "nombre_2": "",
                "apellido_1": "",
                "apellido_2": "",
                "descripcion": "Empresa Ejemplo SAS",
                "observaciones": "Proveedor persona jurídica (ejemplo)",
                "es_cliente": False,
                "es_proveedor": True,
                "correo_electronico": "contacto@empresaejemplo.com",
                "telefono": "6012345678",
                "ciudad_descripcion": "Medellín",
                "direccion": "Carrera 50 #25-30",
            },
        ]


@auditlog.register()
class TerceroTelefono(CreateUpdateMixin):
    tercero = models.ForeignKey(
        to=Tercero,
        on_delete=models.CASCADE,
        verbose_name=_("tercero"),
        related_name="telefonos_tercero",
        db_index=True,
    )
    telefono = models.CharField(_("teléfono"), max_length=50)
    etiqueta = models.CharField(_("etiqueta"), max_length=50, blank=True, null=True)
    es_whatsapp = models.BooleanField(_("es whatsapp"), default=False)

    class Meta:
        app_label = "common"
        ordering = ["telefono"]
        verbose_name = _("teléfono tercero")
        verbose_name_plural = _("teléfonos tercero")
        unique_together = ("tercero", "telefono")

    def __str__(self):
        etiqueta_str = f" ({self.etiqueta})" if self.etiqueta else ""
        whatsapp_str = " [WhatsApp]" if self.es_whatsapp else ""
        return f"{self.telefono}{etiqueta_str}{whatsapp_str}"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls):
        from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp

        return [
            ExportarColumnaProp(llave="id", titulo="ID"),
            ExportarColumnaProp(llave="created_at", titulo="Fecha Creación"),
            ExportarColumnaProp(llave="updated_at", titulo="Fecha Actualización"),
        ]

    @classmethod
    def obtener_campos_importar(cls):
        from ewoa.core.models.mixins import CampoDescripcionTipoImportar

        return [
            CampoDescripcionTipoImportar(llave="id", titulo="ID", tipo=int),
        ]


@auditlog.register()
class TerceroEmail(CreateUpdateMixin):
    tercero = models.ForeignKey(
        to=Tercero,
        on_delete=models.CASCADE,
        verbose_name=_("tercero"),
        related_name="emails_tercero",
        db_index=True,
    )
    email = models.CharField(_("email"), max_length=200)
    envio_informes = models.BooleanField(_("envío informes"), default=False)
    envio_factura_electronica = models.BooleanField(
        _("envío factura electrónica"), default=False
    )
    notificacion_resolucion = models.BooleanField(
        _("notificación resolución"), default=False
    )
    notificacion_certificado_digital = models.BooleanField(
        _("notificación certificado digital"), default=False
    )
    notificacion_folio = models.BooleanField(_("notificación folio"), default=False)
    notificacion_cartera = models.BooleanField(_("notificación cartera"), default=False)

    class Meta:
        app_label = "common"
        ordering = ["email"]
        verbose_name = _("email tercero")
        verbose_name_plural = _("emails tercero")
        unique_together = ("tercero", "email")

    def __str__(self):
        return f"{self.tercero.nombre_persona_o_empresa} - {self.email}"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls):
        from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp

        return [
            ExportarColumnaProp(llave="id", titulo="ID"),
            ExportarColumnaProp(llave="created_at", titulo="Fecha Creación"),
            ExportarColumnaProp(llave="updated_at", titulo="Fecha Actualización"),
        ]

    @classmethod
    def obtener_campos_importar(cls):
        from ewoa.core.models.mixins import CampoDescripcionTipoImportar

        return [
            CampoDescripcionTipoImportar(llave="id", titulo="ID", tipo=int),
        ]


@auditlog.register()
class TerceroOperadorCrediticio(CreateUpdateMixin):
    tercero = models.OneToOneField(
        to=Tercero,
        on_delete=models.CASCADE,
        verbose_name=_("tercero"),
        related_name="operador_crediticio",
        db_index=True,
    )
    es_operador_crediticio = models.BooleanField(
        _("es operador crediticio"), default=False
    )
    es_operador_crediticio_predeterminado = models.BooleanField(
        _("es operador crediticio predeterminado"), default=False
    )
    operador_crediticio_asociado_al_tercero = models.ForeignKey(
        to=Tercero,
        on_delete=models.SET_NULL,
        verbose_name=_("operador crediticio asociado al tercero"),
        related_name="terceros_asociados",
        blank=True,
        null=True,
    )

    class Meta:
        app_label = "common"
        verbose_name = _("operador crediticio tercero")
        verbose_name_plural = _("operadores crediticios tercero")

    def __str__(self):
        if self.es_operador_crediticio:
            status = "Operador Crediticio"
            if self.es_operador_crediticio_predeterminado:
                status += " (Predeterminado)"
        else:
            status = "No Operador"

        if self.operador_crediticio_asociado_al_tercero:
            status += f" - Asociado: {self.operador_crediticio_asociado_al_tercero}"

        return f"{self.tercero} - {status}"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls):
        from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp

        return [
            ExportarColumnaProp(llave="id", titulo="ID"),
            ExportarColumnaProp(llave="created_at", titulo="Fecha Creación"),
            ExportarColumnaProp(llave="updated_at", titulo="Fecha Actualización"),
        ]

    @classmethod
    def obtener_campos_importar(cls):
        from ewoa.core.models.mixins import CampoDescripcionTipoImportar

        return [
            CampoDescripcionTipoImportar(llave="id", titulo="ID", tipo=int),
        ]


@auditlog.register()
class TerceroDato(CreateUpdateMixin):
    tercero = models.ForeignKey(
        to=Tercero,
        on_delete=models.CASCADE,
        verbose_name=_("tercero"),
        related_name="datos_tercero",
        db_index=True,
    )
    dato = models.CharField(_("dato"), max_length=100)
    valor_texto = models.CharField(
        _("valor texto"), max_length=250, blank=True, null=True
    )
    valor_numerico = models.IntegerField(_("valor numérico"), blank=True, null=True)
    valor_booleano = models.BooleanField(_("valor booleano"), blank=True, null=True)

    class Meta:
        app_label = "common"
        ordering = ["dato"]
        verbose_name = _("dato tercero")
        verbose_name_plural = _("datos tercero")
        unique_together = ("tercero", "dato")

    def __str__(self):
        valor = self.obtener_valor()
        return f"{self.dato}: {valor}"

    @property
    def display_name(self) -> str:
        return str(self)

    def obtener_valor(self):
        """Retorna el valor del dato según su tipo"""
        if self.valor_texto is not None:
            return self.valor_texto
        elif self.valor_numerico is not None:
            return self.valor_numerico
        elif self.valor_booleano is not None:
            return "Sí" if self.valor_booleano else "No"
        return "Sin valor"

    @classmethod
    def obtener_columnas_exportar(cls):
        from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp

        return [
            ExportarColumnaProp(llave="id", titulo="ID"),
            ExportarColumnaProp(llave="created_at", titulo="Fecha Creación"),
            ExportarColumnaProp(llave="updated_at", titulo="Fecha Actualización"),
        ]

    @classmethod
    def obtener_campos_importar(cls):
        from ewoa.core.models.mixins import CampoDescripcionTipoImportar

        return [
            CampoDescripcionTipoImportar(llave="id", titulo="ID", tipo=int),
        ]


@auditlog.register()
class TerceroDireccionDespacho(CreateUpdateMixin):
    tercero = models.ForeignKey(
        to=Tercero,
        on_delete=models.CASCADE,
        verbose_name=_("tercero"),
        related_name="direcciones_despacho",
        db_index=True,
    )
    numero_direccion = models.SmallIntegerField(_("número dirección"))
    ciudad = models.ForeignKey(
        to=Ciudad,
        on_delete=models.RESTRICT,
        verbose_name=_("ciudad"),
    )
    direccion = models.CharField(_("dirección"), max_length=150, blank=True, null=True)
    telefono = models.CharField(_("teléfono"), max_length=30, blank=True, null=True)

    class Meta:
        app_label = "common"
        ordering = ["numero_direccion"]
        verbose_name = _("dirección despacho tercero")
        verbose_name_plural = _("direcciones despacho tercero")
        unique_together = ("tercero", "numero_direccion")

    def __str__(self):
        direccion_str = f" - {self.direccion}" if self.direccion else ""
        telefono_str = f" ({self.telefono})" if self.telefono else ""
        return f"Dirección #{self.numero_direccion}{direccion_str}{telefono_str}"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_siguiente_numero_direccion(cls, tercero):
        """Obtiene el siguiente número de dirección disponible para un tercero"""
        ultimo_numero = cls.objects.filter(tercero=tercero).aggregate(
            max_numero=models.Max("numero_direccion")
        )["max_numero"]
        return (ultimo_numero or 0) + 1

    def clean(self):
        """Validaciones del modelo"""
        super().clean()

        # El número de dirección debe ser mayor a 0
        if self.numero_direccion <= 0:
            raise ValidationError(_("El número de dirección debe ser mayor a 0."))

        # Verificar que no exista otro registro con el mismo número para el mismo tercero
        if self.pk:  # Si es una actualización
            existing = TerceroDireccionDespacho.objects.filter(
                tercero=self.tercero, numero_direccion=self.numero_direccion
            ).exclude(pk=self.pk)
        else:  # Si es una creación
            existing = TerceroDireccionDespacho.objects.filter(
                tercero=self.tercero, numero_direccion=self.numero_direccion
            )

        if existing.exists():
            raise ValidationError(
                _("Ya existe una dirección con el número %(numero)s para este tercero.")
                % {"numero": self.numero_direccion}
            )

    def save(self, *args, **kwargs):
        self.clean()
        self.numero_direccion = self.obtener_siguiente_numero_direccion(self.tercero)
        super().save(*args, **kwargs)

    @classmethod
    def obtener_columnas_exportar(cls):
        from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp

        return [
            ExportarColumnaProp(llave="id", titulo="ID"),
            ExportarColumnaProp(llave="created_at", titulo="Fecha Creación"),
            ExportarColumnaProp(llave="updated_at", titulo="Fecha Actualización"),
        ]

    @classmethod
    def obtener_campos_importar(cls):
        from ewoa.core.models.mixins import CampoDescripcionTipoImportar

        return [
            CampoDescripcionTipoImportar(llave="id", titulo="ID", tipo=int),
        ]


class DianResponsabilidad(CodigoDescripcionActivoModel):
    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    faclatam_id = models.IntegerField(_("id faclatam"), blank=True, null=True)

    class Meta:
        app_label = "common"
        verbose_name = _("responsabilidad dian")
        verbose_name_plural = _("responsabilidades dian")


@auditlog.register()
class TerceroResponsabilidadDian(CreateUpdateMixin):
    tercero = models.ForeignKey(
        to=Tercero,
        on_delete=models.CASCADE,
        verbose_name=_("tercero"),
        related_name="responsabilidades_dian",
        db_index=True,
    )
    responsabilidad = models.ForeignKey(
        to=DianResponsabilidad,
        on_delete=models.RESTRICT,
        verbose_name=_("responsabilidad"),
        related_name="terceros",
    )

    class Meta:
        app_label = "common"
        ordering = ["responsabilidad__codigo"]
        verbose_name = _("responsabilidad dian tercero")
        verbose_name_plural = _("responsabilidades dian tercero")
        unique_together = ("tercero", "responsabilidad")

    def __str__(self):
        return f"{self.tercero} - {self.responsabilidad}"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls):
        from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp

        return [
            ExportarColumnaProp(llave="id", titulo="ID"),
            ExportarColumnaProp(llave="created_at", titulo="Fecha Creación"),
            ExportarColumnaProp(llave="updated_at", titulo="Fecha Actualización"),
        ]

    @classmethod
    def obtener_campos_importar(cls):
        from ewoa.core.models.mixins import CampoDescripcionTipoImportar

        return [
            CampoDescripcionTipoImportar(llave="id", titulo="ID", tipo=int),
        ]


class DianTipoDeImpuesto(CodigoDescripcionModel):
    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    nombre = models.CharField(_("nombre"), max_length=50, blank=False, null=False)
    faclatam_id = models.IntegerField(_("id faclatam"), blank=True, null=True)

    class Meta:
        app_label = "common"
        verbose_name = _("tipo de impuesto dian")
        verbose_name_plural = _("tipos de impuesto dian")


class TerceroTipoDeImpuestoDian(CreateUpdateMixin):
    tercero = models.ForeignKey(
        to=Tercero,
        on_delete=models.CASCADE,
        verbose_name=_("tercero"),
        related_name="tipos_de_impuesto_dian",
        db_index=True,
    )
    tipo_de_impuesto = models.ForeignKey(
        to=DianTipoDeImpuesto,
        on_delete=models.RESTRICT,
        verbose_name=_("tipo de impuesto dian"),
        related_name="terceros",
    )

    class Meta:
        app_label = "common"
        ordering = ["tipo_de_impuesto__codigo"]
        verbose_name = _("tipo de impuesto dian tercero")
        verbose_name_plural = _("tipos de impuesto dian tercero")
        unique_together = ("tercero", "tipo_de_impuesto")

    def __str__(self):
        return f"{self.tercero} - {self.tipo_de_impuesto}"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls):
        from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp

        return [
            ExportarColumnaProp(llave="id", titulo="ID"),
            ExportarColumnaProp(llave="created_at", titulo="Fecha Creación"),
            ExportarColumnaProp(llave="updated_at", titulo="Fecha Actualización"),
        ]

    @classmethod
    def obtener_campos_importar(cls):
        from ewoa.core.models.mixins import CampoDescripcionTipoImportar

        return [
            CampoDescripcionTipoImportar(llave="id", titulo="ID", tipo=int),
        ]


@auditlog.register()
class TerceroContrato(CreateUpdateMixin):
    tercero = models.ForeignKey(
        to=Tercero,
        on_delete=models.CASCADE,
        verbose_name=_("tercero"),
        related_name="contratos",
        db_index=True,
    )
    contrato = models.CharField(_("contrato"), max_length=50)
    fecha = models.DateField(_("fecha"))
    descripcion = models.CharField(
        _("descripción"), max_length=250, blank=True, null=True
    )
    activo = models.BooleanField(_("activo"), default=True)
    pactado_con_aiu = models.BooleanField(_("pactado con aiu"), default=False)
    porcentaje_administracion = models.DecimalField(
        _("porcentaje administración"), max_digits=15, decimal_places=4, default=0.0000
    )
    porcentaje_imprevistos = models.DecimalField(
        _("porcentaje imprevistos"), max_digits=15, decimal_places=4, default=0.0000
    )
    porcentaje_utilidad = models.DecimalField(
        _("porcentaje utilidad"), max_digits=15, decimal_places=4, default=0.0000
    )
    observaciones = models.TextField(_("observaciones"), blank=True, null=True)

    class Meta:
        app_label = "common"
        ordering = ["-fecha", "contrato"]
        verbose_name = _("contrato tercero")
        verbose_name_plural = _("contratos tercero")
        db_table = "ttp_tercero_contrato"

    def __str__(self):
        fecha_str = self.fecha.strftime("%d/%m/%Y") if self.fecha else ""
        return f"{self.contrato} - {fecha_str}"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls):
        from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp

        return [
            ExportarColumnaProp(llave="id", titulo="ID"),
            ExportarColumnaProp(llave="created_at", titulo="Fecha Creación"),
            ExportarColumnaProp(llave="updated_at", titulo="Fecha Actualización"),
        ]

    @classmethod
    def obtener_campos_importar(cls):
        from ewoa.core.models.mixins import CampoDescripcionTipoImportar

        return [
            CampoDescripcionTipoImportar(llave="id", titulo="ID", tipo=int),
        ]


@auditlog.register()
class PapeleraTercero(DescripcionCreateUpdateMixin):
    deleted_at = models.DateTimeField(_("fecha eliminación"), auto_now_add=True)
    deleted_by = models.CharField(
        _("eliminado por"), max_length=100, blank=True, null=True
    )
    tercero = models.IntegerField(_("tercero id"), null=True, blank=True)
    identificacion = models.CharField(_("identificacion"), max_length=20, unique=True)
    digito_verificacion = models.CharField(
        _("digito verificacion"), max_length=1, blank=True, null=True
    )
    nombre_1 = models.CharField(_("nombre 1"), max_length=100, blank=True, null=True)
    nombre_2 = models.CharField(_("nombre 2"), max_length=100, blank=True, null=True)
    apellido_1 = models.CharField(
        _("apellido 1"), max_length=100, blank=True, null=True
    )
    apellido_2 = models.CharField(
        _("apellido 2"), max_length=100, blank=True, null=True
    )
    tipo_identificacion = models.ForeignKey(
        to=TipoDeIdentificacion,
        on_delete=models.PROTECT,
        verbose_name=_("tipo de identificación"),
    )
    tipo_tercero = models.ForeignKey(
        to=TipoTercero,
        on_delete=models.PROTECT,
        verbose_name=_("tipo de tercero"),
        null=True,
        blank=True,
    )
    centro_costo = models.ForeignKey(
        to=CentroDeCosto,
        on_delete=models.PROTECT,
        verbose_name=_("centro de costo"),
        null=True,
        blank=True,
    )
    vendedor = models.ForeignKey(
        to=Vendedores,
        on_delete=models.PROTECT,
        verbose_name=_("vendedor"),
        null=True,
        blank=True,
    )
    ciudad = models.ForeignKey(
        to=Ciudad,
        on_delete=models.PROTECT,
        verbose_name=_("ciudad"),
        null=True,
        blank=True,
    )
    forma_de_pago_predeterminada = models.ForeignKey(
        to="inventory.FormaDePago",
        on_delete=models.PROTECT,
        verbose_name=_("forma de pago predeterminada"),
        related_name="papelera_terceros_predeterminada",
        null=True,
        blank=True,
    )
    forma_de_pago_proveedor = models.ForeignKey(
        to="inventory.FormaDePago",
        on_delete=models.PROTECT,
        verbose_name=_("forma de pago proveedor"),
        related_name="papelera_terceros_proveedor",
        null=True,
        blank=True,
    )
    responsable_de_iva = models.BooleanField(_("responsable de IVA"), default=False)
    actividad_economica = models.ForeignKey(
        to=ActividadEconomica,
        on_delete=models.PROTECT,
        verbose_name=_("actividad económica"),
        null=True,
        blank=True,
    )
    es_cliente = models.BooleanField(_("es cliente"), default=False)
    es_proveedor = models.BooleanField(_("es proveedor"), default=False)
    es_declarante = models.BooleanField(_("es declarante"), default=False)
    pagina_web = models.CharField(_("pagina web"), max_length=50, blank=True, null=True)
    naturaleza_juridica = models.CharField(
        _("naturaleza juridica"),
        max_length=1,
        choices=NaturalezaJuridica.choices,
        default=NaturalezaJuridica.NATURAL,
    )
    autorretenedor_en_compra = models.CharField(
        _("autoretenedor en compra"),
        max_length=1,
        choices=SiNo.choices,
        default=SiNo.NO,
    )
    agente_retenedor_en_venta = models.CharField(
        _("agente retenedor en venta"),
        max_length=1,
        choices=SiNo.choices,
        default=SiNo.NO,
    )
    observaciones = models.CharField(_("observaciones"), max_length=200, blank=True)
    direccion = models.CharField(_("direccion"), max_length=200, blank=True, null=True)
    contacto = models.CharField(_("contacto"), max_length=100, blank=True, null=True)
    etiquetas = models.ManyToManyField(
        to=Etiqueta,
        verbose_name=_("etiquetas"),
        related_name="papelera_terceros_etiqueta",
    )

    class Meta:
        app_label = "common"
        ordering = [
            "-deleted_at",
            "nombre_1",
            "apellido_1",
        ]
        verbose_name = _("papelera tercero")
        verbose_name_plural = _("papelera terceros")

    def obtener_columnas_exportar(self):
        """Obtener columnas para exportar"""
        return [
            "id",
            "identificacion",
            "nombre_1",
            "apellido_1",
            "deleted_at",
            "deleted_by",
        ]

    def obtener_campos_importar(self):
        """Obtener campos para importar"""
        return ["identificacion", "nombre_1", "apellido_1"]


@auditlog.register()
class PapeleraTerceroTelefono(CreateUpdateMixin):
    """Modelo de papelera para teléfonos de terceros"""

    deleted_at = models.DateTimeField(_("fecha eliminación"), auto_now_add=True)
    deleted_by = models.CharField(
        _("eliminado por"), max_length=100, blank=True, null=True
    )
    tercero_telefono = models.IntegerField(
        _("tercero teléfono id"), null=True, blank=True
    )
    tercero = models.IntegerField(_("tercero id"), null=True, blank=True)
    telefono = models.CharField(_("teléfono"), max_length=50, blank=True, null=True)
    etiqueta = models.CharField(_("etiqueta"), max_length=50, blank=True, null=True)
    es_whatsapp = models.BooleanField(_("es whatsapp"), default=False)

    class Meta:
        app_label = "common"
        ordering = ["-deleted_at", "telefono"]
        verbose_name = _("papelera tercero teléfono")
        verbose_name_plural = _("papelera tercero teléfonos")

    def obtener_columnas_exportar(self):
        """Obtener columnas para exportar"""
        return ["id", "tercero", "telefono", "etiqueta", "es_whatsapp", "deleted_at"]

    def obtener_campos_importar(self):
        """Obtener campos para importar"""
        return ["tercero", "telefono", "etiqueta"]


@auditlog.register()
class PapeleraTerceroEmail(CreateUpdateMixin):
    """Modelo de papelera para emails de terceros"""

    deleted_at = models.DateTimeField(_("fecha eliminación"), auto_now_add=True)
    deleted_by = models.CharField(
        _("eliminado por"), max_length=100, blank=True, null=True
    )
    tercero_email = models.IntegerField(_("tercero email id"), null=True, blank=True)
    tercero = models.IntegerField(_("tercero id"), null=True, blank=True)
    email = models.EmailField(_("email"), blank=True, null=True)
    envio_informes = models.BooleanField(_("envío informes"), default=False)
    envio_factura_electronica = models.BooleanField(
        _("envío factura electrónica"), default=False
    )
    notificacion_resolucion = models.BooleanField(
        _("notificación resolución"), default=False
    )
    notificacion_certificado_digital = models.BooleanField(
        _("notificación certificado digital"), default=False
    )
    notificacion_folio = models.BooleanField(_("notificación folio"), default=False)
    notificacion_cartera = models.BooleanField(_("notificación cartera"), default=False)

    class Meta:
        app_label = "common"
        ordering = ["-deleted_at", "email"]
        verbose_name = _("papelera tercero email")
        verbose_name_plural = _("papelera tercero emails")

    def obtener_columnas_exportar(self):
        """Obtener columnas para exportar"""
        return ["id", "tercero", "email", "envio_informes", "deleted_at"]

    def obtener_campos_importar(self):
        """Obtener campos para importar"""
        return ["tercero", "email", "envio_informes"]


@auditlog.register()
class PapeleraTerceroDireccionDespacho(CreateUpdateMixin):
    """Modelo de papelera para direcciones de despacho de terceros"""

    deleted_at = models.DateTimeField(_("fecha eliminación"), auto_now_add=True)
    deleted_by = models.CharField(
        _("eliminado por"), max_length=100, blank=True, null=True
    )
    tercero_direccion = models.IntegerField(
        _("tercero dirección id"), null=True, blank=True
    )
    tercero = models.IntegerField(_("tercero id"), null=True, blank=True)
    numero_direccion = models.PositiveIntegerField(_("número dirección"), default=1)
    ciudad = models.ForeignKey(
        to=Ciudad,
        on_delete=models.PROTECT,
        verbose_name=_("ciudad"),
        null=True,
        blank=True,
    )
    direccion = models.CharField(_("dirección"), max_length=200, blank=True, null=True)
    telefono = models.CharField(_("teléfono"), max_length=50, blank=True, null=True)

    class Meta:
        app_label = "common"
        ordering = ["-deleted_at", "numero_direccion"]
        verbose_name = _("papelera tercero dirección despacho")
        verbose_name_plural = _("papelera tercero direcciones despacho")

    def obtener_columnas_exportar(self):
        """Obtener columnas para exportar"""
        return ["id", "tercero", "numero_direccion", "direccion", "deleted_at"]

    def obtener_campos_importar(self):
        """Obtener campos para importar"""
        return ["tercero", "numero_direccion", "direccion"]


@auditlog.register()
class PapeleraTerceroDato(CreateUpdateMixin):
    """Modelo de papelera para datos adicionales de terceros"""

    deleted_at = models.DateTimeField(_("fecha eliminación"), auto_now_add=True)
    deleted_by = models.CharField(
        _("eliminado por"), max_length=100, blank=True, null=True
    )
    tercero_dato = models.IntegerField(_("tercero dato id"), null=True, blank=True)
    tercero = models.IntegerField(_("tercero id"), null=True, blank=True)
    dato = models.CharField(_("dato"), max_length=100, blank=True, null=True)
    valor_texto = models.CharField(
        _("valor texto"), max_length=200, blank=True, null=True
    )
    valor_numerico = models.DecimalField(
        _("valor numérico"), max_digits=12, decimal_places=4, null=True, blank=True
    )
    valor_booleano = models.BooleanField(_("valor booleano"), null=True, blank=True)

    class Meta:
        app_label = "common"
        ordering = ["-deleted_at", "dato"]
        verbose_name = _("papelera tercero dato")
        verbose_name_plural = _("papelera tercero datos")

    def obtener_columnas_exportar(self):
        """Obtener columnas para exportar"""
        return ["id", "tercero", "dato", "valor_texto", "deleted_at"]

    def obtener_campos_importar(self):
        """Obtener campos para importar"""
        return ["tercero", "dato", "valor_texto"]


@auditlog.register()
class PapeleraTerceroResponsabilidadDian(CreateUpdateMixin):
    """Modelo de papelera para responsabilidades DIAN de terceros"""

    deleted_at = models.DateTimeField(_("fecha eliminación"), auto_now_add=True)
    deleted_by = models.CharField(
        _("eliminado por"), max_length=100, blank=True, null=True
    )
    tercero_responsabilidad = models.IntegerField(
        _("tercero responsabilidad id"), null=True, blank=True
    )
    tercero = models.IntegerField(_("tercero id"), null=True, blank=True)
    responsabilidad = models.ForeignKey(
        to=DianResponsabilidad,
        on_delete=models.PROTECT,
        verbose_name=_("responsabilidad"),
        null=True,
        blank=True,
    )

    class Meta:
        app_label = "common"
        ordering = ["-deleted_at", "responsabilidad"]
        verbose_name = _("papelera tercero responsabilidad dian")
        verbose_name_plural = _("papelera tercero responsabilidades dian")

    def obtener_columnas_exportar(self):
        """Obtener columnas para exportar"""
        return ["id", "tercero", "responsabilidad", "deleted_at"]

    def obtener_campos_importar(self):
        """Obtener campos para importar"""
        return ["tercero", "responsabilidad"]


@auditlog.register()
class PapeleraTerceroTipoDeImpuestoDian(CreateUpdateMixin):
    """Modelo de papelera para tipos de impuesto DIAN de terceros"""

    deleted_at = models.DateTimeField(_("fecha eliminación"), auto_now_add=True)
    deleted_by = models.CharField(
        _("eliminado por"), max_length=100, blank=True, null=True
    )
    tercero_tipo_impuesto = models.IntegerField(
        _("tercero tipo impuesto id"), null=True, blank=True
    )
    tercero = models.IntegerField(_("tercero id"), null=True, blank=True)
    tipo_de_impuesto = models.ForeignKey(
        to=DianTipoDeImpuesto,
        on_delete=models.PROTECT,
        verbose_name=_("tipo de impuesto"),
        null=True,
        blank=True,
    )

    class Meta:
        app_label = "common"
        ordering = ["-deleted_at", "tipo_de_impuesto"]
        verbose_name = _("papelera tercero tipo de impuesto dian")
        verbose_name_plural = _("papelera tercero tipos de impuesto dian")

    def obtener_columnas_exportar(self):
        """Obtener columnas para exportar"""
        return ["id", "tercero", "tipo_de_impuesto", "deleted_at"]

    def obtener_campos_importar(self):
        """Obtener campos para importar"""
        return ["tercero", "tipo_de_impuesto"]


@auditlog.register()
class PapeleraTerceroContrato(CreateUpdateMixin):
    """Modelo de papelera para contratos de terceros"""

    deleted_at = models.DateTimeField(_("fecha eliminación"), auto_now_add=True)
    deleted_by = models.CharField(
        _("eliminado por"), max_length=100, blank=True, null=True
    )
    tercero_contrato = models.IntegerField(
        _("tercero contrato id"), null=True, blank=True
    )
    tercero = models.IntegerField(_("tercero id"), null=True, blank=True)
    contrato = models.CharField(_("contrato"), max_length=100, blank=True, null=True)
    fecha = models.DateField(_("fecha"), null=True, blank=True)
    descripcion = models.CharField(
        _("descripción"), max_length=200, blank=True, null=True
    )
    activo = models.BooleanField(_("activo"), default=True)
    pactado_con_aiu = models.BooleanField(_("pactado con AIU"), default=False)
    porcentaje_administracion = models.DecimalField(
        _("porcentaje administración"), max_digits=5, decimal_places=4, default=0.0000
    )
    porcentaje_imprevistos = models.DecimalField(
        _("porcentaje imprevistos"), max_digits=5, decimal_places=4, default=0.0000
    )
    porcentaje_utilidad = models.DecimalField(
        _("porcentaje utilidad"), max_digits=5, decimal_places=4, default=0.0000
    )
    observaciones = models.CharField(
        _("observaciones"), max_length=200, blank=True, null=True
    )

    class Meta:
        app_label = "common"
        ordering = ["-deleted_at", "contrato"]
        verbose_name = _("papelera tercero contrato")
        verbose_name_plural = _("papelera tercero contratos")

    def obtener_columnas_exportar(self):
        """Obtener columnas para exportar"""
        return ["id", "tercero", "contrato", "fecha", "deleted_at"]

    def obtener_campos_importar(self):
        """Obtener campos para importar"""
        return ["tercero", "contrato", "fecha"]


class NomenclaturaDireccionesDian(CodigoDescripcionModel):
    """Modelo para la nomenclatura de direcciones DIAN"""

    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )

    class Meta:
        app_label = "common"
        verbose_name = _("nomenclatura dirección dian")
        verbose_name_plural = _("nomenclaturas direcciones dian")
        ordering = ["codigo"]
        db_table = "ttp_nomenclatura_direccion_dian"
        indexes = [
            models.Index(fields=["codigo"]),
            models.Index(fields=["descripcion"]),
        ]

    def __str__(self):
        return f"{self.codigo} - {self.descripcion}"

    def __repr__(self):
        return f"NomenclaturaDireccionesDian(codigo={self.codigo}, descripcion={self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls):
        return [
            ExportarColumnaProp(llave="codigo", titulo="Código"),
            ExportarColumnaProp(llave="descripcion", titulo="Descripción"),
        ]

    @classmethod
    def obtener_campos_importar(cls):
        return [
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Descripción", tipo=str
            ),
        ]
