import logging
from datetime import date, datetime
from decimal import ConversionSyntax, Decimal, InvalidOperation
from enum import Enum
from io import BytesIO
from typing import (
    Any,
    Dict,
    Iterable,
    Mapping,
    NamedTuple,
    Optional,
    Tuple,
    Type,
    Union,
)

from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from openpyxl import load_workbook
from rest_framework import serializers

from ewoa.common.models.actividad_economica import ActividadEconomica
from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.models.pais import Pais, Region
from ewoa.common.models.regimen import Regimen
from ewoa.common.models.tercero import (
    Tercero,
    TerceroDireccionDespacho,
    TipoDeIdentificacion,
)
from ewoa.common.models.vendedor import Vendedores
from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.core.models import Concepto, Disenio, UnidadDeMedida
from ewoa.core.models.suscriptor import Suscriptor
from ewoa.importer.campos_defaults import (
    campo_importacion_permite_vacio,
    campo_importacion_permite_vacio_en_contexto,
)
from ewoa.importer.codigo_auto import (
    excluir_codigo_catalogo_de_campos,
    preparar_codigo_en_instancia_import,
)
from ewoa.importer.fk_resolve import (
    mensaje_catalogo_no_encontrado,
    resolve_by_descripcion,
    resolve_ciudad,
    resolve_ibua_tarifa,
    resolve_tarifa_iva_importacion,
)
from ewoa.importer.models.interface import ImportModelInterface
from ewoa.importer.validacion_importacion import (
    asegurar_mensaje_error_usuario,
    extraer_error_importacion,
    mensaje_excepcion_importacion,
    normalizar_identificacion_excel,
    normalizar_valores_fila_importacion,
    parse_fecha_importacion_excel,
    validar_fila_importacion,
    validar_resolucion_catalogos_instancia,
)
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.models.forma_pago import FormaDePago, MedioPagoDian
from ewoa.inventory.models.grupo import Grupo, Subgrupo
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.models.tasa_impuestos import (
    DianIbuaImpuesto,
    DianIbuaTarifa,
    DianTarifaInc,
    DianTarifaIva,
)
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.models.tipo_inventario import TipoDeInventario
from ewoa.users.models import User

LOGGER = logging.getLogger(__name__)


def obtener_titulo_campo(import_instance, campo_llave):
    """
    Obtiene el título amigable de un campo basado en su llave técnica.
    """
    try:
        campos_info = import_instance.destination_model().obtener_campos_importar()
        for campo in campos_info:
            if campo.llave == campo_llave:
                return campo.titulo
    except Exception:
        # Si hay error (incluyendo errores de transacción), usar fallback
        pass
    return campo_llave  # Fallback al nombre técnico


class ForeignKeyTables(Enum):
    CoreClientProvider = "CORE_TERCERO"
    CoreCollection = "CORE_COLLECTION"
    CoreConcept = "CORE_CONCEPTO"
    CoreCostCenter = "CORE_COST_CENTER"
    CoreDesign = "CORE_DISENIO"
    CoreGroup = "CORE_GROUP"
    CoreInventoryType = "CORE_INVENTORY_TYPE"
    CoreMeasureUnit = "CORE_MEASURE_UNIT"
    CoreProduct = "CORE_PRODUCT"
    CoreDocumento = "CORE_DOCUMENTO"
    CoreSize = "CORE_SIZE"
    CoreSubgroup = "CORE_SUBGROUP"
    CoreTarifaIva = "CORE_TARIFA_IVA"
    CoreTarifaInc = "CORE_TARIFA_INC"
    CoreIbuaTarifa = "CORE_IBUA_TARIFA"
    CoreRegion = "CORE_Region"
    CorePais = "CORE_PAIS"
    CoreCiudad = "CORE_CIUDAD"
    CoreUsuario = "CORE_USUARIO"
    CoreBodega = "CORE_BODEGA"
    CoreTipoDocumento = "CORE_TIPO_DOCUMENTO"
    CoreTipoDeIdentificacion = "CORE_TIPO_IDENTIFICACION"
    CoreFormaDePago = "CORE_FORMA_DE_PAGO"
    CoreMateriaItem = "CORE_MATERIA_ITEM"
    CoreActividadEconomica = "CORE_ACTIVIDAD_ECONOMICA"
    CoreRegimen = "CORE_REGIMEN"
    CoreSuscriptor = "CORE_SUSCRIPTOR"
    CoreIbuaImpuesto = "CORE_IBUA_IMPUESTO"
    CoreMedioPagoDian = "CORE_MEDIO_PAGO_DIAN"
    CoreDireccionDespacho = "CORE_DIRECCION_DESPACHO"
    CoreVendedor = "CORE_VENDEDOR"


class AddOrCreateSerialzer(serializers.Serializer):
    only_create = serializers.BooleanField(required=False)


class Message(NamedTuple):
    type_: str
    text: str

    @classmethod
    def success(cls, text: str) -> "Message":
        return cls("success", text)

    @classmethod
    def info(cls, text: str) -> "Message":
        return cls("info", text)

    @classmethod
    def warning(cls, text: str) -> "Message":
        return cls("warning", text)

    @classmethod
    def error(cls, text: str) -> "Message":
        return cls("error", text)

    def as_dict(self) -> Mapping[str, str]:
        return {"type": self.type_, "text": self.text}


def _nombre_catalogo_fk(table_name: ForeignKeyTables) -> str:
    nombres = {
        ForeignKeyTables.CoreMeasureUnit: "unidades de medida",
        ForeignKeyTables.CoreTarifaIva: "tarifas IVA",
        ForeignKeyTables.CoreTarifaInc: "tarifas INC",
        ForeignKeyTables.CoreIbuaTarifa: "tarifas IBUA (año)",
        ForeignKeyTables.CoreGroup: "grupos",
        ForeignKeyTables.CoreSubgroup: "subgrupos",
        ForeignKeyTables.CoreInventoryType: "tipos de inventario",
        ForeignKeyTables.CoreProduct: "productos",
    }
    return nombres.get(table_name, "ese catálogo")


def _modelo_catalogo_fk(table_name: ForeignKeyTables):
    mapa = {
        ForeignKeyTables.CoreMeasureUnit: UnidadDeMedida,
        ForeignKeyTables.CoreGroup: Grupo,
        ForeignKeyTables.CoreSubgroup: Subgrupo,
        ForeignKeyTables.CoreTarifaIva: DianTarifaIva,
        ForeignKeyTables.CoreTarifaInc: DianTarifaInc,
        ForeignKeyTables.CoreIbuaTarifa: DianIbuaTarifa,
        ForeignKeyTables.CoreInventoryType: TipoDeInventario,
    }
    return mapa.get(table_name)


