"""
Validación amigable de valores Excel antes de crear instancias de importación.
"""

import logging
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, List, Optional, Tuple, Type

from django.core.exceptions import FieldError, ObjectDoesNotExist, ValidationError
from django.db import DatabaseError, IntegrityError, models

from ewoa.core.models.mixins import CampoDescripcionTipoImportar
from ewoa.core.models.unidad_medida import UnidadDeMedida
from ewoa.importer.fk_resolve import (
    mensaje_catalogo_no_encontrado,
    resolve_by_descripcion,
    resolve_ibua_tarifa,
    resolve_tarifa_iva_importacion,
)
from ewoa.inventory.models.grupo import Grupo, Subgrupo
from ewoa.inventory.models.productos import AIUComponenteChoices
from ewoa.inventory.models.tasa_impuestos import (
    DianIbuaTarifa,
    DianTarifaInc,
    DianTarifaIva,
    DianTiposImpuestoLicorTipo,
)

LOGGER = logging.getLogger(__name__)

# llave → (modelo, campo % opcional, campos de búsqueda opcionales)
CATALOGOS_IMPORTACION_FK: dict[
    str, Tuple[Type[models.Model], Optional[str], Optional[tuple]]
] = {
    "unidad_medida_descripcion": (UnidadDeMedida, None, ("descripcion", "codigo")),
    "grupo_descripcion": (Grupo, None, ("descripcion",)),
    "subgrupo_descripcion": (Subgrupo, None, ("descripcion",)),
    "tarifa_iva_descripcion": (DianTarifaIva, "porcentaje", None),
    "tarifa_inc_descripcion": (DianTarifaInc, "porcentaje", None),
    "tipo_impuesto_licor_descripcion": (DianTiposImpuestoLicorTipo, None, None),
}

# Importación de productos: única columna obligatoria en Excel
CAMPOS_OBLIGATORIOS_PRODUCTO: Tuple[Tuple[str, str], ...] = (
    ("descripcion", "Descripción"),
)

CAMPOS_OBLIGATORIOS_TERCERO: Tuple[Tuple[str, str], ...] = (
    ("tipo_identificacion_codigo", "Tipo De Identificación"),
    ("identificacion", "Identificación"),
)

CAMPOS_OBLIGATORIOS_TIPO_INVENTARIO: Tuple[Tuple[str, str], ...] = (
    ("descripcion", "Descripción"),
)

CAMPOS_OBLIGATORIOS_PAIS: Tuple[Tuple[str, str], ...] = (
    ("descripcion", "Descripción"),
)

CAMPOS_OBLIGATORIOS_TIPO_DOCUMENTO: Tuple[Tuple[str, str], ...] = (
    ("descripcion", "Descripción"),
    ("naturaleza", "Naturaleza"),
)

CAMPOS_OBLIGATORIOS_FORMA_PAGO: Tuple[Tuple[str, str], ...] = (
    ("descripcion", "Descripción"),
)

CAMPOS_OBLIGATORIOS_CUENTA_BANCARIA: Tuple[Tuple[str, str], ...] = (
    ("banco_caja_descripcion", "Banco / caja"),
    ("numero_cuenta", "Números de cuenta"),
)

AIU_COMPONENTE_OPCIONES = [
    (choice.value, choice.label) for choice in AIUComponenteChoices
]

_BOOL_ACEPTADOS = frozenset(
    {
        "1",
        "0",
        "y",
        "n",
        "yes",
        "no",
        "si",
        "sí",
        "s",
        "true",
        "false",
        "verdadero",
        "falso",
    }
)


def _valor_vacio(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not str(value).strip())


def _valor_vacio_tarifa_inc_opcional(value: Any) -> bool:
    """
    Tarifa INC es opcional: celda vacía, 0 o 0% significa «sin INC».
    """
    if _valor_vacio(value):
        return True
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float, Decimal)):
        try:
            return Decimal(str(value)) == 0
        except (InvalidOperation, ValueError, TypeError):
            return False
    texto = str(value).strip().lower().replace("%", "").strip()
    if not texto:
        return True
    try:
        return Decimal(texto.replace(",", ".")) == 0
    except (InvalidOperation, ValueError, TypeError):
        return False


def normalizar_tarifa_inc_importacion(value: Any) -> Optional[Any]:
    """
    Convierte 0 / 0% en None para no exigir catálogo INC.
    """
    if _valor_vacio_tarifa_inc_opcional(value):
        return None
    return value


def _es_importacion_producto(campos: List[CampoDescripcionTipoImportar]) -> bool:
    llaves = {c.llave for c in campos}
    return "tarifa_iva_descripcion" in llaves and "unidad_medida_descripcion" in llaves


