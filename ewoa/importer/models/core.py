from typing import Any, Dict, Optional, Type

from django.contrib.auth import get_user_model
from django.core.exceptions import ObjectDoesNotExist
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.utils.translation import gettext_lazy as _

from ewoa.common.models import vendedor

User = get_user_model()
from ewoa.common.models.actividad_economica import ActividadEconomica
from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.models.pais import Ciudad, Pais, Region
from ewoa.common.models.periodo import Periodo
from ewoa.common.models.regimen import Regimen
from ewoa.common.models.tercero import (
    NaturalezaJuridica,
    Tercero,
    TipoDeIdentificacion,
    TipoTercero,
)
from ewoa.core.models.concepto import Concepto
from ewoa.core.models.condicion_pago import CondicionPago
from ewoa.core.models.disenio import Disenio
from ewoa.core.models.mixins import ModeloImportableExportable
from ewoa.core.models.suscriptor import (
    EstadoSuscriptorChoices,
    Suscriptor,
    SuscriptorContacto,
    SuscriptorEmpresa,
    SuscriptorRestriccion,
)
from ewoa.core.models.unidad_medida import UnidadDeMedida
from ewoa.core.utils.validators import validar_descripcion
from ewoa.importer.utils import ForeignKeyTables, load_foreign_key
from ewoa.inventory.errors.errores_tarifa_iva import (
    TasaImpuestoDuplicateError,
    TasaImpuestoValidationError,
)
from ewoa.inventory.models.grupo import Grupo, Subgrupo
from ewoa.inventory.models.tasa_impuestos import (
    DianIbuaImpuesto,
    DianIbuaTarifa,
    DianIcuiTarifa,
    DianTarifaInc,
    DianTarifaIva,
)
from ewoa.inventory.models.tipo_inventario import TipoDeInventario
from ewoa.inventory.services.tarifa_iva_services import TasaImpuestoService

from .interface import ImportModelInterface