def load_foreign_key(
    table_name: ForeignKeyTables,
    value: Any,
    required=False,
    *,
    region_descripcion: Optional[str] = None,
) -> Any:
    if isinstance(value, str):
        value = value.strip()
    if not value:
        if required:
            raise ValueError(f"ForeignKey requerido para la tabla {table_name}.")
        return None
    instance: Any = None
    try:
        if table_name == ForeignKeyTables.CoreRegion:
            instance = Region.objects.get(descripcion=value)
        elif table_name == ForeignKeyTables.CoreClientProvider:
            instance = Tercero.objects.get(identificacion=value)
        elif table_name == ForeignKeyTables.CoreConcept:
            instance = Concepto.objects.get(codigo=value)
        elif table_name == ForeignKeyTables.CoreCostCenter:
            instance = CentroDeCosto.objects.get(descripcion=value)
        elif table_name == ForeignKeyTables.CoreDesign:
            instance = Disenio.objects.get(codigo=value)
        elif table_name == ForeignKeyTables.CoreGroup:
            instance = resolve_by_descripcion(
                Grupo, value, lookup_fields=("descripcion",)
            )
        elif table_name == ForeignKeyTables.CoreInventoryType:
            instance = resolve_by_descripcion(
                TipoDeInventario, value, lookup_fields=("descripcion",)
            )
        elif table_name == ForeignKeyTables.CoreMeasureUnit:
            instance = resolve_by_descripcion(
                UnidadDeMedida,
                value,
                lookup_fields=("descripcion", "codigo"),
            )
        elif table_name == ForeignKeyTables.CoreSubgroup:
            instance = resolve_by_descripcion(
                Subgrupo, value, lookup_fields=("descripcion",)
            )
        elif table_name == ForeignKeyTables.CoreTarifaIva:
            instance = resolve_tarifa_iva_importacion(value)
        elif table_name == ForeignKeyTables.CoreTarifaInc:
            instance = resolve_by_descripcion(
                DianTarifaInc, value, percent_field="porcentaje"
            )
        elif table_name == ForeignKeyTables.CoreIbuaTarifa:
            instance = resolve_ibua_tarifa(DianIbuaTarifa, value)
        elif table_name == ForeignKeyTables.CorePais:
            instance = Pais.objects.get(descripcion=value)
        elif table_name == ForeignKeyTables.CoreCiudad:
            instance = resolve_ciudad(value, region_descripcion=region_descripcion)
        elif table_name == ForeignKeyTables.CoreUsuario:
            instance = User.objects.get(username=value)
        elif table_name == ForeignKeyTables.CoreBodega:
            instance = Bodega.objects.get(descripcion=value)
        elif table_name == ForeignKeyTables.CoreTipoDocumento:
            instance = TipoDocumento.objects.get(codigo=value)
        elif table_name == ForeignKeyTables.CoreTipoDeIdentificacion:
            # Intentar buscar primero por codigo_dian, luego por descripcion
            try:
                instance = TipoDeIdentificacion.objects.get(codigo_dian=value)
            except TipoDeIdentificacion.DoesNotExist:
                # Si no se encuentra por codigo_dian, intentar por descripcion
                instance = TipoDeIdentificacion.objects.get(descripcion=value)
        elif table_name == ForeignKeyTables.CoreFormaDePago:
            instance = FormaDePago.objects.get(descripcion=value)
        elif table_name == ForeignKeyTables.CoreSuscriptor:
            instance = Suscriptor.objects.get(identificacion=value)
        elif table_name == ForeignKeyTables.CoreActividadEconomica:
            instance = ActividadEconomica.objects.get(codigo=value)
        elif table_name == ForeignKeyTables.CoreRegimen:
            instance = Regimen.objects.get(codigo=value)
        elif table_name == ForeignKeyTables.CoreMedioPagoDian:
            instance = MedioPagoDian.objects.get(codigo=value)
        elif table_name == ForeignKeyTables.CoreIbuaImpuesto:
            instance = DianIbuaImpuesto.objects.get(descripcion=value)
        elif table_name == ForeignKeyTables.CoreDireccionDespacho:
            instance = TerceroDireccionDespacho.objects.get(direccion=value)
        elif table_name == ForeignKeyTables.CoreVendedor:
            instance = Vendedores.objects.get(nombre=value)
        elif table_name == ForeignKeyTables.CoreDocumento:
            instance = Documento.objects.get(codigo=value)
        elif table_name == ForeignKeyTables.CoreProduct:
            instance = Producto.objects.get(codigo=value)
        else:
            raise NotImplementedError(
                f"Table {table_name} is not implement to load as foreign key."
            )
    except ObjectDoesNotExist:
        if required:
            raise ValueError(
                mensaje_catalogo_no_encontrado(
                    value,
                    _nombre_catalogo_fk(table_name),
                    _modelo_catalogo_fk(table_name),
                )
            ) from None

    return instance


def _extract_ibua_anio_from_label(value: Any):
    import re

    match = re.search(r"(\d{4})", str(value or ""))
    if match:
        return int(match.group(1))
    return None


def _normalize_header_label(value: Any) -> str:
    if value is None:
        return ""
    text = " ".join(str(value).strip().lower().split())
    if text.endswith(" *"):
        text = text[:-2].rstrip()
    return text


def _fila_excel_importacion(import_instance, fallback: int) -> int:
    """
    Número de fila real en el Excel (puede diferir del orden de procesamiento).
    """
    fila = getattr(import_instance, "_fila_excel", None)
    return fila if isinstance(fila, int) and fila > 0 else fallback


def _resolver_llave_desde_encabezado(label: str, import_model=None) -> str:
    """
    Normaliza encabezado y aplica alias del modelo Importar* si existen.
    """
    if not label:
        return ""
    if import_model is not None and hasattr(import_model, "map_excel_header_aliases"):
        aliases = import_model.map_excel_header_aliases()
        if label in aliases:
            return aliases[label]
    return label


def _header_label_matches_campo(label: str, campo, llave_resuelta: str = "") -> bool:
    """
    True si el encabezado Excel corresponde al campo (título corto o plantilla con
    opciones).
    """
    if not label:
        return False
    if llave_resuelta and llave_resuelta == campo.llave:
        return True
    titulo = _normalize_header_label(campo.titulo)
    if label == titulo or label.startswith(titulo + " ("):
        return True
    if label == _normalize_header_label(campo.llave):
        return True
    return label == _normalize_header_label(str(campo))


def _buscar_fila_encabezado_importacion(
    all_rows,
    campos,
    import_model=None,
) -> int:
    """
    Fila 0-based con títulos de columnas (plantilla Unno o fila 1 legacy).
    """
    for idx, row in enumerate(all_rows):
        header_row = tuple(cell.value for cell in row)
        if _build_excel_column_map(header_row, campos, import_model=import_model):
            return idx
    return 0


def _fila_debe_omitirse_en_importacion(row) -> bool:
    """
    Pie/meta de plantilla o filas vacías (no son datos).
    """
    valores = []
    for cell in row:
        raw = cell.value if hasattr(cell, "value") else cell
        if raw is not None and str(raw).strip():
            valores.append(raw)
    if not valores:
        return True
    texto = " ".join(str(v).strip().lower() for v in valores[:3])
    if texto == "unno":
        return True
    if texto.startswith("importar "):
        return True
    if "generado el" in texto and "usuario:" in texto:
        return True
    if "registros visibles" in texto:
        return True
    if "fin del informe" in texto or "exportado desde unno" in texto:
        return True
    if "plantilla de importación" in texto:
        return True
    return False