def _es_importacion_tercero(campos: List[CampoDescripcionTipoImportar]) -> bool:
    llaves = {c.llave for c in campos}
    return "tipo_identificacion_codigo" in llaves and "identificacion" in llaves


def _es_importacion_tipo_inventario(campos: List[CampoDescripcionTipoImportar]) -> bool:
    llaves = {c.llave for c in campos}
    return "controla_inventario" in llaves and "es_servicio" in llaves


def _es_importacion_pais(campos: List[CampoDescripcionTipoImportar]) -> bool:
    llaves = {c.llave for c in campos}
    return "codigo_dane" in llaves and "faclatam_id" in llaves


def _es_importacion_tipo_documento(campos: List[CampoDescripcionTipoImportar]) -> bool:
    llaves = {c.llave for c in campos}
    return "cab_req_forma_pago" in llaves and "naturaleza" in llaves


def _es_importacion_forma_pago(campos: List[CampoDescripcionTipoImportar]) -> bool:
    llaves = {c.llave for c in campos}
    return "medio_pago_dian_codigo" in llaves and "metodo_pago_dian" in llaves


def _es_importacion_plan_de_cuentas(campos: List[CampoDescripcionTipoImportar]) -> bool:
    llaves = {c.llave for c in campos}
    return (
        "cuenta_contable" in llaves
        and "cuenta_padre_contable" in llaves
        and "tipo_cuenta" in llaves
        and "naturaleza" in llaves
    )


def _es_importacion_cuenta_bancaria(campos: List[CampoDescripcionTipoImportar]) -> bool:
    llaves = {c.llave for c in campos}
    return "banco_caja_descripcion" in llaves and "numero_cuenta" in llaves


def _es_importacion_cartera(campos: List[CampoDescripcionTipoImportar]) -> bool:
    llaves = {c.llave for c in campos}
    return (
        "tercero_identificacion" in llaves
        and "numero_factura" in llaves
        and "fecha_vencimiento" in llaves
    )


def validar_campos_obligatorios_cuenta_bancaria(
    valores: dict[str, Any],
) -> List[Tuple[str, str]]:
    return _validar_campos_obligatorios_generico(
        valores, CAMPOS_OBLIGATORIOS_CUENTA_BANCARIA
    )


def validar_campos_obligatorios_plan_de_cuentas(
    valores: dict[str, Any],
) -> List[Tuple[str, str]]:
    errores: List[Tuple[str, str]] = []
    if _valor_vacio(valores.get("cuenta_contable")):
        errores.append(("Cuenta contable", "La cuenta contable es obligatoria."))
    if _valor_vacio(valores.get("descripcion")):
        errores.append(("Descripción", "La descripción es obligatoria."))
    if _valor_vacio(valores.get("tipo_cuenta")):
        errores.append(("Tipo cuenta", "El tipo de cuenta es obligatorio."))
    if _valor_vacio(valores.get("naturaleza")):
        errores.append(("Naturaleza", "La naturaleza es obligatoria."))
    return errores


def normalizar_identificacion_excel(value: Any) -> Optional[str]:
    """
    Normaliza NIT/identificación leída como número en Excel (evita '900123456.0').
    """
    if _valor_vacio(value):
        return None
    if isinstance(value, (int, float)):
        try:
            as_int = int(value)
            if isinstance(value, float) and value != as_int:
                return str(value).strip()
            return str(as_int)
        except (ValueError, OverflowError):
            return str(value).strip()
    texto = str(value).strip()
    if texto.endswith(".0") and texto.replace(".0", "").isdigit():
        return texto[:-2]
    return texto


_FORMATOS_FECHA_IMPORTACION = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
)


def mensaje_error_fecha_importacion(value: Any, exc: Optional[Exception] = None) -> str:
    """Traduce errores de fecha (p.

    ej. día 32) a español claro.
    """
    raw = str(exc or "").lower()
    valor = str(value).strip() if value is not None else "(vacío)"
    if "day is out of range" in raw or "out of range for month" in raw:
        return (
            f"La fecha '{valor}' no es válida: el día no existe para ese mes "
            "(ej. febrero no tiene día 30)."
        )
    if "month must be in" in raw or "invalid month" in raw:
        return f"La fecha '{valor}' no es válida: el mes debe estar entre 1 y 12."
    if "year" in raw and "out of range" in raw:
        return f"La fecha '{valor}' no es válida: revise el año."
    return (
        f"El valor '{valor}' no tiene un formato de fecha válido. "
        "Use AAAA-MM-DD, AAAA/MM/DD, DD/MM/AAAA o DD-MM-AAAA "
        "(ejemplo: 2026-07-01 o 01/07/2026)."
    )