class ImportarCoreGrupo(ImportModelInterface):
    descripcion = models.CharField(max_length=300, unique=True)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarCoreGrupo({self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return Grupo

    def load_instance(self) -> models.Model:
        return self.destination_model().objects.get(descripcion=self.descripcion)

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "descripcion": self.descripcion,
        }


class ImportarCoreSubgrupo(ImportModelInterface):
    descripcion = models.CharField(
        _("descripción"),
        max_length=250,
        null=False,
        blank=False,
        validators=[validar_descripcion],
    )

    grupo_descripcion = models.CharField(
        max_length=250,
        null=False,
        blank=False,
        validators=[validar_descripcion],
    )

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarCoreSubgrupo({self.grupo_descripcion} - {self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return Subgrupo

    def load_instance(self) -> models.Model:
        return self.destination_model().objects.get(descripcion=self.descripcion)

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "grupo": load_foreign_key(
                ForeignKeyTables.CoreGroup,
                self.grupo_descripcion,
                required=True,
            ),
            "descripcion": self.descripcion,
        }


class ImportarCoreCentroCosto(ImportModelInterface):
    descripcion = models.CharField(max_length=250, unique=True, null=False, blank=False)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarCoreCentroCosto({self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return CentroDeCosto

    def load_instance(self) -> ModeloImportableExportable:
        return self.destination_model().objects.get(descripcion=self.descripcion)

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "descripcion": self.descripcion,
        }


class ImportarCoreCiudad(ImportModelInterface):
    descripcion = models.CharField(max_length=250, unique=True)
    region_descripcion = models.CharField(max_length=250, blank=True)
    codigo_dane = models.CharField(max_length=20, blank=True, null=True)
    faclatam_id = models.IntegerField(
        validators=[MinValueValidator(1)], null=True, blank=True
    )

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarCoreCiudad({self.descripcion} - {self.region_descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return Ciudad

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "descripcion": self.descripcion,
            "region": load_foreign_key(
                ForeignKeyTables.CoreRegion,
                self.region_descripcion,
                required=True,
            ),
            "codigo_dane": self.codigo_dane,
            "faclatam_id": self.faclatam_id,
        }

    def load_instance(self) -> ModeloImportableExportable:
        return self.destination_model().objects.get(descripcion=self.descripcion)


class ImportarCoreConcepto(ImportModelInterface):
    codigo = models.CharField(max_length=100, unique=True)
    descripcion = models.CharField(max_length=300, unique=True)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarCoreConcepto({self.codigo} - {self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return Concepto

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        from ewoa.importer.codigo_auto import codigo_efectivo_desde_staging

        return {
            "codigo": codigo_efectivo_desde_staging(self.codigo),
            "descripcion": self.descripcion,
        }


class ImportarCoreCondicionPago(ImportModelInterface):
    codigo = models.CharField(max_length=100, unique=True)
    descripcion = models.CharField(max_length=300, unique=True)
    dias = models.PositiveSmallIntegerField(_("días"), default=0)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarCoreCondicionPago({self.codigo} - {self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return CondicionPago

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        from ewoa.importer.codigo_auto import codigo_efectivo_desde_staging

        return {
            "codigo": codigo_efectivo_desde_staging(self.codigo),
            "descripcion": self.descripcion,
            "dias": self.dias,
        }


class ImportarCorePais(ImportModelInterface):
    descripcion = models.CharField(max_length=250, unique=True)
    codigo_dane = models.CharField(
        max_length=3,
        null=True,
        blank=True,
    )
    codigo_iso = models.CharField(
        max_length=2,
        null=True,
        blank=True,
    )
    faclatam_id = models.IntegerField(
        validators=[MinValueValidator(1)], null=True, blank=True
    )

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarCorePais({self.descripcion} - {self.codigo_dane} - {self.codigo_iso} - {self.faclatam_id})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return Pais

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        campos: Dict[str, Any] = {"descripcion": self.descripcion}
        if self.codigo_dane and str(self.codigo_dane).strip():
            campos["codigo_dane"] = str(self.codigo_dane).strip()
        if self.codigo_iso and str(self.codigo_iso).strip():
            campos["codigo_iso"] = str(self.codigo_iso).strip()
        if self.faclatam_id is not None:
            campos["faclatam_id"] = self.faclatam_id
        return campos

    def load_instance(self) -> ModeloImportableExportable:
        return self.destination_model().objects.get(descripcion=self.descripcion)

    def add_or_create(
        self, only_create: bool = False, save_import_instance: bool = True
    ):
        from django.db import transaction

        if not self.descripcion or not str(self.descripcion).strip():
            raise ValueError(
                "[CAMPO:descripcion] 'Descripción' es obligatorio y no puede estar vacío."
            )

        if self.codigo_dane and len(str(self.codigo_dane).strip()) > 3:
            raise ValueError(
                "[CAMPO:codigo_dane] 'Código DANE' admite máximo 3 caracteres."
            )

        if self.codigo_iso and len(str(self.codigo_iso).strip()) > 2:
            raise ValueError(
                "[CAMPO:codigo_iso] 'Código ISO' admite máximo 2 caracteres."
            )

        if self.faclatam_id is not None and self.faclatam_id < 1:
            raise ValueError(
                "[CAMPO:faclatam_id] 'ID Faclatam' debe ser un número entero mayor o igual a 1, "
                "o deje la celda vacía."
            )

        try:
            destination_instance = self.load_instance()
            raise self.FoundExistingInstance(
                f"[CAMPO:descripcion] Ya existe un país con descripción "
                f"'{self.descripcion}'."
            )
        except ObjectDoesNotExist:
            campos = self.obtener_campos_con_valor()
            with transaction.atomic():
                destination_instance = self.destination_model().objects.create(**campos)
                destination_instance.save()
        except self.FoundExistingInstance:
            raise
        finally:
            if save_import_instance:
                self.imported = True
                self.save()


class ImportarCoreTarifaIva(ImportModelInterface):
    descripcion = models.CharField(_("descripción"), max_length=250, unique=True)
    porcentaje = models.DecimalField(
        _("porcentaje"),
        max_digits=5,
        decimal_places=2,
        unique=True,
        validators=[MaxValueValidator(100), MinValueValidator(0)],
    )
    exento = models.BooleanField(_("es exento"), default=False)
    excluido = models.BooleanField(_("es excluido"), default=False)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarCoreTarifaIva(Tarifa que representa {self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return DianTarifaIva

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "descripcion": self.descripcion,
            "porcentaje": self.porcentaje,
            "exento": self.exento,
            "excluido": self.excluido,
        }

    def load_instance(self) -> ModeloImportableExportable:
        return self.destination_model().objects.get(descripcion=self.descripcion)

    def add_or_create(
        self, only_create: bool = False, save_import_instance: bool = True
    ):
        """Sobrescribe add_or_create para agregar validaciones de negocio."""

        try:
            destination_instance = self.load_instance()
            # Si encontramos una instancia existente, siempre es un error
            raise self.FoundExistingInstance(f"Ya existe: {destination_instance}")
        except ObjectDoesNotExist:
            # Solo crear si no existe
            campos = self.obtener_campos_con_valor()

            # Validar que los campos requeridos no estén vacíos
            for key, value in campos.items():
                if key == "descripcion" and (not value or str(value).strip() == ""):
                    raise ValueError(
                        f"El campo '{key}' es requerido y no puede estar vacío"
                    )

            # Validar usando las funciones del servicio (reutilizando código)
            try:
                # Validar reglas de porcentaje
                TasaImpuestoService.validate_porcentaje_rules(campos)
                TasaImpuestoService.validate_unique_porcentaje(campos)
            except TasaImpuestoValidationError as e:
                raise ValueError(str(e.message)) from e
            except TasaImpuestoDuplicateError as e:
                errors = e.detail.get("errors", [])
                if errors:
                    mensaje = errors[0].get("message", str(e.message))
                else:
                    mensaje = str(e.message)
                raise ValueError(mensaje) from e

            with transaction.atomic():
                destination_instance = self.destination_model().objects.create(**campos)
                destination_instance.save()
        except self.FoundExistingInstance:
            raise
        finally:
            if save_import_instance:
                self.imported = True
                self.save()


class ImportarCoreTarifaInc(ImportModelInterface):
    descripcion = models.CharField(_("descripción"), max_length=250, unique=True)
    porcentaje = models.DecimalField(
        _("porcentaje"),
        max_digits=5,
        decimal_places=2,
        unique=True,
        validators=[MaxValueValidator(100), MinValueValidator(0)],
    )

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarCoreTarifaInc(Tarifa que representa {self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return DianTarifaInc

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "descripcion": self.descripcion,
            "porcentaje": self.porcentaje,
        }

    def load_instance(self) -> ModeloImportableExportable:
        return self.destination_model().objects.get(descripcion=self.descripcion)


class ImportarCoreIbuaImpuesto(ImportModelInterface):
    descripcion = models.CharField(_("descripción"), max_length=250, unique=True)
    orden = models.SmallIntegerField(_("orden"), null=True, blank=True)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarCoreIbuaImpuesto(Tarifa que representa {self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return DianIbuaImpuesto

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        from ewoa.inventory.services.ibua_cabecera_services import IbuaCabeceraService

        campos = {
            "descripcion": self.descripcion,
        }

        # Si el orden está vacío o es 0, asignar automáticamente el siguiente disponible
        orden = self.orden
        if orden is None or orden == 0 or orden == "":
            # Obtener el siguiente orden disponible directamente
            orden = IbuaCabeceraService.get_next_orden()
        else:
            # Si el orden está especificado, verificar si ya existe y desplazar si es necesario
            data_temp = {"orden": orden}
            IbuaCabeceraService.handle_orden_assignment(data_temp)
            orden = data_temp["orden"]

        campos["orden"] = orden
        return campos

    def load_instance(self) -> ModeloImportableExportable:
        return self.destination_model().objects.get(descripcion=self.descripcion)


class ImportarCoreIbuaTarifa(ImportModelInterface):
    anio = models.SmallIntegerField(_("anio"), null=False, blank=False)
    ibua_rango_gramo_descripcion = models.CharField(max_length=100, unique=False)
    tarifa = models.DecimalField(
        _("tarifa"),
        decimal_places=2,
        max_digits=5,
        null=False,
        blank=False,
    )

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarCoreIbuaTarifa(Tarifa que representa {self.anio} - {self.ibua_rango_gramo_descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return DianIbuaTarifa

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "anio": self.anio,
            "ibua_rango_gramo": load_foreign_key(
                ForeignKeyTables.CoreIbuaImpuesto,
                self.ibua_rango_gramo_descripcion,
                required=True,
            ),
            "tarifa": self.tarifa,
        }

    def load_instance(self) -> ModeloImportableExportable:
        return self.destination_model().objects.get(
            anio=self.anio,
            ibua_rango_gramo=self.ibua_rango_gramo_descripcion,
        )


class ImportarCoreIcuiTarifa(ImportModelInterface):
    anio = models.SmallIntegerField(_("anio"), null=False, blank=False)
    tarifa = models.DecimalField(
        _("tarifa"),
        decimal_places=2,
        max_digits=5,
        null=False,
        blank=False,
    )

    class Meta:
        app_label = "importer"

    def __str__(self):
        return (
            f"ImportarCoreIcuiTarifa(Tarifa que representa {self.anio} - {self.tarifa})"
        )

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return DianIcuiTarifa

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "anio": self.anio,
            "tarifa": self.tarifa,
        }

    def load_instance(self) -> ModeloImportableExportable:
        return self.destination_model().objects.get(
            anio=self.anio,
        )


class ImportarUnidadMedida(ImportModelInterface):
    codigo = models.CharField(max_length=100, unique=True)
    descripcion = models.CharField(max_length=300, unique=True)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarUnidadMedida({self.codigo} - {self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return UnidadDeMedida

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        from ewoa.importer.codigo_auto import codigo_efectivo_desde_staging

        return {
            "codigo": codigo_efectivo_desde_staging(self.codigo),
            "descripcion": self.descripcion,
        }


class ImportarCoreRegion(ImportModelInterface):
    descripcion = models.CharField(max_length=250, unique=True)
    faclatam_id = models.IntegerField(
        validators=[MinValueValidator(1)], null=True, blank=True
    )
    pais_descripcion = models.CharField(max_length=250, blank=True)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarCoreRegion({self.descripcion} - {self.pais_descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return Region

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "descripcion": self.descripcion,
            "faclatam_id": self.faclatam_id,
            "pais": load_foreign_key(
                ForeignKeyTables.CorePais,
                self.pais_descripcion,
                required=True,
            ),
        }

    def load_instance(self) -> ModeloImportableExportable:
        return self.destination_model().objects.get(
            descripcion=self.descripcion,
        )


class ImportarCoreTipoDeIdentificacion(ImportModelInterface):
    codigo_dian = models.CharField(max_length=2)
    descripcion = models.CharField(max_length=250, unique=True)
    requiere_nombre_completo = models.BooleanField(
        _("requiere nombre completo"), default=True, null=False, blank=False
    )
    reportar_direccion = models.BooleanField(
        _("reportar dirección"), default=True, null=False, blank=False
    )
    faclatam_id = models.IntegerField(
        validators=[MinValueValidator(1)], null=True, blank=True
    )

    class Meta:
        app_label = "importer"

    def __str__(self):
        return (
            f"ImportarCoreTipoDeIdentificacion({self.codigo_dian} - {self.descripcion})"
        )

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return TipoDeIdentificacion

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "codigo_dian": self.codigo_dian,
            "descripcion": self.descripcion,
            "requiere_nombre_completo": self.requiere_nombre_completo,
            "reportar_direccion": self.reportar_direccion,
            "faclatam_id": self.faclatam_id,
        }

    def load_instance(self) -> ModeloImportableExportable:
        return self.destination_model().objects.get(
            descripcion=self.descripcion,
        )


class ImportarCoreTipoDeInventario(ImportModelInterface):
    descripcion = models.CharField(max_length=300, unique=True)
    activo = models.BooleanField(default=True)
    tipo_inventario = models.SmallIntegerField(default=0)
    controla_inventario = models.BooleanField(default=False)
    es_servicio = models.BooleanField(default=False)
    es_activo_fijo = models.BooleanField(default=False)
    es_insumo = models.BooleanField(default=False)
    es_producto_final = models.BooleanField(default=False)
    es_combo = models.BooleanField(default=False)
    concepto_compra = models.SmallIntegerField(default=0)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarCoreTipoDeInventario({self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return TipoDeInventario

    def load_instance(self) -> models.Model:
        return self.destination_model().objects.get(descripcion=self.descripcion)

    def add_or_create(
        self, only_create: bool = False, save_import_instance: bool = True
    ):
        from django.db import transaction

        from ewoa.importer.campos_defaults import normalizar_campos_para_create

        if not self.descripcion or not str(self.descripcion).strip():
            raise ValueError(
                "[CAMPO:descripcion] 'Descripción' es obligatorio y no puede estar vacío."
            )

        try:
            destination_instance = self.load_instance()
            raise self.FoundExistingInstance(
                f"[CAMPO:descripcion] Ya existe un tipo de inventario con descripción "
                f"'{self.descripcion}'."
            )
        except ObjectDoesNotExist:
            destination_model = self.destination_model()
            campos = normalizar_campos_para_create(
                destination_model, self.obtener_campos_con_valor()
            )
            with transaction.atomic():
                destination_instance = destination_model.objects.create(**campos)
                destination_instance.save()
        except self.FoundExistingInstance:
            raise
        finally:
            if save_import_instance:
                self.imported = True
                self.save()


class ImportarCoreTercero(ImportModelInterface):
    identificacion = models.CharField(_("identificacion"), max_length=100, unique=True)
    nombre_comercial = models.CharField(
        _("nombre comercial"), max_length=100, blank=True
    )
    nombre_legal = models.CharField(_("nombre legal"), max_length=100, blank=True)
    nombre_1 = models.CharField(_("primer nombre"), max_length=100, blank=True)
    nombre_2 = models.CharField(_("segundo nombre"), max_length=100, blank=True)
    apellido_1 = models.CharField(_("primer apellido"), max_length=100, blank=True)
    apellido_2 = models.CharField(_("segundo apellido"), max_length=100, blank=True)
    nombres = models.CharField(_("nombres"), max_length=100, blank=True)
    apellidos = models.CharField(_("apellidos"), max_length=100, blank=True)
    descripcion = models.CharField(
        _("descripción (legado)"), max_length=250, blank=True
    )
    prioridad = models.IntegerField(_("Prioridad"), blank=True, default=1)
    observaciones = models.CharField(_("observaciones"), max_length=200, blank=True)
    es_cliente = models.BooleanField(_("es cliente"), null=True, blank=True)
    es_proveedor = models.BooleanField(_("es proveedor"), null=True, blank=True)
    tipo_identificacion_codigo = models.CharField(
        _("tipo de identificación"), max_length=100
    )
    correo_electronico = models.CharField(
        _("correo electrónico"), max_length=200, blank=True
    )
    telefono = models.CharField(_("teléfono"), max_length=50, blank=True)
    ciudad_descripcion = models.CharField(_("ciudad"), max_length=250, blank=True)
    direccion = models.CharField(_("dirección"), max_length=200, blank=True)
    Region_codigo = models.CharField(_("Region"), max_length=100, blank=True, null=True)
    lista_descuento_codigo = models.CharField(
        _("lista de descuento"), max_length=100, blank=True, null=True
    )
    forma_de_pago_codigo = models.CharField(
        _("forma de pago"), max_length=100, blank=True, null=True
    )

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarCoreTercero({self.identificacion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return Tercero

    @staticmethod
    def _texto(valor: Any) -> str:
        return str(valor or "").strip()

    def _resolver_partes_nombre(self) -> tuple[str, str, str, str]:
        """Combina columnas nuevas (nombre_1..) y legado (nombres/apellidos)."""
        nombre_1 = self._texto(self.nombre_1)
        nombre_2 = self._texto(self.nombre_2)
        apellido_1 = self._texto(self.apellido_1)
        apellido_2 = self._texto(self.apellido_2)

        if not nombre_1 and self.nombres:
            partes = self._texto(self.nombres).split(maxsplit=1)
            nombre_1 = partes[0] if partes else ""
            if not nombre_2 and len(partes) > 1:
                nombre_2 = partes[1]

        if not apellido_1 and self.apellidos:
            partes = self._texto(self.apellidos).split(maxsplit=1)
            apellido_1 = partes[0] if partes else ""
            if not apellido_2 and len(partes) > 1:
                apellido_2 = partes[1]

        return nombre_1, nombre_2, apellido_1, apellido_2

    def _construir_descripcion(self) -> str:
        tipo = load_foreign_key(
            ForeignKeyTables.CoreTipoDeIdentificacion,
            self.tipo_identificacion_codigo,
            required=False,
        )
        nombre_1, nombre_2, apellido_1, apellido_2 = self._resolver_partes_nombre()
        partes = [p for p in (nombre_1, nombre_2, apellido_1, apellido_2) if p]
        if tipo and tipo.requiere_nombre_completo:
            return " ".join(partes)

        explicita = self._texto(self.descripcion)
        if explicita:
            return explicita

        legacy = self._texto(self.nombre_legal)
        if legacy:
            return legacy

        return " ".join(partes)

    def validar_campos_importacion(self) -> None:
        tipo = load_foreign_key(
            ForeignKeyTables.CoreTipoDeIdentificacion,
            self.tipo_identificacion_codigo,
            required=True,
        )
        nombre_1, _, apellido_1, _ = self._resolver_partes_nombre()

        if tipo.requiere_nombre_completo:
            if not nombre_1:
                raise ValueError(
                    "Debe indicar Primer Nombre cuando el tipo de identificación "
                    "requiere nombre completo."
                )
            if not apellido_1:
                raise ValueError(
                    "Debe indicar Primer Apellido cuando el tipo de identificación "
                    "requiere nombre completo."
                )
            return

        if not self._texto(self.descripcion):
            raise ValueError(
                "Debe indicar Razón Social cuando el tipo de identificación "
                "no requiere nombre completo."
            )

    def _sincronizar_datos_relacionados(self, tercero) -> None:
        from ewoa.common.models.tercero import TerceroEmail, TerceroTelefono

        telefono = self._texto(self.telefono)
        if telefono:
            TerceroTelefono.objects.get_or_create(
                tercero=tercero,
                telefono=telefono,
                defaults={"etiqueta": "Principal"},
            )

        correo = self._texto(self.correo_electronico)
        if correo:
            TerceroEmail.objects.update_or_create(
                tercero=tercero,
                email=correo,
                defaults={"envio_factura_electronica": True},
            )

    @classmethod
    def map_excel_header_aliases(cls) -> Dict[str, str]:
        """Encabezados de plantillas antiguas (no listados en obtener_campos_importar)."""
        return {
            "descripción": "descripcion",
            "razón social": "descripcion",
            "tipo de identificación": "tipo_identificacion_codigo",
            "tipo identificacion": "tipo_identificacion_codigo",
            "identificación": "identificacion",
            "identificacion": "identificacion",
            "primer nombre": "nombre_1",
            "razon social": "descripcion",
            "nombre legal": "descripcion",
            "nombres": "nombres",
            "apellidos": "apellidos",
            "correo electronico": "correo_electronico",
            "e-mail": "correo_electronico",
            "email": "correo_electronico",
            "teléfono": "telefono",
            "telefono": "telefono",
            "ciudad": "ciudad_descripcion",
            "dirección": "direccion",
            "direccion": "direccion",
            "region": "Region_codigo",
            "región": "Region_codigo",
            "departamento": "Region_codigo",
        }

    def add_or_create(
        self, only_create: bool = False, save_import_instance: bool = True
    ):
        """Crea o actualiza el tercero por identificación."""
        from django.db import IntegrityError

        from ewoa.importer.campos_defaults import normalizar_campos_para_create

        self.validar_campos_importacion()

        try:
            destination_instance = self.load_instance()
            if only_create:
                raise self.FoundExistingInstance(
                    f"[CAMPO:identificacion] Ya existe un tercero con identificación "
                    f"'{self.identificacion}'."
                )
            with transaction.atomic():
                campos = normalizar_campos_para_create(
                    self.destination_model(), self.obtener_campos_con_valor()
                )
                for name, value in campos.items():
                    if hasattr(destination_instance, name):
                        setattr(destination_instance, name, value)
                destination_instance.save()
                self._sincronizar_datos_relacionados(destination_instance)
        except ObjectDoesNotExist:
            destination_model = self.destination_model()
            campos = normalizar_campos_para_create(
                destination_model, self.obtener_campos_con_valor()
            )
            for bool_field in ("es_cliente", "es_proveedor"):
                if bool_field not in campos:
                    campos[bool_field] = False
            descripcion = campos.get("descripcion") or self._construir_descripcion()
            if not descripcion or not str(descripcion).strip():
                raise ValueError(
                    "No se pudo determinar la descripción del tercero. "
                    "Revise nombres o razón social según el tipo de identificación."
                )
            campos["descripcion"] = descripcion
            try:
                with transaction.atomic():
                    destination_instance = destination_model.objects.create(**campos)
                    destination_instance.save()
                    self._sincronizar_datos_relacionados(destination_instance)
            except IntegrityError as exc:
                if "descripcion" in str(exc).lower():
                    raise ValueError(
                        f'Ya existe otro tercero con la descripción "{campos.get("descripcion")}". '
                        f"Verifique nombres o use otra identificación."
                    ) from exc
                if "identificacion" in str(exc).lower():
                    raise ValueError(
                        f'Ya existe un tercero con identificación "{self.identificacion}".'
                    ) from exc
                raise
        except self.FoundExistingInstance:
            raise
        finally:
            if save_import_instance:
                self.imported = True
                self.save()

    def _bool_desde_excel(self, valor: Any) -> Optional[bool]:
        """None = celda vacía (no sobrescribir en actualización)."""
        if valor is None:
            return None
        if isinstance(valor, bool):
            return valor
        if isinstance(valor, (int, float)):
            return bool(valor)
        texto = str(valor).strip().lower()
        if not texto:
            return None
        return texto in ("1", "y", "yes", "si", "sí", "s", "true", "verdadero")

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        # Mapear nombres del modelo de importación a campos reales del modelo Tercero
        tipo = load_foreign_key(
            ForeignKeyTables.CoreTipoDeIdentificacion,
            self.tipo_identificacion_codigo,
            required=True,
        )
        campos = {
            "tipo_identificacion": tipo,
            "identificacion": self.identificacion,
            "naturaleza_juridica": (
                NaturalezaJuridica.NATURAL
                if tipo.requiere_nombre_completo
                else NaturalezaJuridica.JURIDICA
            ),
        }

        if self.observaciones:
            campos["observaciones"] = self.observaciones

        es_cliente = self._bool_desde_excel(self.es_cliente)
        if es_cliente is not None:
            campos["es_cliente"] = es_cliente

        es_proveedor = self._bool_desde_excel(self.es_proveedor)
        if es_proveedor is not None:
            campos["es_proveedor"] = es_proveedor

        nombre_1, nombre_2, apellido_1, apellido_2 = self._resolver_partes_nombre()
        if nombre_1:
            campos["nombre_1"] = nombre_1
        if nombre_2:
            campos["nombre_2"] = nombre_2
        if apellido_1:
            campos["apellido_1"] = apellido_1
        if apellido_2:
            campos["apellido_2"] = apellido_2

        descripcion = self._construir_descripcion()
        if descripcion:
            campos["descripcion"] = descripcion

        direccion = self._texto(self.direccion)
        if direccion:
            campos["direccion"] = direccion

        if self.ciudad_descripcion:
            ciudad = load_foreign_key(
                ForeignKeyTables.CoreCiudad,
                self.ciudad_descripcion,
                required=False,
                region_descripcion=self.Region_codigo or None,
            )
            if ciudad:
                campos["ciudad"] = ciudad

        return campos

    def load_instance(self) -> ModeloImportableExportable:
        return self.destination_model().objects.get(identificacion=self.identificacion)


class ImportarCoreDisenio(ImportModelInterface):
    codigo = models.CharField(_("código"), max_length=100, unique=True)
    descripcion = models.CharField(_("descripción"), max_length=300, unique=True)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"Collection({self.codigo} - {self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return Disenio

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        from ewoa.importer.codigo_auto import codigo_efectivo_desde_staging

        return {
            "codigo": codigo_efectivo_desde_staging(self.codigo),
            "descripcion": self.descripcion,
        }


class ImportarCoreSuscriptor(ImportModelInterface):
    identificacion = models.CharField(max_length=100, unique=True)
    nombre = models.CharField(max_length=100)
    email = models.EmailField(max_length=100)
    telefono = models.CharField(max_length=100)
    direccion = models.CharField(max_length=100)
    ciudad_codigo = models.CharField(max_length=100)
    codigo_postal = models.CharField(max_length=100)
    regimen_descripcion = models.CharField(max_length=100)
    actividad_economica_codigo = models.CharField(max_length=100)
    estado = models.IntegerField(
        default=EstadoSuscriptorChoices.ACTIVO, choices=EstadoSuscriptorChoices.choices
    )
    demo_activo = models.BooleanField(default=False)
    demo_fecha_inicio = models.DateField(null=True, blank=True)
    demo_fecha_fin = models.DateField(null=True, blank=True)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarCoreSuscriptor({self.identificacion} - {self.nombre})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return Suscriptor

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "identificacion": self.identificacion,
            "nombre": self.nombre,
            "email": self.email,
            "telefono": self.telefono,
            "direccion": self.direccion,
            "codigo_postal": self.codigo_postal,
            "regimen": load_foreign_key(
                ForeignKeyTables.CoreRegimen,
                self.regimen_descripcion,
            ),
            "ciudad": load_foreign_key(
                ForeignKeyTables.CoreCiudad,
                self.ciudad_codigo,
            ),
            "actividad_economica": load_foreign_key(
                ForeignKeyTables.CoreActividadEconomica,
                self.actividad_economica_codigo,
            ),
            "estado": self.estado,
            "demo_activo": self.demo_activo,
            "demo_fecha_inicio": self.demo_fecha_inicio,
            "demo_fecha_fin": self.demo_fecha_fin,
        }


class ImportarCoreRegimen(ImportModelInterface):
    descripcion = models.CharField(max_length=250, unique=True)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarCoreRegimen({self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return Regimen

    def load_instance(self) -> ModeloImportableExportable:
        return self.destination_model().objects.get(descripcion=self.descripcion)

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "descripcion": self.descripcion,
        }


class ImportarCoreActividadEconomica(ImportModelInterface):
    codigo = models.CharField(max_length=100, unique=True)
    descripcion = models.CharField(max_length=100, unique=True)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarCoreActividadEconomica({self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return ActividadEconomica

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        from ewoa.importer.codigo_auto import codigo_efectivo_desde_staging

        return {
            "codigo": codigo_efectivo_desde_staging(self.codigo),
            "descripcion": self.descripcion,
        }


class ImportarCoreSuscriptorEmpresa(ImportModelInterface):
    suscriptor_identificacion = models.CharField(max_length=100)
    nit = models.CharField(max_length=100, unique=True)
    razon_social = models.CharField(max_length=100)
    email = models.EmailField(max_length=100)
    telefono = models.CharField(max_length=100)
    direccion = models.CharField(max_length=100)
    ciudad_codigo = models.CharField(max_length=100)
    regimen_codigo = models.CharField(max_length=100)
    actividad_economica_codigo = models.CharField(max_length=100)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarCoreSuscriptorEmpresa({self.nit} - {self.suscriptor.nombre})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return SuscriptorEmpresa

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "nit": self.nit,
            "razon_social": self.razon_social,
            "email": self.email,
            "telefono": self.telefono,
            "direccion": self.direccion,
            "regimen": load_foreign_key(
                ForeignKeyTables.CoreRegimen,
                self.regimen_codigo,
            ),
            "ciudad": load_foreign_key(
                ForeignKeyTables.CoreCiudad,
                self.ciudad_codigo,
            ),
            "actividad_economica": load_foreign_key(
                ForeignKeyTables.CoreActividadEconomica,
                self.actividad_economica_codigo,
            ),
            "suscriptor": load_foreign_key(
                ForeignKeyTables.CoreSuscriptor,
                self.suscriptor_identificacion,
                required=True,
            ),
        }


class ImportarCoreSuscriptorContacto(ImportModelInterface):
    suscriptor_identificacion = models.CharField(max_length=100)
    nombre = models.CharField(max_length=100)
    email = models.EmailField(max_length=100)
    telefono = models.CharField(max_length=100)
    cargo = models.CharField(max_length=100)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarCoreSuscriptorContacto({self.nombre} - {self.email})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return SuscriptorContacto

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "nombre": self.nombre,
            "email": self.email,
            "telefono": self.telefono,
            "cargo": self.cargo,
            "suscriptor": load_foreign_key(
                ForeignKeyTables.CoreSuscriptor,
                self.suscriptor_identificacion,
                required=True,
            ),
        }


class ImportarCoreSuscriptorRestriccion(ImportModelInterface):
    suscriptor_identificacion = models.CharField(null=False)
    empresas_contratadas = models.IntegerField(null=False, default=1)
    usuarios_contratados = models.IntegerField(null=False, default=1)
    bodegas_contratadas = models.IntegerField(null=False, default=1)
    empleados_contratados = models.IntegerField(null=False, default=20)
    factura_contratadas = models.IntegerField(null=False, default=-1)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarCoreSuscriptorRestriccion({self.nombre} - {self.email})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return SuscriptorRestriccion

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "suscriptor": load_foreign_key(
                ForeignKeyTables.CoreSuscriptor,
                self.suscriptor_identificacion,
                required=True,
            ),
            "empresas_contratadas": self.empresas_contratadas,
            "usuarios_contratados": self.usuarios_contratados,
            "bodegas_contratadas": self.bodegas_contratadas,
            "empleados_contratados": self.empleados_contratados,
            "factura_contratadas": self.factura_contratadas,
        }


class ImportarCoreVendedor(ImportModelInterface):
    nombre = models.CharField(max_length=300, unique=True)
    telefono = models.CharField(max_length=100)
    email = models.EmailField(max_length=100)
    identificacion = models.CharField(max_length=100)
    porcentaje_comision = models.DecimalField(max_digits=3, decimal_places=0)
    codigo_externo = models.CharField(max_length=250)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarCoreVendedor({self.nombre})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return vendedor.Vendedores

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "nombre": self.nombre,
            "telefono": self.telefono,
            "email": self.email,
            "identificacion": self.identificacion,
            "porcentaje_comision": self.porcentaje_comision,
            "codigo_externo": self.codigo_externo,
        }

    def load_instance(self) -> ModeloImportableExportable:
        return self.destination_model().objects.get(nombre=self.nombre)


class ImportarCoreTipoTercero(ImportModelInterface):
    descripcion = models.CharField(max_length=250, unique=True)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarCoreTipoTercero({self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return TipoTercero

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "descripcion": self.descripcion,
        }

    def load_instance(self) -> ModeloImportableExportable:
        return self.destination_model().objects.get(descripcion=self.descripcion)


class ImportarCorePeriodo(ImportModelInterface):
    anio = models.IntegerField(null=False, blank=False)
    mes = models.IntegerField(null=False, blank=False)
    estado = models.IntegerField(null=False, blank=False)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarCorePeriodo({self.anio} - {self.mes})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return Periodo

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "anio": self.anio,
            "mes": self.mes,
            "estado": self.estado,
        }

    def load_instance(self) -> ModeloImportableExportable:
        return self.destination_model().objects.get(anio=self.anio, mes=self.mes)


class ImportarUser(ImportModelInterface):
    username = models.CharField(max_length=150, unique=True)
    email = models.EmailField(max_length=254, unique=True)
    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    name = models.CharField(max_length=255, blank=True)
    empresa_nit = models.CharField(max_length=100, blank=True, null=True)
    is_active = models.BooleanField(default=True)
    is_superuser = models.BooleanField(default=False)
    bodega_descripcion = models.CharField(max_length=250, blank=True, null=True)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarUser({self.username} - {self.email})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return User

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        campos = {
            "username": self.username,
            "email": self.email,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "name": self.name,
            "is_active": self.is_active,
            "is_superuser": self.is_superuser,
            "bodega": load_foreign_key(
                ForeignKeyTables.CoreBodega,
                self.bodega_descripcion,
                required=False,
            ),
        }

        # Cargar empresa si se proporciona (buscar por NIT)
        if self.empresa_nit:
            try:
                from ewoa.core.models.suscriptor import SuscriptorEmpresa

                empresa = SuscriptorEmpresa.objects.get(nit=self.empresa_nit)
                campos["empresa"] = empresa
            except ObjectDoesNotExist:
                # Si no se encuentra la empresa, no asignarla
                pass

        return campos

    def load_instance(self) -> ModeloImportableExportable:
        return self.destination_model().objects.get(username=self.username)