def _build_excel_column_map(
    header_row,
    campos,
    import_model=None,
) -> Optional[Dict[int, str]]:
    """
    Mapea índice de columna Excel → llave según títulos de la fila encabezado.
    """
    titulo_to_llave = {}
    for campo in campos:
        titulo_to_llave[_normalize_header_label(campo.titulo)] = campo.llave
        titulo_to_llave[_normalize_header_label(campo.titulo_con_obligatorio())] = (
            campo.llave
        )
        titulo_to_llave[_normalize_header_label(str(campo))] = campo.llave
        titulo_to_llave[_normalize_header_label(campo.llave)] = campo.llave

    if import_model is not None and hasattr(import_model, "map_excel_header_aliases"):
        for alias, llave in import_model.map_excel_header_aliases().items():
            titulo_to_llave[_normalize_header_label(alias)] = llave

    column_map: Dict[int, str] = {}
    llaves_mapeadas: set[str] = set()
    for col_idx, cell in enumerate(header_row):
        label = _normalize_header_label(cell)
        if not label:
            continue
        llave_resuelta = _resolver_llave_desde_encabezado(label, import_model)
        for campo in campos:
            if campo.llave in llaves_mapeadas:
                continue
            if _header_label_matches_campo(label, campo, llave_resuelta):
                column_map[col_idx] = campo.llave
                llaves_mapeadas.add(campo.llave)
                break

    if not column_map:
        return None
    expected = {c.llave for c in campos}
    if expected.issubset(set(column_map.values())):
        return column_map
    return None


def _row_values_by_campos(row, campos, column_map: Optional[Dict[int, str]]):
    """
    Devuelve valores en el orden de `campos`, por encabezado o por posición.
    """
    if column_map:
        values = []
        for campo in campos:
            raw = None
            for col_idx, llave in column_map.items():
                if llave == campo.llave:
                    raw = row[col_idx] if col_idx < len(row) else None
                    break
            values.append(raw)
        return values
    values = list(row[: len(campos)])
    while len(values) < len(campos):
        values.append(None)
    return values


def get_import_instances_from_excel(
    file,
    import_model: Type[Union[ImportModelInterface, NamedTuple]],
    table: Optional[Enum],
) -> tuple[list, list]:
    """
    Retorna (instances, errores_parsing) donde errores_parsing es una lista de dicts con
    fila, columna, valor, error.
    """
    wb = load_workbook(BytesIO(file.read()), data_only=True)
    sheet = wb.active

    kwargs = {}
    if table:
        kwargs["table"] = table
    destination_model = import_model(**kwargs).destination_model()

    campos = excluir_codigo_catalogo_de_campos(
        destination_model.obtener_campos_importar()
    )
    keys = tuple(c.llave for c in campos)
    types = tuple(c.tipo for c in campos)
    instances = []
    errores_parsing = []

    all_rows = list(sheet.rows)
    if not all_rows:
        return [], []

    header_idx = _buscar_fila_encabezado_importacion(
        all_rows, campos, import_model=import_model
    )
    header_row = tuple(cell.value for cell in all_rows[header_idx])
    column_map = _build_excel_column_map(header_row, campos, import_model=import_model)

    data = tuple(
        tuple(cell.value for cell in row) for row in all_rows[header_idx + 1 :]
    )

    for row_idx, row in enumerate(data, start=header_idx + 2):
        if _fila_debe_omitirse_en_importacion(row):
            continue
        if not any(row):
            continue
        row_aligned = _row_values_by_campos(row, campos, column_map)
        clean_values = []
        tiene_error = False

        for col_idx, (type_, value) in enumerate(zip(types, row_aligned)):
            try:
                parsed_value = _parse_type(type_, value)
                clean_values.append(parsed_value)
            except (ValueError, TypeError, ConversionSyntax, InvalidOperation) as e:
                # Capturar error de parsing
                tiene_error = True
                campo_llave = (
                    keys[col_idx] if col_idx < len(keys) else f"Columna {col_idx + 1}"
                )
                try:
                    titulo_campo = next(
                        (c.titulo for c in campos if c.llave == campo_llave),
                        campo_llave,
                    )
                except Exception:
                    titulo_campo = campo_llave

                # Mejorar el mensaje de error para que sea más amigable
                error_msg = str(e)

                # Traducir mensajes técnicos de int() con datetime
                if (
                    "int() argument must be" in error_msg
                    or "not 'datetime" in error_msg
                ):
                    if "datetime" in error_msg:
                        error_msg = (
                            "El valor ingresado es una fecha/hora, pero se espera un número entero. "
                            "Por favor, ingrese un número (ejemplo: 0, 1, 100)."
                        )
                    else:
                        error_msg = (
                            f"El valor '{value if value is not None else '(vacío)'}' no es un número válido. "
                            f"Debe ser un número entero."
                        )

                errores_parsing.append(
                    {
                        "fila": row_idx,
                        "columna": titulo_campo,
                        "valor": str(value) if value is not None else "(vacío)",
                        "error": asegurar_mensaje_error_usuario(error_msg, e),
                        "tipo_error": "Formato inválido",
                    }
                )
                # No agregar esta instancia ya que tiene error de parsing
                break

        if not tiene_error and len(clean_values) == len(campos):
            instance_values = dict(zip(keys, clean_values))
            normalizar_valores_fila_importacion(campos, instance_values)
            for titulo, valor, error_fila in validar_fila_importacion(
                campos, instance_values
            ):
                tiene_error = True
                errores_parsing.append(
                    {
                        "fila": row_idx,
                        "columna": titulo,
                        "valor": valor,
                        "error": error_fila,
                        "tipo_error": "Validación",
                    }
                )

        # Solo crear instancia si no hubo errores de parsing
        if not tiene_error:
            instance_values = dict(zip(keys, clean_values))
            normalizar_valores_fila_importacion(campos, instance_values)
            if column_map:
                for col_idx, llave in column_map.items():
                    if llave in instance_values:
                        continue
                    raw = row[col_idx] if col_idx < len(row) else None
                    campo_meta = next((c for c in campos if c.llave == llave), None)
                    try:
                        instance_values[llave] = (
                            _parse_type(campo_meta.tipo, raw) if campo_meta else raw
                        )
                    except (ValueError, TypeError, ConversionSyntax):
                        instance_values[llave] = raw
            if table:
                instance_values["table"] = table
            # Mapear campos del Excel a campos del modelo de importación
            # Si el modelo implementa map_excel_field_names(), usar ese mapeo
            mapped_values = {}
            field_mapping = {}

            # Obtener mapeo de campos si el modelo lo implementa
            if hasattr(import_model, "map_excel_field_names"):
                try:
                    field_mapping = import_model.map_excel_field_names()
                except Exception:
                    # Si falla, continuar sin mapeo
                    field_mapping = {}
            # Aplicar mapeo si existe
            for key, value in instance_values.items():
                if key in field_mapping:
                    mapped_values[field_mapping[key]] = value
                else:
                    mapped_values[key] = value

            try:
                new_instance = import_model.init(**mapped_values)
                preparar_codigo_en_instancia_import(new_instance)
                new_instance._fila_excel = row_idx
                if hasattr(new_instance, "obtener_campos_con_valor"):
                    err_fk = validar_resolucion_catalogos_instancia(new_instance)
                    if err_fk:
                        errores_parsing.append(
                            {
                                "fila": row_idx,
                                "columna": "Catálogos",
                                "valor": "Varios",
                                "error": err_fk,
                                "tipo_error": "Catálogo",
                            }
                        )
                        tiene_error = True
                    else:
                        new_instance._excel_fila = row_idx
                        instances.append(new_instance)
                else:
                    new_instance._excel_fila = row_idx
                    instances.append(new_instance)
            except ConversionSyntax as e:
                # Capturar específicamente errores de conversión Decimal al crear instancia
                campo_error = "Desconocida"
                valor_error = "N/A"

                # Buscar campos Decimal en los valores mapeados
                for key, value in mapped_values.items():
                    if isinstance(value, (str, int, float)) and key in keys:
                        try:
                            # Intentar convertir a Decimal para identificar el problema
                            Decimal(str(value))
                        except (ConversionSyntax, ValueError, TypeError):
                            campo_error = next(
                                (c.titulo for c in campos if c.llave == key),
                                key,
                            )
                            valor_error = str(value) if value is not None else "(vacío)"
                            break

                errores_parsing.append(
                    {
                        "fila": row_idx,
                        "columna": campo_error,
                        "valor": valor_error,
                        "error": f"El valor '{valor_error}' no es un número decimal válido. Debe ser un número (ejemplo: 10.5, 100, 0.25).",
                        "tipo_error": "Formato inválido",
                    }
                )
            except TypeError as e:
                # Capturar errores de argumentos inesperados
                error_msg = str(e)
                if "unexpected keyword argument" in error_msg:
                    # Extraer los nombres de los campos problemáticos
                    import re

                    match = re.search(
                        r"unexpected keyword argument[s]?: '([^']+)'", error_msg
                    )
                    if match:
                        campos_problematicos = match.group(1)
                        # Intentar extraer múltiples campos si hay
                        if "', '" in campos_problematicos:
                            campos_lista = campos_problematicos.split("', '")
                            campos_lista[0] = campos_lista[0].lstrip("'")
                            campos_lista[-1] = campos_lista[-1].rstrip("'")
                            campos_str = ", ".join(campos_lista)
                        else:
                            campos_str = campos_problematicos
                        error_detallado = f"Los campos '{campos_str}' no son válidos para este modelo de importación. Verifique que los nombres de las columnas en el Excel coincidan con los campos esperados."
                    else:
                        error_detallado = asegurar_mensaje_error_usuario(error_msg, e)
                else:
                    error_detallado = asegurar_mensaje_error_usuario(error_msg, e)
                errores_parsing.append(
                    {
                        "fila": row_idx,
                        "columna": "General",
                        "valor": "N/A",
                        "error": error_detallado,
                        "tipo_error": "Error de creación",
                    }
                )
            except Exception as e:
                errores_parsing.append(
                    {
                        "fila": row_idx,
                        "columna": "General",
                        "valor": "N/A",
                        "error": mensaje_excepcion_importacion(e),
                        "tipo_error": "Validación",
                    }
                )

    return instances, errores_parsing