def parse_fecha_importacion_excel(value: Any) -> date:
    """
    Convierte fecha Excel admitiendo ISO, barras y día/mes/año.
    """
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if _valor_vacio(value):
        raise ValueError("La fecha es obligatoria.")

    from django.utils.dateparse import parse_date as django_parse_date

    texto = str(value).strip()
    try:
        parsed = django_parse_date(texto)
        if parsed:
            return parsed
    except ValueError as exc:
        raise ValueError(mensaje_error_fecha_importacion(value, exc)) from exc

    ultimo_error: Optional[ValueError] = None
    for fmt in _FORMATOS_FECHA_IMPORTACION:
        try:
            return datetime.strptime(texto, fmt).date()
        except ValueError as exc:
            ultimo_error = exc
            continue
    raise ValueError(
        mensaje_error_fecha_importacion(value, ultimo_error)
    ) from ultimo_error


def _validar_tercero_cartera(identificacion: str) -> Optional[str]:
    from ewoa.common.models.tercero import Tercero

    try:
        tercero = Tercero.objects.get(identificacion=identificacion)
    except Tercero.DoesNotExist:
        return f"No existe tercero con identificación {identificacion}."
    if not tercero.activo:
        return f"El tercero {identificacion} no está activo."
    return None


def _resolver_tipo_identificacion_import(valor: Any):
    from ewoa.common.models.tercero import TipoDeIdentificacion

    texto = str(valor or "").strip()
    if not texto:
        return None
    try:
        return TipoDeIdentificacion.objects.get(codigo_dian=texto)
    except TipoDeIdentificacion.DoesNotExist:
        return TipoDeIdentificacion.objects.filter(descripcion=texto).first()


def _resolver_partes_nombre_tercero(valores: dict[str, Any]) -> tuple[str, str]:
    nombre_1 = str(valores.get("nombre_1") or "").strip()
    apellido_1 = str(valores.get("apellido_1") or "").strip()

    if not nombre_1 and valores.get("nombres"):
        partes = str(valores.get("nombres") or "").strip().split(maxsplit=1)
        nombre_1 = partes[0] if partes else ""

    if not apellido_1 and valores.get("apellidos"):
        partes = str(valores.get("apellidos") or "").strip().split(maxsplit=1)
        apellido_1 = partes[0] if partes else ""

    return nombre_1, apellido_1


def validar_campos_obligatorios_tercero(
    valores: dict[str, Any],
) -> List[Tuple[str, str]]:
    """
    Valida campos obligatorios y nombres o razón social según tipo de identificación.
    """
    errores: List[Tuple[str, str]] = []

    for llave, titulo in CAMPOS_OBLIGATORIOS_TERCERO:
        if _valor_vacio(valores.get(llave)):
            errores.append(
                (titulo, f"'{titulo}' es obligatorio y no puede estar vacío.")
            )

    if errores:
        return errores

    tipo = _resolver_tipo_identificacion_import(
        valores.get("tipo_identificacion_codigo")
    )
    if tipo is None:
        valor_tipo = valores.get("tipo_identificacion_codigo")
        errores.append(
            (
                "Tipo De Identificación",
                f"No se encontró el tipo de identificación '{valor_tipo}'. "
                "Use el código DIAN configurado en el sistema (ej. 13, 31).",
            )
        )
        return errores

    nombre_1, apellido_1 = _resolver_partes_nombre_tercero(valores)

    if tipo.requiere_nombre_completo:
        if not nombre_1:
            errores.append(
                (
                    "Primer Nombre",
                    "Debe indicar Primer Nombre cuando el tipo de identificación "
                    "requiere nombre completo.",
                )
            )
        if not apellido_1:
            errores.append(
                (
                    "Primer Apellido",
                    "Debe indicar Primer Apellido cuando el tipo de identificación "
                    "requiere nombre completo.",
                )
            )
        return errores

    if _valor_vacio(valores.get("descripcion")):
        errores.append(
            (
                "Razón Social",
                "Debe indicar Razón Social cuando el tipo de identificación "
                "no requiere nombre completo.",
            )
        )
    return errores


def _etiquetas_opciones_texto(opciones: List[Tuple[Any, Any]]) -> str:
    return ", ".join(str(etiqueta) for _, etiqueta in opciones)


def _normalizar_para_comparacion(value: str) -> str:
    return " ".join(str(value or "").strip().lower().split())


def valor_coincide_opciones_flex(value: Any, opciones: List[Tuple[str, str]]) -> bool:
    texto = _normalizar_para_comparacion(str(value))
    for valor, etiqueta in opciones:
        if texto == _normalizar_para_comparacion(valor):
            return True
        if texto == _normalizar_para_comparacion(etiqueta):
            return True
        try:
            num_val = float(str(value).strip().replace(",", "."))
            num_opc = float(str(valor).strip().replace(",", "."))
            if num_val == num_opc:
                return True
        except (TypeError, ValueError):
            pass
    return False


