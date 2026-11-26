from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import List, Optional, Type

from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.common.models.pais import Pais

NOTA_FACTURACION_MAX_CHARS = 250
NOTA_FACTURACION_MAX_LINEAS = 2
CONFIG_NOTA_FACTURACION = "nota_facturacion"
CONFIG_NOTA_FACTURACION_ENCABEZADO = "nota_facturacion_encabezado"
CONFIG_NOTA_FACTURACION_PIE = "nota_facturacion_pie"


class ConfiguracionGeneralOpciones(Enum):
    """Claves estándar en la tabla ``configuracion``."""

    LogoEmpresa = "logo_empresa"
    ConsecutivoCodigoMateriaPrima = "consecutivo_codigo_materia_prima"
    EANPais = "ean_pais"
    EANEmpresa = "ean_empresa"
    ConsecutivoEAN = "consecutivo_ean"
    DBHost = "bd_host_suscriptores"
    DBPort = "bd_port_suscriptores"
    AnchoImpresoraPos = "ancho_impresora_pos"
    PosDenominacionesEfectivo = "pos_denominaciones_efectivo"


@auditlog.register()
class ConfiguracionGeneral(models.Model):
    configuracion = models.CharField(
        max_length=100,
        verbose_name=_("configuración"),
    )
    valor_texto = models.CharField(
        max_length=250,
        verbose_name=_("valor de texto"),
        null=True,
        blank=True,
    )
    valor_numero = models.IntegerField(
        verbose_name=_("valor numérico"),
        null=True,
        blank=True,
    )
    valor_booleano = models.BooleanField(
        verbose_name=_("valor booleano"),
        null=True,
        blank=True,
    )

    class Meta:
        app_label = "core"
        verbose_name = _("configuración general")
        verbose_name_plural = _("configuraciones generales")
        db_table = "configuracion"

    def __str__(self):
        return f"{self.configuracion} - {self.valor_texto} - {self.valor_numero} - {self.valor_booleano}"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_y_cargar_por_id(cls, configuracion_key: str, Tabla: Type[models.Model]):
        config = cls.obtener(configuracion_key)
        if config.valor_numero:
            try:
                return Tabla.objects.get(pk=config.valor_numero)
            except Tabla.DoesNotExist:
                raise ValidationError(
                    f'No se encuentra un registro para la configuración de "{configuracion_key}".'
                )
        else:
            raise ValidationError(
                f'Debe configurar un valor para "{configuracion_key}".'
            )

    @classmethod
    def obtener_y_cargar_por_id_multiple(
        cls, configuracion_keys: List[str], Tabla: Type[models.Model]
    ):
        config_results = cls.objects.filter(
            configuracion__in=configuracion_keys,
            valor_numero__isnull=False,
            valor_numero__gt=0,
        ).values_list("configuracion", "valor_numero")

        found_configs = [config for config, _ in config_results]
        for config in configuracion_keys:
            if config not in found_configs:
                raise ValidationError(f'Debe configurar un valor para "{config}".')

        objects = Tabla.objects.filter(pk__in=[id for _, id in config_results])
        objects_as_dict = {config: obj for config, obj in zip(found_configs, objects)}

        for config in objects_as_dict:
            if config not in objects_as_dict:
                raise ValidationError(
                    f'No se encuentra un registro para la configuración de "{config}".'
                )

        return objects_as_dict

    @classmethod
    def obtener(cls, configuracion_key: str) -> "ConfiguracionGeneral":
        """
        Obtener un registro de configuración por llave.

        Raises:
            ValidationError: si no existe el registro.
        """
        try:
            return cls.objects.get(configuracion=configuracion_key)
        except cls.DoesNotExist as exc:
            raise ValidationError(
                f'Debe configurar un valor para "{configuracion_key}".'
            ) from exc

    @classmethod
    def get_bool(
        cls,
        configuracion_key: str,
        default: bool = False,
        *,
        using_db: Optional[str] = None,
    ) -> bool:
        """
        Obtener una configuración booleana.

        Prioridad:
        - valor_booleano
        - valor_texto (TRUE/1/SI/YES) / (FALSE/0/NO)
        - default
        """
        try:
            qs = cls.objects
            if using_db:
                qs = qs.using(using_db)
            config = qs.filter(configuracion=configuracion_key).first()
            if not config:
                return default
            if config.valor_booleano is not None:
                return bool(config.valor_booleano)
            if config.valor_texto:
                valor = config.valor_texto.strip().upper()
                if valor in ("TRUE", "1", "SI", "SÍ", "YES"):
                    return True
                if valor in ("FALSE", "0", "NO"):
                    return False
            return default
        except Exception:
            return default

    @classmethod
    def get_int(
        cls,
        configuracion_key: str,
        default: Optional[int] = None,
        *,
        using_db: Optional[str] = None,
    ) -> Optional[int]:
        """
        Obtener una configuración entera.

        Prioridad:
        - valor_numero
        - valor_texto parseable como int o decimal entero
        - default
        """
        try:
            qs = cls.objects
            if using_db:
                qs = qs.using(using_db)
            config = qs.filter(configuracion=configuracion_key).first()
            if not config:
                return default
            if config.valor_numero is not None:
                return int(config.valor_numero)
            if config.valor_texto:
                valor = config.valor_texto.strip()
                if not valor:
                    return default
                try:
                    return int(valor)
                except (ValueError, TypeError):
                    try:
                        valor_decimal = Decimal(valor)
                    except (InvalidOperation, ValueError, TypeError):
                        return default
                    if not valor_decimal.is_finite():
                        return default
                    if valor_decimal == valor_decimal.to_integral_value():
                        return int(valor_decimal)
                    return default
            return default
        except Exception:
            return default

    @classmethod
    def get_int_csv_list(
        cls,
        configuracion_key: str,
        *,
        using_db: Optional[str] = None,
    ) -> List[int]:
        """
        Lista de enteros separados por coma en ``valor_texto`` (ej. IDs de tipos de documento).
        Ignora tokens vacíos o no numéricos.
        """
        raw = cls.get_text(configuracion_key, default="", using_db=using_db)
        if not raw:
            return []
        out: List[int] = []
        for token in raw.split(","):
            part = token.strip()
            if not part or not part.isdigit():
                continue
            out.append(int(part))
        return out

    @classmethod
    def get_text(
        cls,
        configuracion_key: str,
        default: str = "",
        *,
        using_db: Optional[str] = None,
    ) -> str:
        """
        Obtener una configuración de texto (valor_texto).

        Si using_db está indicado (ej. "default"), usa esa BD. Si no, usa el router por defecto.
        """
        try:
            qs = cls.objects
            if using_db:
                qs = qs.using(using_db)
            config = qs.filter(configuracion=configuracion_key).first()
            if not config or config.valor_texto is None:
                return default
            return (config.valor_texto or "").strip() or default
        except Exception:
            return default

    @staticmethod
    def normalizar_nota_facturacion(valor: Optional[str]) -> str:
        return (valor or "").strip()

    @classmethod
    def validar_nota_facturacion(cls, valor: Optional[str]) -> Optional[str]:
        texto = valor or ""
        if len(texto) > NOTA_FACTURACION_MAX_CHARS:
            return f"La nota no puede superar {NOTA_FACTURACION_MAX_CHARS} caracteres."
        lineas = [linea for linea in texto.splitlines() if linea.strip()]
        if len(lineas) > NOTA_FACTURACION_MAX_LINEAS:
            return (
                f"La nota no puede tener más de {NOTA_FACTURACION_MAX_LINEAS} líneas."
            )
        return None

    @classmethod
    def nota_facturacion(cls, *, using_db: Optional[str] = None) -> str:
        valor = cls.get_text(
            CONFIG_NOTA_FACTURACION,
            default="",
            using_db=using_db,
        )
        if not valor:
            valor = cls.get_text("nota_factura", default="", using_db=using_db)
        return cls.normalizar_nota_facturacion(valor)

    @classmethod
    def nota_facturacion_encabezado(cls, *, using_db: Optional[str] = None) -> str:
        valor = cls.get_text(
            CONFIG_NOTA_FACTURACION_ENCABEZADO,
            default="",
            using_db=using_db,
        )
        if not valor:
            valor = cls.nota_facturacion(using_db=using_db)
        return cls.normalizar_nota_facturacion(valor)

    @classmethod
    def nota_facturacion_pie(cls, *, using_db: Optional[str] = None) -> str:
        valor = cls.get_text(
            CONFIG_NOTA_FACTURACION_PIE,
            default="",
            using_db=using_db,
        )
        return cls.normalizar_nota_facturacion(valor)

    @classmethod
    def doc_inv_formato_impresion_predeterminado(cls) -> str:
        """Formato de impresión por defecto para documentos de inventario."""
        valor = cls.get_text(
            "doc_inv_formato_impresion_predeterminado", default="carta"
        ).lower()
        if valor in ("carta", "tirilla_pdf", "tirilla_impresora"):
            return valor
        return "carta"

    @classmethod
    def pos_formato_impresion_documento(cls) -> str:
        """Formato de impresión POS (historial caja, reimpresión documento)."""
        valor = cls.get_text("pos_formato_impresion_documento", default="").lower()
        if valor in ("carta", "tirilla_pdf", "tirilla_impresora"):
            return valor
        return cls.doc_inv_formato_impresion_predeterminado()

    # --- Getters de dominio (empresa) ---
    @classmethod
    def empresa_impuesto_incluido_en_precio(cls) -> bool:
        return cls.get_bool("empresa_impuesto_incluido_en_precio", default=True)

    @classmethod
    def producto_default_tarifa_iva_id(
        cls, *, using_db: Optional[str] = None
    ) -> Optional[int]:
        return cls.get_int(
            "producto_default_tarifa_iva",
            default=None,
            using_db=using_db,
        )

    @classmethod
    def producto_default_tarifa_inc_id(
        cls, *, using_db: Optional[str] = None
    ) -> Optional[int]:
        return cls.get_int(
            "producto_default_tarifa_inc",
            default=None,
            using_db=using_db,
        )

    @classmethod
    def producto_default_maneja_existencias(
        cls, *, using_db: Optional[str] = None, default: bool = False
    ) -> bool:
        return cls.get_bool(
            "producto_default_maneja_existencias",
            default=default,
            using_db=using_db,
        )

    @classmethod
    def producto_default_tipo_inventario_id(
        cls,
        *,
        using_db: Optional[str] = None,
        default: Optional[int] = None,
    ) -> Optional[int]:
        valor = cls.get_int(
            "producto_default_tipo_inventario",
            default=None,
            using_db=using_db,
        )
        if valor is not None:
            return valor
        if default is not None:
            return default
        return cls.get_int("tipo_inventario", default=None, using_db=using_db)

    @classmethod
    def get_bool_or_none(
        cls,
        configuracion_key: str,
        *,
        using_db: Optional[str] = None,
    ) -> Optional[bool]:
        """None si la clave no existe; bool si está configurada."""
        try:
            qs = cls.objects
            if using_db:
                qs = qs.using(using_db)
            config = qs.filter(configuracion=configuracion_key).first()
            if not config:
                return None
            if config.valor_booleano is not None:
                return bool(config.valor_booleano)
            if config.valor_texto:
                valor = config.valor_texto.strip().upper()
                if valor in ("TRUE", "1", "SI", "SÍ", "YES"):
                    return True
                if valor in ("FALSE", "0", "NO"):
                    return False
            return None
        except Exception:
            return None

    @classmethod
    def doc_inv_bloquear_modificar_precio(cls) -> bool:
        """Bloquea la modificación del precio unitario en líneas de documentos con control de precio."""
        return cls.get_bool("doc_inv_bloquear_modificar_precio", default=False)

    @classmethod
    def pedir_precios_compras(cls) -> bool:
        """
        En factura de compra (clase 4), el catálogo y las líneas nuevas cargan costo en cero
        para que el usuario ingrese el valor manualmente.
        """
        return cls.get_bool("pedir_precios_compras", default=False)

    @classmethod
    def no_permitir_ventas_sin_existencias(cls) -> bool:
        """
        En documentos de clase venta (salida), bloquea adicionar productos
        cuando no hay existencias suficientes en la bodega.
        """
        return cls.get_bool("no_permitir_ventas_sin_existencias", default=False)

    @classmethod
    def alerta_inventario_activa(cls, *, default: bool = False) -> bool:
        return cls.get_bool("alerta_inventario_activa", default=default)

    @classmethod
    def alerta_inventario_umbral(cls, *, default: int = 0) -> int:
        valor = cls.get_int("alerta_inventario_umbral", default=default)
        if valor is None or valor < 0:
            return 0
        return int(valor)

    @classmethod
    def alerta_inventario_limite_avisos(cls, *, default: int = 1) -> int:
        valor = cls.get_int("alerta_inventario_limite_avisos", default=default)
        if valor is None or valor < 1:
            return 1
        return int(valor)

    @classmethod
    def empresa_impuesto_descuento_modo(cls) -> int:
        """
        Modalidad para calcular descuentos/impuestos cuando los impuestos van incluidos.

        Valores esperados: 1, 2, 3. Si no está configurado, retorna 1.
        """
        return cls.get_int("empresa_impuesto_descuento_modo", default=1) or 1

    # Ancho de rollo POS (mm): solo se fuerza un mínimo; el valor configurado se respeta
    # (p. ej. 58, 80, 200, 300) para que el PDF salga a ese ancho.
    POS_ANCHO_ROLLO_MM_MIN = 20

    @classmethod
    def pos_ancho_impresora_mm(cls) -> int:
        """
        Ancho del papel/rollo POS en milímetros (tamaño físico del PDF).

        Se usa el número guardado en configuración (valor_numero / parseo entero).
        Típico: 58, 80; también puede ser 200, 300 u otro ancho si el equipo lo soporta.
        """
        valor = cls.get_int(
            ConfiguracionGeneralOpciones.AnchoImpresoraPos.value, default=80
        )
        if valor is None or valor <= 0:
            return 80
        v = int(valor)
        return max(cls.POS_ANCHO_ROLLO_MM_MIN, v)

    @classmethod
    def pos_ancho_impresion_util_mm(cls) -> int:
        """
        Ancho útil de contenido (mm), menor que el rollo por márgenes de plantilla.

        Margen: 10 mm si el rollo es <= 58 mm; 8 mm si es mayor. El resultado nunca supera
        el ancho físico del rollo (``pos_ancho_impresora_mm()``).
        """
        w = cls.pos_ancho_impresora_mm()
        margin = 10 if w <= 58 else 8
        # El ancho útil no puede superar el ancho físico del rollo (p. ej. w=20 → 10, no 40).
        return max(0, w - margin)

    @classmethod
    def logo_empresa_s3_key(cls) -> str:
        """Key en ``configuracion`` donde se guarda la ruta S3 o URL del logo (header ERP)."""
        return ConfiguracionGeneralOpciones.LogoEmpresa.value


class DenominacionesEfectivo(models.Model):
    denominaciones = models.CharField(
        max_length=250,
        verbose_name=_("denominaciones"),
        null=True,
        blank=True,
    )
    pais = models.ForeignKey(Pais, on_delete=models.CASCADE, verbose_name=_("país"))

    class Meta:
        app_label = "core"
        verbose_name = "denominación de efectivo"
        verbose_name_plural = "denominaciones de efectivo"
        db_table = "ttp_denominaciones_efectivo"

    def __str__(self):
        return self.denominaciones