def _parse_type(type_: Type, value: Any) -> Any:
    parsed: Any = None
    if value is None:
        parsed = None
    elif type_ == bool:
        if isinstance(value, int) or isinstance(value, bool):
            parsed = bool(value)
        else:
            parsed = value.lower() in ("1", "y", "yes", "si", "s", "true", "si", "sí")
    elif type_ == Decimal:
        # Manejar conversión a Decimal con validación
        if value is None or (isinstance(value, str) and not str(value).strip()):
            # Vacío: None; normalizar_campos_para_create aplica default o NULL del modelo
            parsed = None
        else:
            import re

            def _normalizar_decimal_str(raw: Any) -> str:
                s = str(raw).strip()
                # Quitar espacios raros (no-break space) y separadores comunes del Excel exportado.
                s = s.replace("\u00A0", " ").strip()
                s = s.replace(" ", "")

                # Soportar negativos tipo "(123,45)"
                negativo = False
                if s.startswith("(") and s.endswith(")"):
                    negativo = True
                    s = s[1:-1].strip()

                # Dejar solo dígitos, separadores y signo.
                s = re.sub(r"[^0-9,.\-]", "", s)

                # Normalización de separadores:
                # - Si hay ambos ',' y '.', el decimal suele ser el que está más a la derecha.
                # - Si solo hay ',':
                #   - varios ',' -> miles (1,234,567)
                #   - un ',' -> decimal (1234,56)
                # - Si solo hay '.':
                #   - varios '.' -> miles (1.234.567)
                if "," in s and "." in s:
                    if s.rfind(",") > s.rfind("."):
                        # 1.234,56 => 1234.56
                        s = s.replace(".", "")
                        s = s.replace(",", ".")
                    else:
                        # 1,234.56 => 1234.56
                        s = s.replace(",", "")
                elif "," in s:
                    if s.count(",") > 1:
                        s = s.replace(",", "")
                    else:
                        s = s.replace(",", ".")
                elif "." in s:
                    if s.count(".") > 1:
                        s = s.replace(".", "")

                if negativo and not s.startswith("-"):
                    s = f"-{s}"
                return s

            try:
                s_norm = _normalizar_decimal_str(value)
                parsed = Decimal(s_norm)
            except (InvalidOperation, ConversionSyntax, ValueError, TypeError) as e:
                # Si falla la conversión, lanzar ValueError con mensaje claro en español.
                raise ValueError(
                    f"El valor '{value}' no es un número decimal válido. "
                    f"Debe ser un número (ejemplo: 10.5, 100, 0.25)."
                ) from e
    elif type_ == date:
        try:
            parsed = parse_fecha_importacion_excel(value)
        except ValueError:
            raise
        except (TypeError, AttributeError) as e:
            raise ValueError(
                f"El valor '{value}' no es una fecha válida. "
                "Use AAAA-MM-DD, AAAA/MM/DD, DD/MM/AAAA o DD-MM-AAAA "
                "(ejemplo: 2026-07-01 o 01/07/2026)."
            ) from e
    elif type_ == int:
        # Convertir a int, si falla lanzará ValueError con mensaje en español
        if isinstance(value, (int, float)):
            parsed = int(value)
        elif isinstance(value, str):
            # Intentar convertir string a int
            try:
                # Limpiar espacios y intentar convertir
                value_clean = value.strip()
                parsed = (
                    int(float(value_clean)) if "." in value_clean else int(value_clean)
                )
            except (ValueError, TypeError):
                # Si no se puede convertir, lanzar error en español
                raise ValueError(
                    f"El valor '{value}' no es un número válido. Debe ser un número entero."
                )
        elif isinstance(value, (datetime, date)):
            # Si es una fecha/hora, explicar que se espera un número
            raise ValueError(
                f"El valor '{value}' es una fecha/hora, pero se espera un número entero. "
                f"Por favor, ingrese un número (ejemplo: 0, 1, 100)."
            )
        else:
            try:
                parsed = int(value)
            except (ValueError, TypeError):
                raise ValueError(
                    f"El valor '{value}' no es un número válido. Debe ser un número entero."
                )
    elif type_ == str:
        if isinstance(value, str) and not value.strip():
            parsed = None
        elif isinstance(value, (int, float)):
            parsed = normalizar_identificacion_excel(value)
        else:
            parsed = str(value).strip() if value is not None else None
    else:
        parsed = value
    return parsed