def _normalizar_operador_crediticio_importacion(value: Any) -> Any:
    """Operador crediticio solo admite 0 (No) o 2 (Si opcional).

    En Excel suele usarse 1 como en otros campos «requerido»; aquí se interpreta como
    opcional.
    """
    if _valor_vacio(value):
        return value
    texto = _normalizar_para_comparacion(value)
    if texto in ("1", "si", "sí", "s", "yes", "si requerido", "si req"):
        return 2
    try:
        if int(float(str(value).strip().replace(",", "."))) == 1:
            return 2
    except (TypeError, ValueError):
        pass
    return value


def normalizar_valores_fila_importacion(
    campos: List[CampoDescripcionTipoImportar],
    valores: dict[str, Any],
) -> None:
    """
    Ajusta alias de importación antes de validar o crear la instancia.
    """
    if _es_importacion_producto(campos) and "tarifa_inc_descripcion" in valores:
        valores["tarifa_inc_descripcion"] = normalizar_tarifa_inc_importacion(
            valores.get("tarifa_inc_descripcion")
        )
    if not _es_importacion_tipo_documento(campos):
        return
    if "cab_req_operador_crediticio" in valores:
        valores["cab_req_operador_crediticio"] = (
            _normalizar_operador_crediticio_importacion(
                valores.get("cab_req_operador_crediticio")
            )
        )


def extraer_error_importacion(exc: BaseException) -> dict[str, str]:
    """
    Mensaje, campo y tipo para el reporte Excel.
    """
    from rest_framework.exceptions import APIException

    detail = getattr(exc, "detail", None)
    if isinstance(exc, APIException) or isinstance(detail, dict):
        if isinstance(detail, dict):
            errors = detail.get("errors") or []
            if errors and isinstance(errors[0], dict):
                err0 = errors[0]
                message = err0.get("message") or detail.get("message") or str(exc)
                field = err0.get("field") or ""
                return {
                    "message": str(message),
                    "field": str(field) if field is not None else "",
                    "tipo_error": "Validación",
                }
            if detail.get("message"):
                return {
                    "message": str(detail.get("message")),
                    "field": "",
                    "tipo_error": "Validación",
                }

    if isinstance(exc, ValueError):
        return {
            "message": str(exc),
            "field": "",
            "tipo_error": "Validación",
        }

    return {}


def mensaje_excepcion_importacion(exc: BaseException) -> str:
    """Convierte errores técnicos en mensajes que puede entender un usuario final.

    Los detalles técnicos quedan solo en el log del servidor.
    """
    detalle = extraer_error_importacion(exc)
    if detalle.get("message") and not es_mensaje_tecnico_para_usuario(
        detalle["message"]
    ):
        return detalle["message"]

    if isinstance(exc, ValueError):
        msg = str(exc)
        if msg.startswith("[CAMPO:"):
            return msg.split("]", 1)[-1].strip()
        msg_l = msg.lower()
        if "day is out of range" in msg_l or "out of range for month" in msg_l:
            return mensaje_error_fecha_importacion("", exc)
        return msg

    if isinstance(exc, ObjectDoesNotExist):
        return (
            "No se encontró el valor en el catálogo del sistema. "
            "Use los mismos nombres que aparecen en las tablas de configuración."
        )

    # Ciudad/región homónimas u otros .get() ambiguos
    if (
        exc.__class__.__name__ == "MultipleObjectsReturned"
        or "MultipleObjectsReturned" in type(exc).__name__
    ):
        return (
            "Hay más de un registro con el mismo nombre en el catálogo "
            "(p. ej. ciudades homónimas). Indique también la región "
            "(ej. 'La Unión / Antioquia') o el código DANE."
        )

    if isinstance(exc, TypeError):
        msg_l = str(exc).lower()
        if "expected a number but got" in msg_l:
            return (
                "Un valor de catálogo (tarifa de IVA, unidad, grupo, etc.) no se "
                "pudo interpretar. Revise que exista en el sistema o use la "
                "plantilla de importación."
            )

    if isinstance(exc, ValidationError):
        if hasattr(exc, "message_dict"):
            partes = []
            for msgs in exc.message_dict.values():
                if isinstance(msgs, list):
                    partes.extend(str(m) for m in msgs)
                else:
                    partes.append(str(msgs))
            if partes:
                return ". ".join(partes)
        if hasattr(exc, "messages"):
            return ". ".join(str(m) for m in exc.messages)
        return str(exc)

    if isinstance(exc, FieldError):
        msg = str(exc)
        if "descripcion" in msg and "anio" in msg:
            return (
                "En 'Tarifa de ibua (año)' debe indicar solo el año (ej. 2025). "
                "Deje la celda vacía si el producto no aplica a IBUA."
            )
        return (
            "Uno de los valores del catálogo no es válido. Revise unidad de medida, "
            "grupo, subgrupo y tarifas según lo configurado en el sistema."
        )

    msg = str(exc)
    if "ConversionSyntax" in msg or "InvalidOperation" in msg:
        return (
            "Hay un valor numérico con formato incorrecto. "
            "Use solo números (ej. 10.5, 100, 0)."
        )
    if "unique" in msg.lower() or "duplicate" in msg.lower():
        return "Ya existe un registro con el mismo código o descripción."
    if isinstance(exc, (IntegrityError, DatabaseError)) or _es_error_sql_postgres(msg):
        LOGGER.exception("Error de base de datos en importación (oculto al usuario)")
        return (
            "No se pudo guardar esta fila. Verifique que los datos sean correctos "
            "e intente de nuevo. Si el problema continúa, contacte a soporte."
        )
    if "matching query does not exist" in msg or "DoesNotExist" in msg:
        return (
            "No se encontró el valor en el catálogo. "
            "Verifique unidad, grupo, subgrupo y tarifas."
        )
    if "badzipfile" in msg.lower() or "not a zip file" in msg.lower():
        return (
            "El archivo no es un Excel válido o está dañado. "
            "Guarde de nuevo el libro como .xlsx e intente otra vez."
        )
    if "openpyxl" in msg.lower() or "invalid file" in msg.lower():
        return (
            "No se pudo leer el archivo Excel. "
            "Use la plantilla descargada desde el sistema (.xlsx)."
        )

    LOGGER.exception("Error técnico en importación (oculto al usuario)")
    return (
        "No se pudo validar esta fila. Revise los catálogos (unidad, grupo, tarifas) "
        "o descargue la plantilla oficial desde el botón 'Descargar plantilla'."
    )


def _validar_booleano(campo: CampoDescripcionTipoImportar, value: Any) -> Optional[str]:
    if _valor_vacio(value):
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) and value in (0, 1):
        return None
    if (
        isinstance(value, str)
        and _normalizar_para_comparacion(value) in _BOOL_ACEPTADOS
    ):
        return None
    return (
        f"En '{campo.titulo}' use Sí/No, 1/0, true/false o deje la celda vacía "
        f"(valor recibido: '{value}')."
    )


def _validar_decimal(campo: CampoDescripcionTipoImportar, value: Any) -> Optional[str]:
    if _valor_vacio(value):
        return None
    if isinstance(value, Decimal):
        return None
    if isinstance(value, (int, float)):
        return None
    try:
        Decimal(str(value).strip().replace(",", "."))
        return None
    except (InvalidOperation, ValueError, TypeError):
        return (
            f"En '{campo.titulo}' el valor '{value}' no es un número válido "
            f"(ej. 10.5, 100, 0)."
        )


def _validar_fecha(campo: CampoDescripcionTipoImportar, value: Any) -> Optional[str]:
    if _valor_vacio(value):
        return None
    if isinstance(value, (date, datetime)):
        return None
    texto = str(value).strip()
    if _try_parse_date(texto):
        return None
    return (
        f"En '{campo.titulo}' use una fecha válida "
        "(ej. 2026-07-01, 2026/07/01, 01/07/2026 o 01-07-2026) "
        f"o deje la celda vacía. Valor: '{value}'."
    )


def _try_parse_date(texto: str) -> bool:
    try:
        parse_fecha_importacion_excel(texto)
        return True
    except ValueError:
        return False


def mensaje_tarifa_iva_regimen_importacion(tarifa: DianTarifaIva) -> Optional[str]:
    """
    Mensaje de error si la tarifa no aplica al régimen de la empresa.
    """
    from ewoa.core.errors.errores_parametrizacion_inicial import (
        ParametrizacionTarifaIvaRegimenError,
    )
    from ewoa.inventory.services.tarifa_iva_regimen import (
        empresa_es_responsable_de_iva,
        validar_tarifa_iva_para_regimen,
    )

    responsable = empresa_es_responsable_de_iva()
    try:
        validar_tarifa_iva_para_regimen(tarifa, responsable_iva=responsable)
    except ParametrizacionTarifaIvaRegimenError as exc:
        err = exc.detail["errors"][0]
        sol = err.get("solution", "")
        return f"{err['message']} {sol}".strip()
    return None


def _resolver_catalogo(
    model_class: Type[models.Model],
    value: Any,
    percent_field: Optional[str],
    lookup_fields: Optional[tuple] = None,
) -> bool:
    try:
        resolve_by_descripcion(
            model_class,
            value,
            percent_field=percent_field,
            lookup_fields=lookup_fields,
        )
        return True
    except (ObjectDoesNotExist, FieldError):
        return False