def add_or_create_from_excel(
    file,
    import_model: Type[ImportModelInterface],
    table: Optional[Enum] = None,
    only_create: bool = False,
    save_import_instance: bool = False,
):
    instances, errores_parsing = get_import_instances_from_excel(
        file, import_model, table
    )

    from ewoa.importer.models.contabilidad import ImportarContabilidadPlanDeCuentas

    if instances and hasattr(instances[0], "cuenta_contable"):
        from ewoa.contabilidad.utils.puc_cuenta import ordenar_staging_plan_de_cuentas

        ordenar_staging_plan_de_cuentas(instances)

    if import_model is ImportarContabilidadPlanDeCuentas:
        from ewoa.contabilidad.services.plan_de_cuentas_import_service import (
            importar_plan_de_cuentas_masivo,
        )

        return importar_plan_de_cuentas_masivo(
            instances,
            errores_parsing=errores_parsing,
            only_create=only_create,
        )

    # Obtener información de las columnas para reportar errores específicos
    kwargs = {}
    if table:
        kwargs["table"] = table
    destination_model = import_model(**kwargs).destination_model()
    campos_esperados = destination_model.obtener_campos_importar()

    # Agregar errores de parsing al detalle de errores
    errores_detalle = list(errores_parsing)

    cant_procesados = len(instances) + len(errores_parsing)
    cant_creados = 0
    cant_con_error = len(errores_parsing)

    for import_instance in instances:
        fila = _fila_excel_importacion(import_instance, 0)
        # Procesar cada fila en su propia transacción para que si una falla, las demás continúen
        try:
            with transaction.atomic():
                import_instance.add_or_create(only_create, save_import_instance)
            cant_creados += 1
        except ImportModelInterface.FoundExistingInstance as e:
            cant_con_error += 1
            # Detectar si hay error de transacción
            error_msg = str(e)
            es_error_transaccion = (
                "transaction" in error_msg.lower()
                or "atomic" in error_msg.lower()
                or "can't execute queries" in error_msg.lower()
            )

            # Obtener los campos del modelo para identificar el campo principal
            campos = {}
            try:
                if not es_error_transaccion:
                    campos = import_instance.obtener_campos_con_valor()
                else:
                    # Si hay error de transacción, usar __dict__ directamente
                    campos_keys = [c.llave for c in campos_esperados]
                    campos = {
                        k: v
                        for k, v in import_instance.__dict__.items()
                        if k in campos_keys
                    }
            except Exception:
                # Si falla, intentar obtener directamente del __dict__
                campos_keys = [c.llave for c in campos_esperados]
                campos = {
                    k: v
                    for k, v in import_instance.__dict__.items()
                    if k in campos_keys
                }

            campo_principal = None
            valor_principal = "N/A"

            # Intentar extraer el campo dinámicamente del mensaje de error
            # Formato: [CAMPO:nombre_campo] mensaje...
            import re

            match_campo_estructurado = re.search(r"\[CAMPO:([^\]]+)\]", error_msg)
            if match_campo_estructurado:
                # Extraer el campo del formato estructurado
                campo_principal = match_campo_estructurado.group(1)
                # Obtener el valor del campo desde los datos
                if campo_principal in campos:
                    valor_principal = campos[campo_principal]
                else:
                    valor_principal = "N/A"
            else:
                # Si no hay formato estructurado, buscar el campo principal en orden de prioridad
                # IMPORTANTE: código primero porque es más crítico
                campos_principales = [
                    "cuenta_contable",
                    "codigo",
                    "descripcion",
                    "identificacion",
                    "nombre",
                    "username",
                ]
                for campo in campos_principales:
                    if campo in campos and campos[campo]:
                        campo_principal = campo
                        valor_principal = campos[campo]
                        break

                # Si no encuentra campo principal, usar el primero disponible
                if not campo_principal and campos:
                    campo_principal = list(campos.keys())[0]
                    valor_principal = campos[campo_principal]

            # Obtener título amigable (solo si no hay error de transacción)
            titulo_campo = "Desconocida"
            if campo_principal:
                try:
                    if not es_error_transaccion:
                        titulo_campo = obtener_titulo_campo(
                            import_instance, campo_principal
                        )
                    else:
                        titulo_campo = (
                            campo_principal  # Usar nombre técnico como fallback
                        )
                except Exception:
                    titulo_campo = campo_principal if campo_principal else "Desconocida"

            errores_detalle.append(
                {
                    "fila": fila,
                    "columna": titulo_campo,  # Mostrar titulo amigable
                    "valor": valor_principal,
                    "error": f'Ya existe un registro con {titulo_campo}: "{valor_principal}". Use un valor diferente.',
                    "tipo_error": "Duplicado",
                }
            )
            LOGGER.warning(f"Error al importar {import_instance}: {str(e)}")
        except ContabilidadError as e:
            cant_con_error += 1
            info = extraer_error_importacion(e)
            campo_llave = info.get("field") or "cuenta_contable"
            if campo_llave == "cuenta_padre_id":
                campo_llave = "cuenta_padre_contable"
            titulo_campo = (
                obtener_titulo_campo(import_instance, campo_llave)
                if campo_llave
                else "General"
            )
            valor_campo = (
                getattr(import_instance, campo_llave, None)
                if campo_llave and hasattr(import_instance, campo_llave)
                else getattr(import_instance, "cuenta_contable", "N/A")
            )
            mensaje = info.get("message") or str(e)
            cuenta = getattr(import_instance, "cuenta_contable", None)
            if cuenta and campo_llave not in ("cuenta_contable", None):
                mensaje = f"Cuenta {cuenta}: {mensaje}"
            errores_detalle.append(
                {
                    "fila": fila,
                    "columna": titulo_campo,
                    "valor": valor_campo if valor_campo is not None else "N/A",
                    "error": mensaje,
                    "tipo_error": info.get("tipo_error") or "Validación",
                }
            )
            LOGGER.warning(
                f"Error al importar {import_instance}: {info.get('message') or e}"
            )
        except ConversionSyntax as e:
            # Capturar específicamente errores de conversión Decimal
            cant_con_error += 1
            tipo_error = "Formato inválido"

            # Intentar obtener los campos para identificar el campo problemático
            campos = {}
            try:
                campos = import_instance.obtener_campos_con_valor()
            except Exception:
                campos_keys = [c.llave for c in campos_esperados]
                campos = {
                    k: v
                    for k, v in import_instance.__dict__.items()
                    if k in campos_keys
                }

            # Buscar el campo Decimal que causó el error
            campo_error = "Desconocida"
            valor_error = "N/A"

            for campo, valor in campos.items():
                if isinstance(valor, (str, int, float)):
                    try:
                        Decimal(str(valor))
                    except (ConversionSyntax, ValueError, TypeError):
                        try:
                            campo_error = obtener_titulo_campo(import_instance, campo)
                        except Exception:
                            campo_error = campo
                        valor_error = str(valor) if valor is not None else "(vacío)"
                        break

            error_msg = f"El valor '{valor_error}' no es un número decimal válido. Debe ser un número (ejemplo: 10.5, 100, 0.25)."

            errores_detalle.append(
                {
                    "fila": fila,
                    "columna": campo_error,
                    "valor": valor_error,
                    "error": error_msg,
                    "tipo_error": tipo_error,
                }
            )
            LOGGER.warning(
                f"Error de conversión Decimal al importar {import_instance}: {str(e)}"
            )
        except Exception as e:
            cant_con_error += 1
            # Intentar identificar qué campo causó el error
            tipo_error = "Validación"

            # Obtener un mensaje de error más descriptivo
            error_msg = str(e)

            # Limpiar formato técnico de serializer (ErrorDetail)
            # Si el error tiene formato {'campo': [ErrorDetail(string='mensaje', code='...')]}
            import re

            # Extraer el campo del error ANTES de limpiar el mensaje
            campo_del_error = None
            if (
                error_msg.startswith("{'") or error_msg.startswith('{"')
            ) and "ErrorDetail" in error_msg:
                # Extraer el nombre del campo del diccionario: {'descripcion': [...]}
                match_campo = re.search(r"['\"]([^'\"]+)['\"]\s*:\s*\[", error_msg)
                if match_campo:
                    campo_del_error = match_campo.group(1)

            # Guardar campo_del_error para usarlo después
            campo_error_extraido = campo_del_error

            # Detectar si es un error de serializer con ErrorDetail
            # Casos: {'descripcion': [ErrorDetail(...)]} o ErrorDetail(string='...')
            if "ErrorDetail" in error_msg or (
                (error_msg.startswith("{'") or error_msg.startswith('{"'))
                and ("string=" in error_msg or "ErrorDetail" in error_msg)
            ):
                # Extraer todos los mensajes string de ErrorDetail
                mensajes_limpios = []
                # Buscar todos los patrones string='mensaje' o string="mensaje"
                for match in re.finditer(r"string=['\"]([^'\"]+)['\"]", error_msg):
                    mensaje = match.group(1).strip()
                    if mensaje and mensaje not in mensajes_limpios:
                        mensajes_limpios.append(mensaje)

                if mensajes_limpios:
                    error_msg = ". ".join(mensajes_limpios)
                # Si no se encontraron mensajes pero tiene formato de diccionario, intentar otra vez
                elif (
                    error_msg.startswith("{'") or error_msg.startswith('{"')
                ) and "string=" in error_msg:
                    # Buscar cualquier mensaje entre comillas después de string=
                    match_limpio = re.search(r"string=['\"]([^'\"]+)['\"]", error_msg)
                    if match_limpio:
                        error_msg = match_limpio.group(1).strip()

            # Detectar si hay error de transacción
            es_error_transaccion = (
                "transaction" in error_msg.lower()
                or "atomic" in error_msg.lower()
                or "can't execute queries" in error_msg.lower()
            )

            # Intentar obtener los campos sin lanzar otra excepción
            campos = {}
            try:
                if not es_error_transaccion:
                    campos = import_instance.obtener_campos_con_valor()
                else:
                    # Si hay error de transacción, usar __dict__ directamente
                    campos_keys = [c.llave for c in campos_esperados]
                    campos = {
                        k: v
                        for k, v in import_instance.__dict__.items()
                        if k in campos_keys
                    }
            except Exception:
                # Si falla, intentar obtener directamente del __dict__
                # Filtrar solo campos de importación relevantes
                campos_keys = [c.llave for c in campos_esperados]
                campos = {
                    k: v
                    for k, v in import_instance.__dict__.items()
                    if k in campos_keys
                }

            # Detectar errores de foreign key de forma inteligente
            if (
                "matching query does not exist" in error_msg
                or "DoesNotExist" in error_msg
            ):
                # Es un error de foreign key - detectar automáticamente qué campo

                # Estrategia inteligente: Buscar el campo que más probablemente causó el error
                campo_sospechoso = None

                # 1. Buscar campos mencionados en el mensaje de error
                for campo in campos.keys():
                    if campo.lower() in error_msg.lower():
                        campo_sospechoso = campo
                        break

                # 2. Si no encuentra, buscar campos que contengan guión bajo (probable foreign key)
                if not campo_sospechoso:
                    for campo, valor in campos.items():
                        if (
                            "_" in campo and valor
                        ):  # Cualquier campo con guión bajo y valor
                            campo_sospechoso = campo
                            break

                # 3. Como último recurso, tomar el primer campo con valor
                if not campo_sospechoso:
                    for campo, valor in campos.items():
                        if valor:
                            campo_sospechoso = campo
                            break

                if campo_sospechoso:
                    # Obtener título amigable (solo si no hay error de transacción)
                    try:
                        if not es_error_transaccion:
                            titulo_campo = obtener_titulo_campo(
                                import_instance, campo_sospechoso
                            )
                        else:
                            titulo_campo = (
                                campo_sospechoso  # Usar nombre técnico como fallback
                            )
                    except Exception:
                        titulo_campo = (
                            campo_sospechoso if campo_sospechoso else "Desconocida"
                        )

                    valor_campo = campos.get(campo_sospechoso, "N/A")
                    error_msg = f"No se encontró un registro relacionado con '{valor_campo}' en {titulo_campo}. Verifique que exista."
                    tipo_error = "Referencia no encontrada"
            elif hasattr(e, "message_dict"):
                # Para ValidationError de Django - obtener el primer campo con error
                for campo, mensajes in e.message_dict.items():
                    for campo_info in campos_esperados:
                        if campo_info.llave == campo:
                            break

                    getattr(import_instance, campo, "N/A")
                    error_msg = (
                        ", ".join(mensajes) if isinstance(mensajes, list) else mensajes
                    )
                    break
            elif hasattr(e, "messages"):
                error_msg = "; ".join(e.messages)

            # Inicializar variables para detección de campo
            columna_error = "Desconocida"
            valor_error = "Error"

            # Determinar tipo de error
            if es_error_transaccion:
                tipo_error = "Error de transacción"
                error_msg = "Error en la transacción de base de datos. Verifique los datos e intente nuevamente."
            elif "unique" in error_msg.lower() or "duplicate" in error_msg.lower():
                tipo_error = "Valor duplicado"
            elif (
                "required" in error_msg.lower()
                or "null" in error_msg.lower()
                or "es requerido" in error_msg.lower()
            ):
                tipo_error = "Campo requerido"
                # Intentar extraer el campo del mensaje formateado
                # El mensaje puede ser: "El campo 'Naturaleza' (naturaleza) es requerido. Se debe proporcionar un valor."
                import re

                campo_detectado = None

                # Buscar patrón: "campo 'Título' (nombre_tecnico)"
                match_campo = re.search(
                    r"campo\s+'([^']+)'\s+\(([^)]+)\)", error_msg, re.IGNORECASE
                )
                if match_campo:
                    titulo_campo = match_campo.group(1)
                    campo_tecnico = match_campo.group(2)
                    columna_error = titulo_campo
                    valor_error = str(campos.get(campo_tecnico, "(vacío)"))
                    campo_detectado = campo_tecnico
                else:
                    # Buscar patrón: "campo 'nombre'"
                    match_campo_simple = re.search(
                        r"campo\s+'([^']+)'", error_msg, re.IGNORECASE
                    )
                    if match_campo_simple:
                        campo_en_mensaje = match_campo_simple.group(1)
                        # Buscar en campos_esperados por título o llave
                        for campo_info in campos_esperados:
                            if (
                                campo_info.titulo.lower() == campo_en_mensaje.lower()
                                or campo_info.llave.lower() == campo_en_mensaje.lower()
                            ):
                                columna_error = campo_info.titulo
                                valor_error = str(
                                    campos.get(campo_info.llave, "(vacío)")
                                )
                                campo_detectado = campo_info.llave
                                break

                # Si no se detectó con regex, buscar en campos_esperados por nombre técnico
                if not campo_detectado:
                    for campo_info in campos_esperados:
                        campo_llave = campo_info.llave
                        # Buscar el campo en el mensaje (puede estar como "campo 'nombre'" o "(nombre)")
                        if (
                            campo_llave.lower() in error_msg.lower()
                            or campo_info.titulo.lower() in error_msg.lower()
                        ):
                            try:
                                columna_error = campo_info.titulo
                                valor_error = str(campos.get(campo_llave, "(vacío)"))
                                campo_detectado = campo_llave
                                break
                            except Exception:
                                pass

                # Si no se detectó, buscar en campos disponibles
                if not campo_detectado:
                    for campo in campos.keys():
                        if campo.lower() in error_msg.lower():
                            try:
                                titulo_campo = obtener_titulo_campo(
                                    import_instance, campo
                                )
                                columna_error = titulo_campo
                                valor_error = str(campos.get(campo, "N/A"))
                                break
                            except Exception:
                                pass
            elif "invalid" in error_msg.lower() or "no es válido" in error_msg.lower():
                tipo_error = "Formato inválido"
                # Intentar detectar el campo mencionado en el mensaje de error
                for campo in campos.keys():
                    if campo.lower() in error_msg.lower():
                        try:
                            titulo_campo = obtener_titulo_campo(import_instance, campo)
                            # Reemplazar el nombre técnico del campo por el título amigable en el mensaje
                            error_msg = error_msg.replace(
                                f"'{campo}'", f"'{titulo_campo}'"
                            )
                            error_msg = error_msg.replace(
                                f"campo '{campo}'", f"campo '{titulo_campo}'"
                            )
                            columna_error = titulo_campo
                            valor_error = str(campos.get(campo, "N/A"))
                            break
                        except Exception:
                            pass

            # Para campos vacíos o errores de validación - detectar automáticamente
            # NOTA: campos ya está definido arriba en el try/except
            errores_encontrados = []

            # Extraer título_campo del error_msg si ya fue formateado (para foreign keys)
            # Solo si no se detectó antes en el bloque de validación
            if (
                columna_error == "Desconocida"
                and "en " in error_msg
                and "Verifique que exista" in error_msg
            ):
                # Ya fue formateado en el bloque de foreign key
                # Extraer título y valor del mensaje
                import re

                match_titulo = re.search(r"en ([^.]+)\. Verifique", error_msg)
                match_valor = re.search(r"con '([^']+)' en", error_msg)
                if match_titulo:
                    columna_error = match_titulo.group(1)
                if match_valor:
                    valor_error = match_valor.group(1)

            error_msg = asegurar_mensaje_error_usuario(error_msg, e)

            # Buscar TODOS los campos vacíos (no solo el primero)
            # Campos opcionales que no deben validarse como obligatorios
            campos_opcionales = {
                "solicitar_numero_autorizacion",
            }

            dest_model = import_instance.destination_model()
            con_impuesto_licor_ctx = bool(
                getattr(import_instance, "con_impuesto_licor", False)
                or campos.get("con_impuesto_licor")
            )
            for campo, valor in campos.items():
                # Saltar campos opcionales
                if campo in campos_opcionales:
                    continue
                if (
                    campo
                    in (
                        "tipo_impuesto_licor",
                        "tipo_impuesto_licor_descripcion",
                    )
                    and not con_impuesto_licor_ctx
                ):
                    continue
                if campo_importacion_permite_vacio_en_contexto(
                    dest_model, campo, campos
                ):
                    continue

                # Validar que el campo no esté vacío
                # Permitir 0 (cero) como valor válido, solo rechazar None y strings vacíos
                is_empty = valor is None or (
                    isinstance(valor, str) and str(valor).strip() == ""
                )

                if is_empty:
                    # Obtener título amigable (solo si no hay error de transacción)
                    try:
                        if not es_error_transaccion:
                            titulo_campo = obtener_titulo_campo(import_instance, campo)
                        else:
                            titulo_campo = campo  # Usar nombre técnico como fallback
                    except Exception:
                        titulo_campo = campo if campo else "Desconocida"

                    errores_encontrados.append(
                        {
                            "columna": titulo_campo,
                            "valor": "(vacío)",
                            "error": f"El campo '{titulo_campo}' es obligatorio y no puede estar vacío.",
                            "tipo_error": "Campo requerido",
                        }
                    )

            # Si encontramos errores de campos vacíos, agregarlos todos
            if errores_encontrados:
                for error_info in errores_encontrados:
                    errores_detalle.append(
                        {
                            "fila": fila,
                            "columna": error_info["columna"],
                            "valor": error_info["valor"],
                            "error": error_info["error"],
                            "tipo_error": error_info["tipo_error"],
                        }
                    )
            else:
                # Si no hay campos vacíos, pero hubo otro tipo de error
                # Si se detectó un campo específico en el error de validación, usarlo
                if "columna_error" in locals() and columna_error != "Desconocida":
                    errores_detalle.append(
                        {
                            "fila": fila,
                            "columna": columna_error,
                            "valor": (
                                valor_error if "valor_error" in locals() else "Error"
                            ),
                            "error": error_msg,
                            "tipo_error": tipo_error,
                        }
                    )
                else:
                    # Intentar detectar el campo del mensaje de error si no se detectó antes
                    campo_detectado = None
                    valor_campo = valor_error

                    # Si se extrajo el campo del error original, usarlo primero
                    if campo_error_extraido:
                        try:
                            titulo_campo = obtener_titulo_campo(
                                import_instance, campo_error_extraido
                            )
                            campo_detectado = titulo_campo
                            valor_campo = str(campos.get(campo_error_extraido, "N/A"))
                        except Exception:
                            # Si falla, usar el nombre técnico
                            campo_detectado = campo_error_extraido
                            valor_campo = str(campos.get(campo_error_extraido, "N/A"))

                    # Si no se detectó, buscar en el mensaje de error
                    if not campo_detectado:
                        for campo in campos.keys():
                            if campo.lower() in error_msg.lower():
                                try:
                                    titulo_campo = obtener_titulo_campo(
                                        import_instance, campo
                                    )
                                    campo_detectado = titulo_campo
                                    valor_campo = str(campos.get(campo, "N/A"))
                                    break
                                except Exception:
                                    campo_detectado = campo
                                    valor_campo = str(campos.get(campo, "N/A"))
                                    break

                    errores_detalle.append(
                        {
                            "fila": fila,
                            "columna": (
                                campo_detectado if campo_detectado else columna_error
                            ),
                            "valor": valor_campo,
                            "error": error_msg,
                            "tipo_error": tipo_error,
                        }
                    )
            LOGGER.warning(f"Error al importar {import_instance}: {str(e)}")

    return {
        "cant_procesados": cant_procesados,
        "cant_creados": cant_creados,
        "cant_con_error": cant_con_error,
        "errores_detalle": errores_detalle,
    }