def validar_valor_campo_importacion(
    campo: CampoDescripcionTipoImportar,
    value: Any,
    *,
    con_impuesto_licor: bool = False,
) -> Optional[str]:
    """Valida un valor de celda.

    Retorna mensaje de error o None si es válido.
    """
    if campo.tipo == bool:
        err = _validar_booleano(campo, value)
        if err:
            return err

    if campo.tipo == Decimal:
        err = _validar_decimal(campo, value)
        if err:
            return err
        if campo.llave == "precio" and not _valor_vacio(value):
            try:
                if Decimal(str(value).strip().replace(",", ".")) < 0:
                    return f"En '{campo.titulo}' el valor no puede ser negativo."
            except (InvalidOperation, ValueError, TypeError):
                pass

    if campo.llave == "fecha_creacion":
        err = _validar_fecha(campo, value)
        if err:
            return err

    if campo.llave == "tarifa_inc_descripcion" and _valor_vacio_tarifa_inc_opcional(
        value
    ):
        return None

    if _valor_vacio(value):
        if campo.llave == "tipo_impuesto_licor_descripcion":
            if not con_impuesto_licor:
                return None
            return f"'{campo.titulo}' es obligatorio cuando 'Con impuesto licor' está activo."
        return None

    if campo.llave == "aiu_componente":
        if not valor_coincide_opciones_flex(value, AIU_COMPONENTE_OPCIONES):
            return (
                f"En '{campo.titulo}' el valor '{value}' no es válido. "
                f"Opciones: {_etiquetas_opciones_texto(AIU_COMPONENTE_OPCIONES)}."
            )
        return None

    if campo.llave == "tarifa_iva_descripcion":
        try:
            tarifa = resolve_tarifa_iva_importacion(value)
        except ValueError as exc:
            return str(exc)
        except ObjectDoesNotExist:
            return mensaje_catalogo_no_encontrado(value, campo.titulo, DianTarifaIva)
        err_reg = mensaje_tarifa_iva_regimen_importacion(tarifa)
        if err_reg:
            return err_reg
        return None

    if campo.llave in CATALOGOS_IMPORTACION_FK:
        if campo.llave == "tipo_impuesto_licor_descripcion" and not con_impuesto_licor:
            return None
        model_class, percent_field, lookup_fields = CATALOGOS_IMPORTACION_FK[
            campo.llave
        ]
        if _resolver_catalogo(
            model_class, value, percent_field, lookup_fields=lookup_fields
        ):
            return None
        return mensaje_catalogo_no_encontrado(value, campo.titulo, model_class)

    if campo.opciones:
        if valor_coincide_opciones_flex(value, campo.opciones):
            return None
        if campo.llave == "cab_req_operador_crediticio":
            try:
                v = int(float(str(value).strip().replace(",", ".")))
            except (TypeError, ValueError):
                v = None
            if v == 1:
                return (
                    f"En '{campo.titulo}' el valor '1' (Si requerido) no aplica. "
                    f"Use 2 (Si opcional) o 0 (No)."
                )
        return (
            f"En '{campo.titulo}' el valor '{value}' no es válido. "
            f"Opciones: {_etiquetas_opciones_texto(campo.opciones)}."
        )

    if campo.llave == "tarifa_ibua_anio":
        try:
            resolve_ibua_tarifa(DianIbuaTarifa, value)
            return None
        except ObjectDoesNotExist:
            return mensaje_catalogo_no_encontrado(
                value, "tarifas IBUA (año, ej. 2025)", DianIbuaTarifa
            )

    if campo.llave == "faclatam_id":
        try:
            entero = int(str(value).strip())
        except (TypeError, ValueError):
            return (
                f"En '{campo.titulo}' use un número entero mayor o igual a 1, "
                f"o deje la celda vacía (valor recibido: '{value}')."
            )
        if entero < 1:
            return (
                f"En '{campo.titulo}' el valor debe ser mayor o igual a 1 "
                f"(valor recibido: '{value}')."
            )
        return None

    if campo.llave == "codigo_dane" and not _valor_vacio(value):
        texto = str(value).strip()
        if len(texto) > 3:
            return (
                f"En '{campo.titulo}' admite máximo 3 caracteres "
                f"(valor recibido: '{value}')."
            )

    if campo.llave == "codigo_iso" and not _valor_vacio(value):
        texto = str(value).strip()
        if len(texto) > 2:
            return (
                f"En '{campo.titulo}' admite máximo 2 caracteres "
                f"(valor recibido: '{value}')."
            )

    return None


def validar_campos_obligatorios_producto(
    valores: dict[str, Any],
) -> List[Tuple[str, str]]:
    """
    Retorna lista de (titulo, mensaje) por cada obligatorio vacío.
    """
    errores: List[Tuple[str, str]] = []
    for llave, titulo in CAMPOS_OBLIGATORIOS_PRODUCTO:
        if _valor_vacio(valores.get(llave)):
            errores.append(
                (titulo, f"'{titulo}' es obligatorio y no puede estar vacío.")
            )
    return errores


def _validar_campos_obligatorios_generico(
    valores: dict[str, Any],
    obligatorios: Tuple[Tuple[str, str], ...],
) -> List[Tuple[str, str]]:
    errores: List[Tuple[str, str]] = []
    for llave, titulo in obligatorios:
        if _valor_vacio(valores.get(llave)):
            errores.append(
                (titulo, f"'{titulo}' es obligatorio y no puede estar vacío.")
            )
    return errores


def validar_campos_obligatorios_tipo_inventario(
    valores: dict[str, Any],
) -> List[Tuple[str, str]]:
    return _validar_campos_obligatorios_generico(
        valores, CAMPOS_OBLIGATORIOS_TIPO_INVENTARIO
    )


def validar_campos_obligatorios_pais(
    valores: dict[str, Any],
) -> List[Tuple[str, str]]:
    return _validar_campos_obligatorios_generico(valores, CAMPOS_OBLIGATORIOS_PAIS)


def validar_campos_obligatorios_tipo_documento(
    valores: dict[str, Any],
) -> List[Tuple[str, str]]:
    return _validar_campos_obligatorios_generico(
        valores, CAMPOS_OBLIGATORIOS_TIPO_DOCUMENTO
    )


def validar_campos_obligatorios_forma_pago(
    valores: dict[str, Any],
) -> List[Tuple[str, str]]:
    return _validar_campos_obligatorios_generico(
        valores, CAMPOS_OBLIGATORIOS_FORMA_PAGO
    )


def validar_fila_importacion(
    campos: List[CampoDescripcionTipoImportar],
    valores: dict[str, Any],
) -> List[Tuple[str, str, str]]:
    """Valida una fila completa del Excel.

    Retorna lista de (titulo_columna, valor_celda, mensaje_error).
    """
    normalizar_valores_fila_importacion(campos, valores)
    resultados: List[Tuple[str, str, str]] = []
    con_impuesto_licor = bool(valores.get("con_impuesto_licor"))

    if _es_importacion_producto(campos):
        for titulo, mensaje in validar_campos_obligatorios_producto(valores):
            llave = next((c.llave for c in campos if c.titulo == titulo), titulo)
            raw = valores.get(llave, "")
            resultados.append(
                (titulo, str(raw) if not _valor_vacio(raw) else "(vacío)", mensaje)
            )

    if _es_importacion_tercero(campos):
        for titulo, mensaje in validar_campos_obligatorios_tercero(valores):
            llave = next((c.llave for c in campos if c.titulo == titulo), titulo)
            raw = valores.get(llave, "")
            resultados.append(
                (titulo, str(raw) if not _valor_vacio(raw) else "(vacío)", mensaje)
            )

    if _es_importacion_tipo_inventario(campos):
        for titulo, mensaje in validar_campos_obligatorios_tipo_inventario(valores):
            llave = next((c.llave for c in campos if c.titulo == titulo), titulo)
            raw = valores.get(llave, "")
            resultados.append(
                (titulo, str(raw) if not _valor_vacio(raw) else "(vacío)", mensaje)
            )

    if _es_importacion_pais(campos):
        for titulo, mensaje in validar_campos_obligatorios_pais(valores):
            llave = next((c.llave for c in campos if c.titulo == titulo), titulo)
            raw = valores.get(llave, "")
            resultados.append(
                (titulo, str(raw) if not _valor_vacio(raw) else "(vacío)", mensaje)
            )

    if _es_importacion_tipo_documento(campos):
        for titulo, mensaje in validar_campos_obligatorios_tipo_documento(valores):
            llave = next((c.llave for c in campos if c.titulo == titulo), titulo)
            raw = valores.get(llave, "")
            resultados.append(
                (titulo, str(raw) if not _valor_vacio(raw) else "(vacío)", mensaje)
            )

    if _es_importacion_forma_pago(campos):
        for titulo, mensaje in validar_campos_obligatorios_forma_pago(valores):
            llave = next((c.llave for c in campos if c.titulo == titulo), titulo)
            raw = valores.get(llave, "")
            resultados.append(
                (titulo, str(raw) if not _valor_vacio(raw) else "(vacío)", mensaje)
            )

    if _es_importacion_plan_de_cuentas(campos):
        for titulo, mensaje in validar_campos_obligatorios_plan_de_cuentas(valores):
            llave = next((c.llave for c in campos if c.titulo == titulo), titulo)
            raw = valores.get(llave, "")
            resultados.append(
                (titulo, str(raw) if not _valor_vacio(raw) else "(vacío)", mensaje)
            )

    if _es_importacion_cuenta_bancaria(campos):
        for titulo, mensaje in validar_campos_obligatorios_cuenta_bancaria(valores):
            llave = next((c.llave for c in campos if c.titulo == titulo), titulo)
            raw = valores.get(llave, "")
            resultados.append(
                (titulo, str(raw) if not _valor_vacio(raw) else "(vacío)", mensaje)
            )

    if _es_importacion_cartera(campos):
        nit_raw = valores.get("tercero_identificacion")
        if not _valor_vacio(nit_raw):
            nit = normalizar_identificacion_excel(nit_raw) or ""
            err_tercero = _validar_tercero_cartera(nit)
            if err_tercero:
                display = str(nit_raw) if not _valor_vacio(nit_raw) else "(vacío)"
                resultados.append(("Tercero", display, err_tercero))

    for campo in campos:
        raw = valores.get(campo.llave)
        parsed = valores.get(campo.llave)
        err = validar_valor_campo_importacion(
            campo, parsed, con_impuesto_licor=con_impuesto_licor
        )
        if err:
            display = str(raw) if not _valor_vacio(raw) else "(vacío)"
            resultados.append((campo.titulo, display, err))

    return resultados