def add_or_create_from_excel_handling_exceptions(
    request,
    import_model: Type[ImportModelInterface],
    table: Optional[Enum] = None,
) -> Tuple[bool, Optional[Dict], Dict[str, int]]:
    """
    Retorna:
    - success: bool (True si proceso completó, False si error de validación)
    - error_response: Dict con formato de error o None si no hay error
    - contadores: Dict con cant_procesados, cant_creados, cant_con_error
    """
    contadores = {"cant_procesados": 0, "cant_creados": 0, "cant_con_error": 0}

    def create_error_response(
        message: str,
        solution: str = "Proporcione un archivo excel con datos para importar",
    ):
        return {
            "message": "Problemas con el archivo",
            "errors": [
                {
                    "code": "IMP_001",
                    "message": message,
                    "solution": solution,
                    "field": "archivo",
                }
            ],
        }

    try:
        serializer = AddOrCreateSerialzer(data=request.data)
        serializer.is_valid(raise_exception=True)

        if "file" not in request.FILES:
            return False, create_error_response("Falta el archivo"), contadores

        # Validaciones del archivo
        file = request.FILES["file"]

        if not file.name.endswith((".xlsx", ".xls")):
            return (
                False,
                create_error_response(
                    "El archivo debe ser un archivo Excel (.xlsx o .xls)",
                    "Seleccione un archivo con extensión .xlsx o .xls",
                ),
                contadores,
            )

        if file.size == 0:
            return (
                False,
                create_error_response(
                    "El archivo está vacío (0 KB)",
                    "Proporcione un archivo Excel que contenga datos",
                ),
                contadores,
            )

        try:
            wb = load_workbook(BytesIO(file.read()), data_only=True)
            sheet = wb.active
        except Exception as e:
            return (
                False,
                create_error_response(
                    mensaje_excepcion_importacion(e),
                    "Verifique que el archivo no esté corrupto y sea un Excel válido (.xlsx)",
                ),
                contadores,
            )

        if sheet.max_row <= 1:
            return (
                False,
                create_error_response(
                    "El archivo no contiene datos para importar (solo tiene encabezados o está vacío)",
                    "Agregue filas con datos después de los encabezados",
                ),
                contadores,
            )

        try:
            kwargs = {}
            if table:
                kwargs["table"] = table
            destination_model = import_model(**kwargs).destination_model()
            campos_esperados = destination_model.obtener_campos_importar()

            if sheet.max_column < 1:
                return (
                    False,
                    create_error_response(
                        "El archivo no tiene columnas de datos",
                        "Incluya al menos la columna «Descripción» en la primera fila",
                    ),
                    contadores,
                )

        except Exception as e:
            return (
                False,
                create_error_response(
                    mensaje_excepcion_importacion(e),
                    "Descargue la plantilla oficial y no modifique los encabezados de las columnas",
                ),
                contadores,
            )

        file.seek(0)

        try:
            resultado = add_or_create_from_excel(
                file,
                import_model,
                table,
                serializer.data.get("only_create", False),
            )
        except ConversionSyntax as e:
            # Capturar ConversionSyntax que pueda ocurrir dentro de add_or_create_from_excel
            return (
                False,
                create_error_response(
                    "Error de formato numérico: El archivo contiene valores que no son números decimales válidos. "
                    "Verifique que los campos numéricos contengan solo números (ejemplo: 10.5, 100, 0.25).",
                    "Revise el archivo Excel y asegúrese de que los campos numéricos contengan valores válidos.",
                ),
                contadores,
            )

        contadores = {
            "cant_procesados": resultado["cant_procesados"],
            "cant_creados": resultado["cant_creados"],
            "cant_con_error": resultado["cant_con_error"],
            "errores_detalle": resultado.get("errores_detalle") or [],
        }

        # Si hay errores, generar archivo de errores en S3
        if resultado.get("errores_detalle") and resultado["cant_con_error"] > 0:
            try:
                from .s3_error_reports import generate_error_report_s3

                # Obtener nombre del modelo para el reporte
                kwargs = {}
                if table:
                    kwargs["table"] = table
                destination_model = import_model(**kwargs).destination_model()
                nombre_modelo = destination_model._meta.verbose_name

                # Generar reporte
                url_reporte = generate_error_report_s3(
                    resultado["errores_detalle"],
                    nombre_modelo,
                    request=request,
                )

                if url_reporte:
                    contadores["archivo_errores"] = url_reporte

            except Exception as e:
                LOGGER.warning(f"No se pudo generar el archivo de errores: {str(e)}")

        return True, None, contadores  # Proceso completado exitosamente

    except NotImplementedError:
        return (
            False,
            create_error_response(
                f"No hay una importación implementada para esta tabla {table}",
                "Contacte al administrador del sistema",
            ),
            contadores,
        )
    except ConversionSyntax as e:
        # Capturar específicamente errores de conversión Decimal
        return (
            False,
            create_error_response(
                "Error de formato numérico: El archivo contiene valores que no son números decimales válidos. "
                "Verifique que los campos numéricos contengan solo números (ejemplo: 10.5, 100, 0.25).",
                "Revise el archivo Excel y asegúrese de que los campos numéricos contengan valores válidos.",
            ),
            contadores,
        )
    except Exception as e:
        # Verificar si el error contiene información sobre ConversionSyntax
        error_str = str(e)
        error_type_str = str(type(e))

        if "ConversionSyntax" in error_str or "ConversionSyntax" in error_type_str:
            return (
                False,
                create_error_response(
                    "Error de formato numérico: El archivo contiene valores que no son números decimales válidos. "
                    "Verifique que los campos numéricos contengan solo números (ejemplo: 10.5, 100, 0.25).",
                    "Revise el archivo Excel y asegúrese de que los campos numéricos contengan valores válidos.",
                ),
                contadores,
            )

        return (
            False,
            create_error_response(
                mensaje_excepcion_importacion(e),
                "Revise el archivo con la plantilla oficial o contacte al administrador si el problema continúa",
            ),
            contadores,
        )


def get_import_instances_from_excel_price(
    file,
    import_model: Type[Union[ImportModelInterface, NamedTuple]],
    table: Optional[Enum],
) -> Iterable[ImportModelInterface]:
    wb = load_workbook(BytesIO(file.read()), data_only=True)
    sheet = wb.active

    kwargs = {}
    if table:
        kwargs["table"] = table
    destination_model = import_model(**kwargs).destination_model()

    campos = destination_model.obtener_campos_importar_precio()
    keys = tuple(c.llave for c in campos)
    types = tuple(c.tipo for c in campos)
    instances = []

    data = tuple(
        tuple(cell.value for cell in row)
        for row in list(sheet.rows)[1:]  # Omits cabecera on first raw
    )

    for row in data:
        if not any(row):
            continue
        clean_values = tuple(
            _parse_type(type_, value) for type_, value in zip(types, row)
        )
        instance_values = dict(zip(keys, clean_values))
        if table:
            instance_values["table"] = table
        new_instance = import_model.init(**instance_values)
        instances.append(new_instance)

    return instances