def asegurar_mensaje_error_usuario(
    mensaje: str,
    exc: Optional[BaseException] = None,
) -> str:
    """Garantiza que el texto mostrado al usuario final no sea técnico.

    Si el mensaje parece técnico o hay una excepción conocida, normaliza con
    mensaje_excepcion_importacion.
    """
    if exc is not None and isinstance(exc, ValueError):
        msg_exc = str(exc)
        msg_l = msg_exc.lower()
        if "day is out of range" in msg_l or "out of range for month" in msg_l:
            return mensaje_error_fecha_importacion(mensaje, exc)
        if es_mensaje_tecnico_para_usuario(msg_exc):
            return mensaje_excepcion_importacion(exc)
        return msg_exc
    if exc is not None and isinstance(exc, DatabaseError):
        return mensaje_excepcion_importacion(exc)
    msg_l = (mensaje or "").lower()
    if "day is out of range" in msg_l or "out of range for month" in msg_l:
        return mensaje_error_fecha_importacion(mensaje, exc)
    if mensaje and not es_mensaje_tecnico_para_usuario(mensaje):
        return mensaje
    if exc is not None:
        return mensaje_excepcion_importacion(exc)
    return mensaje_excepcion_importacion(Exception(mensaje or "error"))


def _es_error_sql_postgres(mensaje: str) -> bool:
    texto = (mensaje or "").lower()
    return any(
        ind in texto
        for ind in (
            "null value in column",
            "violates not-null",
            "violates foreign key",
            "violates unique constraint",
            "failing row contains",
            "psycopg",
            "current transaction is aborted",
        )
    )


def es_mensaje_tecnico_para_usuario(mensaje: str) -> bool:
    texto = mensaje or ""
    if _es_error_sql_postgres(texto):
        return True
    indicadores = (
        "ErrorDetail",
        "expected a number but got",
        "Cannot resolve keyword",
        "FieldError",
        "ProgrammingError",
        "IntegrityError",
        "Traceback",
        "object has no attribute",
        "matching query does not exist",
        "DoesNotExist",
        "ConversionSyntax",
        "unexpected keyword argument",
        "invalid literal",
        "openpyxl",
        "BadZipFile",
        "DETAIL:",
        "django.db",
        'relation "',
    )
    texto_l = texto.lower()
    return any(ind in texto for ind in indicadores) or any(
        ind.lower() in texto_l for ind in indicadores
    )


def validar_resolucion_catalogos_instancia(import_instance) -> Optional[str]:
    """Simula la resolución de FK (obtener_campos_con_valor) antes de guardar.

    Evita que errores técnicos lleguen al usuario en add_or_create.
    """
    from ewoa.importer.models.contabilidad import ImportarContabilidadPlanDeCuentas

    # Plan de cuentas: el padre puede estar en otra fila del mismo Excel aún no guardada.
    if isinstance(import_instance, ImportarContabilidadPlanDeCuentas):
        return None

    try:
        import_instance.obtener_campos_con_valor()
        return None
    except Exception as exc:
        detalle = extraer_error_importacion(exc)
        if detalle.get("message"):
            return detalle["message"]
        return mensaje_excepcion_importacion(exc)
