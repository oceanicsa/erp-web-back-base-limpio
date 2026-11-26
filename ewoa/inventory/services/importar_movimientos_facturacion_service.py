"""
Importación masiva de movimientos (cabecera + ítems) desde Excel.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from dataclasses import field as dc_field
from datetime import date
from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import Any, Dict, List, Optional, Tuple

from dateutil.relativedelta import relativedelta
from django.contrib.auth.models import AbstractUser
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.exceptions import APIException

from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.common.models.tercero import Tercero, TerceroDireccionDespacho
from ewoa.common.models.vendedor import Vendedores
from ewoa.common.services.periodo_services import PeriodoService
from ewoa.core.models.mixins import CampoDescripcionTipoImportar
from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.core.utils.exporter_excel_pdf import convertir_mes_a_nombre
from ewoa.importer.validacion_importacion import (
    normalizar_identificacion_excel,
    parse_fecha_importacion_excel,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import Documento, OrigenChoices
from ewoa.inventory.models.forma_pago import FormaDePago
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.models.tasa_impuestos import DianTarifaIva
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    CabReqTipoDocumentoChoices,
    TipoDocumento,
)
from ewoa.inventory.serializers.documentos import (
    DocumentoItemSerializer,
    DocumentoSerializer,
)
from ewoa.inventory.services.documento_item_services import DocumentoItemService
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.services.importar_movimientos_facturacion_campos import (
    ALIAS_ENCABEZADO_A_LLAVE,
    CLASES_IMPORTACION_V1,
    LLAVE_CANTIDAD,
    LLAVE_CONTRATO,
    LLAVE_DESCUENTO_PORCENTAJE,
    LLAVE_DIRECCION_DESPACHO,
    LLAVE_DOCUMENTO_EXTERNO,
    LLAVE_FECHA,
    LLAVE_FORMA_PAGO_DESCRIPCION,
    LLAVE_NUMERO,
    LLAVE_OBSERVACION_ITEM,
    LLAVE_OBSERVACIONES,
    LLAVE_ORDEN_COMPRA,
    LLAVE_PRECIO_COSTO,
    LLAVE_PREFIJO,
    LLAVE_PRODUCTO,
    LLAVE_TARIFA_IVA,
    LLAVE_TERCERO_IDENTIFICACION,
    LLAVE_VENDEDOR_NOMBRE,
    llaves_item_para_tipo,
    obtener_campos_plantilla_movimientos,
)
from ewoa.users.services.usuario_tipo_documento_service import (
    aplicar_filtro_tipos_documento_usuario,
    validar_tipo_documento_permitido_para_usuario,
)

LOGGER = logging.getLogger(__name__)


class ImportarMovimientosFacturacionError(Exception):
    def __init__(
        self,
        *,
        message: str,
        solution: str = "",
        error_field: str = "archivo",
        status_code: int = 400,
    ):
        self.detail = {
            "message": message,
            "errors": [
                {
                    "message": message,
                    "solution": solution,
                    "field": error_field,
                }
            ],
        }
        self.status_code = status_code
        super().__init__(message)


@dataclass
class FilaExcelMovimiento:
    fila_excel: int
    valores: Dict[str, Any]


@dataclass
class GrupoDocumentoImportacion:
    grupo: str
    filas: List[int] = dc_field(default_factory=list)
    cabecera: Dict[str, Any] = dc_field(default_factory=dict)
    items: List[Dict[str, Any]] = dc_field(default_factory=list)
    errores_previos: List[Dict[str, Any]] = dc_field(default_factory=list)


def listar_tipos_documento_importables(user: AbstractUser) -> List[Dict[str, Any]]:
    qs = (
        TipoDocumento.objects.filter(
            activo=True,
            clase_documento__in=CLASES_IMPORTACION_V1,
        )
        .exclude(naturaleza=TipoDocumentoConstants.NATURALEZA_TRASLADO)
        .order_by("codigo")
    )
    qs = aplicar_filtro_tipos_documento_usuario(qs, user)
    return [
        {
            "id": td.id,
            "codigo": td.codigo,
            "descripcion": td.descripcion,
            "clase_documento": td.clase_documento,
            "naturaleza": td.naturaleza,
        }
        for td in qs
    ]


def _normalizar_titulo_columna(valor: Any) -> str:
    texto = str(valor or "").strip()
    if texto.endswith("*"):
        texto = texto[:-1].strip()
    return texto.upper()


def _mapear_columnas_excel(
    headers: List[Any], campos: List[CampoDescripcionTipoImportar]
) -> Dict[str, int]:
    titulo_a_llave = {_normalizar_titulo_columna(c.titulo): c.llave for c in campos}
    titulo_con_obligatorio = {
        _normalizar_titulo_columna(c.titulo_con_obligatorio()): c.llave for c in campos
    }
    mapa: Dict[str, int] = {}
    for idx, header in enumerate(headers):
        clave_norm = _normalizar_titulo_columna(header)
        llave = titulo_con_obligatorio.get(clave_norm) or titulo_a_llave.get(clave_norm)
        if not llave:
            llave = ALIAS_ENCABEZADO_A_LLAVE.get(clave_norm)
        if llave:
            mapa[llave] = idx
    return mapa


def _parse_numero_grupo(valor: Any) -> Optional[int]:
    if valor is None:
        return None
    texto = str(valor).strip()
    if not texto or texto.startswith("-"):
        return None
    try:
        numerico = float(texto)
        if numerico != int(numerico):
            return None
        return int(numerico)
    except (ValueError, TypeError):
        return None


def _clave_grupo_documento(prefijo: Any, numero: Any) -> str:
    p = str(prefijo or "").strip().upper()
    return f"{p}|{numero}"


def _clave_anio_mes(anio: int, mes: int) -> int:
    return anio * 12 + mes


def _fecha_fin_mes_rango_importacion() -> date:
    """
    Tope del rango: mes actual si existe período; si no, el último existente.
    """
    hoy = timezone.localdate()
    fin_cal = date(hoy.year, hoy.month, 1)
    ultimo = (
        Periodo.objects.order_by("-anio", "-mes").values_list("anio", "mes").first()
    )
    if not ultimo:
        return fin_cal
    fin_ultimo = date(ultimo[0], ultimo[1], 1)
    if Periodo.objects.filter(anio=hoy.year, mes=hoy.month).exists():
        return fin_cal
    return fin_ultimo if fin_ultimo < fin_cal else fin_cal


def _meses_rango_importacion(fecha_doc: date) -> List[Tuple[int, int]]:
    """
    Meses calendario desde la fecha del documento hasta el tope de importación.
    """
    cursor = date(fecha_doc.year, fecha_doc.month, 1)
    fin = _fecha_fin_mes_rango_importacion()
    if cursor > fin:
        return [(fecha_doc.year, fecha_doc.month)]
    meses: List[Tuple[int, int]] = []
    while cursor <= fin:
        meses.append((cursor.year, cursor.month))
        cursor = cursor + relativedelta(months=1)
    return meses


def _mensaje_periodos_cerrados_importacion(
    cerrados: List[Tuple[int, int]],
) -> str:
    etiquetas = [
        f"{convertir_mes_a_nombre(mes) or mes} {anio}" for anio, mes in cerrados
    ]
    lista = ", ".join(etiquetas)
    if len(cerrados) == 1:
        return (
            f"El período {lista} está cerrado. "
            "Por favor abra este período para hacer la importación de movimientos."
        )
    return (
        f"Los períodos {lista} están cerrados. "
        "Por favor ábralos para hacer la importación de movimientos."
    )


def _validar_periodos_cerrados_en_rango(fecha_doc: date) -> Optional[str]:
    """
    Error si en el rango existe algún período cerrado (no se reapertura).
    """
    meses = _meses_rango_importacion(fecha_doc)
    if not meses:
        return None
    ym_min = _clave_anio_mes(meses[0][0], meses[0][1])
    ym_max = _clave_anio_mes(meses[-1][0], meses[-1][1])
    cerrados = list(
        Periodo.objects.filter(estado=EstadoPeriodoChoices.CERRADO)
        .annotate(ym=F("anio") * 12 + F("mes"))
        .filter(ym__gte=ym_min, ym__lte=ym_max)
        .order_by("anio", "mes")
        .values_list("anio", "mes")
    )
    if not cerrados:
        return None
    return _mensaje_periodos_cerrados_importacion(cerrados)


def _crear_periodos_faltantes_en_rango(fecha_doc: date) -> None:
    """
    Crea períodos abiertos que falten en el rango; no toca los cerrados.
    """
    for anio, mes in _meses_rango_importacion(fecha_doc):
        PeriodoService.crear_periodo_abierto_si_no_existe(anio, mes)


def _documento_importacion_duplicado(
    tipo_documento_id: int, prefijo: str, numero_grupo: int
) -> bool:
    return Documento.objects.filter(
        tipo_de_documento_id=tipo_documento_id,
        prefijo=prefijo,
        numero_grupo_importacion=numero_grupo,
        origen=OrigenChoices.IMPORTADO,
        anulado=False,
    ).exists()


def _celda_vacia(valor: Any) -> bool:
    if valor is None:
        return True
    if isinstance(valor, str) and not valor.strip():
        return True
    return False


def _tarifa_iva_celda_presente(valor: Any) -> bool:
    return not _celda_vacia(valor)


def _obligatorio_en_cada_fila_excel(llave: str, llaves_item: set[str]) -> bool:
    if llave in llaves_item:
        return True
    return llave in (LLAVE_PREFIJO, LLAVE_NUMERO)


def _debe_pagar_documento_importado(tipo_documento: TipoDocumento) -> bool:
    return tipo_documento.cab_req_forma_pago in (
        CabReqFormaPagoChoices.SI_UNICO,
        CabReqFormaPagoChoices.SI_MULTIPLE,
    )


def _valor_celda(row: tuple, col_map: Dict[str, int], llave: str) -> Any:
    idx = col_map.get(llave)
    if idx is None:
        return None
    if idx >= len(row):
        return None
    return row[idx]


def _fila_excel_sin_contenido(row: tuple) -> bool:
    return not row or all(v is None or str(v).strip() == "" for v in row)


def _bloquear_grupo_si_clave_valida(
    grupos_bloqueados: set[str], clave_grupo: Optional[str]
) -> None:
    if clave_grupo and clave_grupo != "|":
        grupos_bloqueados.add(clave_grupo)


def _errores_numero_fila_excel(
    row_idx: int,
    raw_numero: Any,
    clave_grupo: Optional[str],
    grupos_bloqueados: set[str],
    errores: List[Dict[str, Any]],
) -> bool:
    """
    True si la fila debe omitirse (número inválido).
    """
    if not _celda_vacia(raw_numero):
        errores.append(
            _error_fila(
                row_idx,
                "NUMERO",
                "El NUMERO debe ser un entero positivo.",
            )
        )
        _bloquear_grupo_si_clave_valida(grupos_bloqueados, clave_grupo)
        return True
    return False


def _valores_campos_fila_excel(
    row: tuple,
    row_idx: int,
    col_map: Dict[str, int],
    campos: List[CampoDescripcionTipoImportar],
    llaves_item: set[str],
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    fila_errores: List[Dict[str, Any]] = []
    valores: Dict[str, Any] = {}
    for campo in campos:
        if campo.llave == LLAVE_NUMERO:
            continue
        raw = _valor_celda(row, col_map, campo.llave)
        if _celda_vacia(raw):
            if campo.obligatorio and _obligatorio_en_cada_fila_excel(
                campo.llave, llaves_item
            ):
                fila_errores.append(
                    _error_fila(
                        row_idx,
                        campo.titulo,
                        f"El campo «{campo.titulo}» es obligatorio.",
                    )
                )
            continue
        valores[campo.llave] = raw
    return valores, fila_errores


def _leer_filas_excel(
    archivo: Any,
    campos: List[CampoDescripcionTipoImportar],
    llaves_item: set[str],
) -> Tuple[List[FilaExcelMovimiento], List[Dict[str, Any]], set[str]]:
    errores: List[Dict[str, Any]] = []
    filas: List[FilaExcelMovimiento] = []
    grupos_bloqueados: set[str] = set()
    wb = load_workbook(BytesIO(archivo.read()), data_only=True)
    sheet = wb.active
    rows = list(sheet.iter_rows(values_only=True))
    if not rows:
        raise ImportarMovimientosFacturacionError(
            message="El archivo Excel está vacío.",
            solution="Use la plantilla descargada desde el sistema.",
        )
    col_map = _mapear_columnas_excel(list(rows[0]), campos)
    if LLAVE_NUMERO not in col_map or LLAVE_PREFIJO not in col_map:
        raise ImportarMovimientosFacturacionError(
            message="Faltan columnas PREFIJO o NUMERO.",
            solution="Descargue la plantilla oficial para el tipo seleccionado.",
        )
    for row_idx, row in enumerate(rows[1:], start=2):
        fila_mov = _leer_fila_excel_movimiento_importacion(
            row,
            row_idx,
            col_map,
            campos,
            llaves_item,
            grupos_bloqueados,
            errores,
        )
        if fila_mov is not None:
            filas.append(fila_mov)
    return filas, errores, grupos_bloqueados


def _leer_fila_excel_movimiento_importacion(
    row,
    row_idx: int,
    col_map: Dict[str, int],
    campos: List[CampoDescripcionTipoImportar],
    llaves_item: set[str],
    grupos_bloqueados: set[str],
    errores: List[Dict[str, Any]],
) -> Optional[FilaExcelMovimiento]:
    if _fila_excel_sin_contenido(row):
        return None
    raw_numero = _valor_celda(row, col_map, LLAVE_NUMERO)
    numero = _parse_numero_grupo(raw_numero)
    prefijo_raw = _valor_celda(row, col_map, LLAVE_PREFIJO)
    clave_grupo = (
        _clave_grupo_documento(prefijo_raw, numero) if numero is not None else None
    )
    if numero is None:
        _errores_numero_fila_excel(
            row_idx, raw_numero, clave_grupo, grupos_bloqueados, errores
        )
        return None
    valores, fila_errores = _valores_campos_fila_excel(
        row, row_idx, col_map, campos, llaves_item
    )
    valores[LLAVE_NUMERO] = numero
    if fila_errores:
        errores.extend(fila_errores)
        _bloquear_grupo_si_clave_valida(grupos_bloqueados, clave_grupo)
        return None
    return FilaExcelMovimiento(fila_excel=row_idx, valores=valores)


def _error_fila(fila: int, columna: str, error: str) -> Dict[str, Any]:
    return {
        "fila": fila,
        "columna": columna,
        "campo": columna,
        "error": error,
        "tipo_error": "Validación",
    }


def _fusionar_cabecera_grupo_importacion_excel(
    grupo: GrupoDocumentoImportacion,
    cabecera_fila: Dict[str, Any],
    fila_excel: int,
    errores: List[Dict[str, Any]],
) -> None:
    if not grupo.cabecera:
        grupo.cabecera = cabecera_fila
        return
    for llave, valor in cabecera_fila.items():
        if _celda_vacia(valor):
            continue
        previo = grupo.cabecera.get(llave)
        if _celda_vacia(previo):
            grupo.cabecera[llave] = valor
            continue
        if str(previo).strip() != str(valor).strip():
            err = _error_fila(
                fila_excel,
                llave,
                (
                    "La cabecera no coincide con la primera línea "
                    "del mismo PREFIJO y NUMERO."
                ),
            )
            errores.append(err)
            grupo.errores_previos.append(err)


def _anexar_item_fila_a_grupo_importacion_excel(
    grupo: GrupoDocumentoImportacion,
    fila: FilaExcelMovimiento,
    llaves_item: set[str],
) -> None:
    item_row: Dict[str, Any] = {"fila_excel": fila.fila_excel}
    for llave in llaves_item:
        if llave in fila.valores:
            item_row[llave] = fila.valores.get(llave)
    grupo.items.append(item_row)


def _agrupar_filas(
    filas: List[FilaExcelMovimiento], tipo_documento: TipoDocumento
) -> Tuple[List[GrupoDocumentoImportacion], List[Dict[str, Any]]]:
    llaves_item = llaves_item_para_tipo(tipo_documento)
    por_grupo: Dict[str, GrupoDocumentoImportacion] = {}
    errores: List[Dict[str, Any]] = []
    for fila in filas:
        grupo = _clave_grupo_documento(
            fila.valores.get(LLAVE_PREFIJO), fila.valores.get(LLAVE_NUMERO)
        )
        if grupo == "|":
            continue
        if grupo not in por_grupo:
            por_grupo[grupo] = GrupoDocumentoImportacion(grupo=grupo)
        g = por_grupo[grupo]
        g.filas.append(fila.fila_excel)
        cabecera_fila = {k: v for k, v in fila.valores.items() if k not in llaves_item}
        _fusionar_cabecera_grupo_importacion_excel(
            g, cabecera_fila, fila.fila_excel, errores
        )
        _anexar_item_fila_a_grupo_importacion_excel(g, fila, llaves_item)
    return list(por_grupo.values()), errores


def _validar_consistencia_cabecera_grupo(
    grupo: GrupoDocumentoImportacion,
) -> List[Dict[str, Any]]:
    errores: List[Dict[str, Any]] = []
    if not grupo.items:
        errores.append(
            _error_fila(
                grupo.filas[0] if grupo.filas else 0,
                "NUMERO",
                "El documento debe tener al menos una línea de producto.",
            )
        )
    return errores


def _resolver_tercero_id(identificacion: Any) -> Optional[int]:
    if not identificacion:
        return None
    ident = normalizar_identificacion_excel(str(identificacion))
    tercero = Tercero.objects.filter(identificacion=ident, activo=True).first()
    return tercero.id if tercero else None


def _resolver_vendedor_id(nombre: Any) -> Optional[int]:
    if not nombre:
        return None
    texto = str(nombre).strip()
    return (
        Vendedores.objects.filter(nombre__iexact=texto, activo=True)
        .values_list("id", flat=True)
        .first()
    )


def _resolver_direccion_despacho_id(
    tercero_id: Optional[int], direccion: Any
) -> Optional[int]:
    if not tercero_id or not direccion:
        return None
    texto = str(direccion).strip()
    dd = TerceroDireccionDespacho.objects.filter(
        tercero_id=tercero_id, direccion__iexact=texto
    ).first()
    return dd.id if dd else None


def _resolver_tarifa_iva_id(valor: Any) -> Optional[int]:
    if valor is None or valor == "":
        return None
    porcentaje = _decimal_desde_excel(valor)
    if porcentaje is not None:
        tarifa = DianTarifaIva.objects.filter(
            porcentaje=porcentaje, activo=True
        ).first()
        if tarifa:
            return tarifa.id
    texto = str(valor).strip()
    tarifa = DianTarifaIva.objects.filter(
        descripcion__iexact=texto, activo=True
    ).first()
    return tarifa.id if tarifa else None


def _resolver_forma_pago_por_descripcion(descripcion: Any) -> Optional[int]:
    if not descripcion:
        return None
    texto = str(descripcion).strip()
    fp = FormaDePago.objects.filter(descripcion__iexact=texto, activo=True).first()
    return fp.id if fp else None


def _resolver_bodega_id(prefijo_bodega: Any) -> Optional[int]:
    if not prefijo_bodega:
        return None
    texto = str(prefijo_bodega).strip()
    if not texto:
        return None
    bodega = Bodega.objects.filter(prefijo__iexact=texto, activo=True).first()
    if bodega:
        return bodega.id
    return (
        Bodega.objects.filter(descripcion__iexact=texto, activo=True)
        .values_list("id", flat=True)
        .first()
    )


def _resolver_producto_id(codigo: Any) -> Optional[int]:
    if not codigo:
        return None
    texto = str(codigo).strip()
    prod = Producto.objects.filter(codigo=texto, activo=True).first()
    if prod:
        return prod.id
    return (
        Producto.objects.filter(descripcion=texto, activo=True)
        .values_list("id", flat=True)
        .first()
    )


def _decimal_desde_excel(valor: Any) -> Optional[Decimal]:
    if valor is None or valor == "":
        return None
    try:
        return Decimal(str(valor))
    except (InvalidOperation, ValueError):
        return None


def _texto_mensaje_error(valor: Any) -> str:
    if valor is None:
        return ""
    if isinstance(valor, str):
        return valor
    return str(getattr(valor, "string", valor))


def _errores_desde_excepcion(
    exc: BaseException, fila: int, campo: str = "documento"
) -> List[Dict[str, Any]]:
    if isinstance(exc, APIException):
        detail = exc.detail
        if isinstance(detail, dict) and "errors" in detail:
            out: List[Dict[str, Any]] = []
            for err in detail.get("errors") or []:
                if not isinstance(err, dict):
                    continue
                col = _texto_mensaje_error(err.get("field")) or campo
                msg = _texto_mensaje_error(err.get("message")) or str(exc)
                out.append(
                    {
                        "fila": fila,
                        "columna": col,
                        "campo": col,
                        "error": msg,
                        "tipo_error": "Validación",
                    }
                )
            if out:
                return out
        if isinstance(detail, dict) and detail.get("message"):
            return [
                _error_fila(
                    fila,
                    campo,
                    _texto_mensaje_error(detail.get("message")),
                )
            ]
        msg = detail if isinstance(detail, str) else str(detail)
        return [_error_fila(fila, campo, msg)]
    return [_error_fila(fila, campo, str(exc))]


def _resolver_prefijo_cabecera_movimiento_excel(
    user: AbstractUser,
    raw_prefijo: str,
    fila_ref: int,
    errores: List[Dict[str, Any]],
) -> str:
    bodega_id_cab = _resolver_bodega_id(raw_prefijo)
    if not raw_prefijo:
        errores.append(_error_fila(fila_ref, "PREFIJO", "El prefijo es obligatorio."))
        return ""
    if bodega_id_cab is None:
        errores.append(
            _error_fila(
                fila_ref,
                "PREFIJO",
                "No se encontró bodega activa con ese prefijo.",
            )
        )
        prefijo = raw_prefijo.upper()
    else:
        canon = (
            Bodega.objects.filter(pk=bodega_id_cab)
            .values_list("prefijo", flat=True)
            .first()
        )
        prefijo = str(canon or raw_prefijo).strip()
    if prefijo and not errores:
        try:
            DocumentoService.validate_prefijo_bodega_usuario(
                user, prefijo, action="create"
            )
        except APIException as exc:
            for err in _errores_desde_excepcion(exc, fila_ref, "PREFIJO"):
                errores.append(err)
    return prefijo


def _validar_tercero_cabecera_movimiento_excel(
    cab: Dict[str, Any],
    tipo_documento: TipoDocumento,
    fila_ref: int,
    errores: List[Dict[str, Any]],
) -> Optional[int]:
    req_tercero = tipo_documento.cab_req_tercero
    raw_tercero = cab.get(LLAVE_TERCERO_IDENTIFICACION)
    tercero_id = _resolver_tercero_id(raw_tercero)
    if req_tercero == CabReqTipoDocumentoChoices.SI_REQUERIDO and not tercero_id:
        errores.append(
            _error_fila(
                fila_ref,
                "NIT/TERCERO",
                "El tercero es obligatorio y no se encontró con esa identificación.",
            )
        )
    elif raw_tercero and tercero_id is None:
        errores.append(
            _error_fila(
                fila_ref,
                "NIT/TERCERO",
                "No se encontró un tercero activo con esa identificación.",
            )
        )
    return tercero_id


def _validar_forma_pago_cabecera_movimiento_excel(
    cab: Dict[str, Any],
    tipo_documento: TipoDocumento,
    fila_ref: int,
    errores: List[Dict[str, Any]],
) -> Optional[int]:
    requiere_forma_pago = tipo_documento.cab_req_forma_pago != CabReqFormaPagoChoices.NO
    raw_forma_pago = cab.get(LLAVE_FORMA_PAGO_DESCRIPCION)
    forma_pago_id = _resolver_forma_pago_por_descripcion(raw_forma_pago)
    if requiere_forma_pago and not forma_pago_id:
        errores.append(
            _error_fila(
                fila_ref,
                "FORMA_PAGO",
                "No se encontró forma de pago activa con esa descripción.",
            )
        )
    elif not _celda_vacia(raw_forma_pago) and not forma_pago_id:
        errores.append(
            _error_fila(
                fila_ref,
                "FORMA_PAGO",
                "No se encontró forma de pago activa con esa descripción.",
            )
        )
    return forma_pago_id


def _validar_campos_texto_requeridos_cabecera_movimiento_excel(
    cab: Dict[str, Any],
    tipo_documento: TipoDocumento,
    fila_ref: int,
    errores: List[Dict[str, Any]],
) -> None:
    doc_ext = cab.get(LLAVE_DOCUMENTO_EXTERNO)
    if (
        tipo_documento.cab_req_documento_externo
        == CabReqTipoDocumentoChoices.SI_REQUERIDO
        and not doc_ext
    ):
        errores.append(
            _error_fila(
                fila_ref,
                "DOCUMENTO EXTERNO",
                "El documento externo es obligatorio para este tipo.",
            )
        )
    if (
        tipo_documento.cab_req_observacion == CabReqTipoDocumentoChoices.SI_REQUERIDO
        and _celda_vacia(cab.get(LLAVE_OBSERVACIONES))
    ):
        errores.append(
            _error_fila(
                fila_ref,
                "OBSERVACIONES",
                "Las observaciones son obligatorias para este tipo.",
            )
        )
    if (
        tipo_documento.cab_req_orden_de_compra
        == CabReqTipoDocumentoChoices.SI_REQUERIDO
        and _celda_vacia(cab.get(LLAVE_ORDEN_COMPRA))
    ):
        errores.append(
            _error_fila(
                fila_ref,
                "ORDEN DE COMPRA",
                "La orden de compra es obligatoria para este tipo.",
            )
        )
    contrato_raw = cab.get(LLAVE_CONTRATO)
    if (
        tipo_documento.cab_req_contrato == CabReqTipoDocumentoChoices.SI_REQUERIDO
        and _celda_vacia(contrato_raw)
    ):
        errores.append(
            _error_fila(
                fila_ref,
                "CONTRATO",
                "El contrato es obligatorio para este tipo.",
            )
        )


def _validar_y_resolver_vendedor_cabecera_movimiento_excel(
    cab: Dict[str, Any],
    tipo_documento: TipoDocumento,
    fila_ref: int,
    errores: List[Dict[str, Any]],
) -> Optional[int]:
    vendedor_id = _resolver_vendedor_id(cab.get(LLAVE_VENDEDOR_NOMBRE))
    if (
        tipo_documento.cab_req_vendedor == CabReqTipoDocumentoChoices.SI_REQUERIDO
        and not vendedor_id
    ):
        errores.append(
            _error_fila(
                fila_ref,
                "NOMBRE VENDEDOR",
                "El vendedor es obligatorio y no se encontró con ese nombre.",
            )
        )
    elif cab.get(LLAVE_VENDEDOR_NOMBRE) and not vendedor_id:
        errores.append(
            _error_fila(
                fila_ref,
                "NOMBRE VENDEDOR",
                "No se encontró un vendedor activo con ese nombre.",
            )
        )
    return vendedor_id


def _validar_y_resolver_direccion_despacho_cabecera_movimiento_excel(
    cab: Dict[str, Any],
    tipo_documento: TipoDocumento,
    tercero_id: Optional[int],
    fila_ref: int,
    errores: List[Dict[str, Any]],
) -> Optional[int]:
    direccion_id = _resolver_direccion_despacho_id(
        tercero_id, cab.get(LLAVE_DIRECCION_DESPACHO)
    )
    if (
        tipo_documento.cab_req_dir_despacho == CabReqTipoDocumentoChoices.SI_REQUERIDO
        and not direccion_id
    ):
        errores.append(
            _error_fila(
                fila_ref,
                "DIRECCIÓN DESPACHO",
                "La dirección de despacho es obligatoria para el tercero.",
            )
        )
    elif cab.get(LLAVE_DIRECCION_DESPACHO) and not direccion_id:
        errores.append(
            _error_fila(
                fila_ref,
                "DIRECCIÓN DESPACHO",
                "No se encontró la dirección de despacho para el tercero.",
            )
        )
    return direccion_id


def _fila_base_item_importacion_movimiento_excel(
    bodega_id: int,
    producto_id: int,
    cantidad: Decimal,
) -> Dict[str, Any]:
    return {
        "bodega": bodega_id,
        "producto": producto_id,
        "cantidad": str(cantidad),
    }


def _aplicar_precio_costo_item_importacion_movimiento_excel(
    row: Dict[str, Any],
    item: Dict[str, Any],
    es_compra: bool,
) -> None:
    precio_costo = _decimal_desde_excel(item.get(LLAVE_PRECIO_COSTO))
    if precio_costo is None:
        return
    if es_compra:
        row["costo_unitario"] = str(precio_costo)
    else:
        row["precio_unitario"] = str(precio_costo)


def _resolver_tarifa_iva_fila_item_importacion_movimiento_excel(
    item: Dict[str, Any],
    tipo_documento: TipoDocumento,
    fila: int,
    errores: List[Dict[str, Any]],
) -> Tuple[Optional[int], bool]:
    """Devuelve (impuesto_iva_id, omitir_fila).

    omitir_fila=True si hay error.
    """
    tarifa_raw = item.get(LLAVE_TARIFA_IVA)
    if _tarifa_iva_celda_presente(tarifa_raw):
        tarifa_id = _resolver_tarifa_iva_id(tarifa_raw)
        if tarifa_id:
            return tarifa_id, False
        errores.append(
            _error_fila(
                fila,
                "TARIFA_IVA",
                "No se encontró tarifa de IVA activa con ese valor.",
            )
        )
        return None, True
    if tipo_documento.det_req_tarifa_iva == CabReqTipoDocumentoChoices.SI_REQUERIDO:
        errores.append(
            _error_fila(fila, "TARIFA_IVA", "La tarifa de IVA es obligatoria.")
        )
        return None, True
    return None, False


def _construir_payload_documento(
    user: AbstractUser,
    grupo: GrupoDocumentoImportacion,
    tipo_documento: TipoDocumento,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], Optional[int]]:
    errores: List[Dict[str, Any]] = []
    cab = grupo.cabecera
    fila_ref = grupo.filas[0] if grupo.filas else 0

    try:
        fecha = parse_fecha_importacion_excel(cab.get(LLAVE_FECHA))
    except ValueError as exc:
        errores.append(_error_fila(fila_ref, "FECHA", str(exc)))
        fecha = None

    raw_prefijo = str(cab.get(LLAVE_PREFIJO) or "").strip()
    prefijo = _resolver_prefijo_cabecera_movimiento_excel(
        user, raw_prefijo, fila_ref, errores
    )
    tercero_id = _validar_tercero_cabecera_movimiento_excel(
        cab, tipo_documento, fila_ref, errores
    )
    forma_pago_id = _validar_forma_pago_cabecera_movimiento_excel(
        cab, tipo_documento, fila_ref, errores
    )
    doc_ext = cab.get(LLAVE_DOCUMENTO_EXTERNO)
    _validar_campos_texto_requeridos_cabecera_movimiento_excel(
        cab, tipo_documento, fila_ref, errores
    )

    vendedor_id = _validar_y_resolver_vendedor_cabecera_movimiento_excel(
        cab, tipo_documento, fila_ref, errores
    )
    direccion_id = _validar_y_resolver_direccion_despacho_cabecera_movimiento_excel(
        cab, tipo_documento, tercero_id, fila_ref, errores
    )

    contrato_raw = cab.get(LLAVE_CONTRATO)

    if errores:
        return {}, errores, None

    payload: Dict[str, Any] = {
        "tipo_de_documento": tipo_documento.id,
        "prefijo": prefijo,
        "fecha": fecha.isoformat() if fecha else None,
    }
    if tercero_id:
        payload["tercero"] = tercero_id
    if doc_ext:
        payload["documento_externo"] = str(doc_ext).strip()
    if forma_pago_id:
        payload["forma_de_pago"] = forma_pago_id
    if vendedor_id:
        payload["vendedor"] = vendedor_id
    if direccion_id:
        payload["direccion_despacho"] = direccion_id
    obs = cab.get(LLAVE_OBSERVACIONES)
    if obs:
        payload["observaciones"] = str(obs).strip()
    orden = cab.get(LLAVE_ORDEN_COMPRA)
    if orden:
        payload["orden_de_compra"] = str(orden).strip()
    if contrato_raw:
        try:
            payload["contrato"] = int(str(contrato_raw).strip())
        except ValueError:
            errores.append(
                _error_fila(
                    fila_ref, "CONTRATO", "El contrato debe ser un ID numérico."
                )
            )
            return {}, errores, None
    return payload, errores, forma_pago_id


def _construir_payload_items(
    grupo: GrupoDocumentoImportacion,
    tipo_documento: TipoDocumento,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    payloads: List[Dict[str, Any]] = []
    errores: List[Dict[str, Any]] = []
    bodega_id = _resolver_bodega_id(grupo.cabecera.get(LLAVE_PREFIJO))
    es_compra = (
        tipo_documento.clase_documento in TipoDocumentoConstants.get_clases_compra()
    )
    for item in grupo.items:
        fila = int(item.get("fila_excel") or 0)
        if not bodega_id:
            continue
        producto_id = _resolver_producto_id(item.get(LLAVE_PRODUCTO))
        if not producto_id:
            errores.append(
                _error_fila(
                    fila,
                    "PRODUCTO",
                    "No se encontró producto activo con ese código o descripción.",
                )
            )
            continue
        cantidad = _decimal_desde_excel(item.get(LLAVE_CANTIDAD))
        if cantidad is None or cantidad <= 0:
            errores.append(
                _error_fila(fila, "CANTIDAD", "La cantidad debe ser mayor que cero.")
            )
            continue
        row = _fila_base_item_importacion_movimiento_excel(
            bodega_id, producto_id, cantidad
        )
        _aplicar_precio_costo_item_importacion_movimiento_excel(row, item, es_compra)

        tarifa_id, omitir_fila = (
            _resolver_tarifa_iva_fila_item_importacion_movimiento_excel(
                item, tipo_documento, fila, errores
            )
        )
        if omitir_fila:
            continue
        if tarifa_id:
            row["impuesto_iva"] = tarifa_id

        desc = _decimal_desde_excel(item.get(LLAVE_DESCUENTO_PORCENTAJE))
        if (
            tipo_documento.det_req_descuento_porcentaje
            == CabReqTipoDocumentoChoices.SI_REQUERIDO
            and desc is None
        ):
            errores.append(
                _error_fila(
                    fila,
                    "DESCUENTO %",
                    "El descuento porcentual es obligatorio para este tipo.",
                )
            )
            continue
        if desc is not None:
            row["descuento_porcentaje"] = str(desc)

        obs_item = item.get(LLAVE_OBSERVACION_ITEM)
        if obs_item:
            row["observaciones"] = str(obs_item).strip()

        payloads.append(row)
    return payloads, errores


def _grupo_importacion_sin_payloads_validos(
    errores: List[Dict[str, Any]],
    doc_payload: Dict[str, Any],
    items_payload: List[Dict[str, Any]],
    tipo_documento: TipoDocumento,
    forma_pago_id: Optional[int],
) -> bool:
    requiere_forma_pago = tipo_documento.cab_req_forma_pago != CabReqFormaPagoChoices.NO
    return bool(
        errores
        or not doc_payload
        or not items_payload
        or (requiere_forma_pago and not forma_pago_id)
    )


def _validar_fecha_periodo_y_numero_grupo_importacion(
    grupo: GrupoDocumentoImportacion,
    tipo_documento: TipoDocumento,
    doc_payload: Dict[str, Any],
    solo_validar: bool,
) -> Tuple[bool, List[Dict[str, Any]], Optional[int]]:
    errores: List[Dict[str, Any]] = []
    fila_ref = grupo.filas[0] if grupo.filas else 0
    try:
        fecha_doc = parse_fecha_importacion_excel(grupo.cabecera.get(LLAVE_FECHA))
    except ValueError as exc:
        errores.append(_error_fila(fila_ref, "FECHA", str(exc)))
        return False, errores, None

    msg_periodo = _validar_periodos_cerrados_en_rango(fecha_doc)
    if msg_periodo:
        errores.append(_error_fila(fila_ref, "FECHA", msg_periodo))
        return False, errores, None

    if not solo_validar:
        _crear_periodos_faltantes_en_rango(fecha_doc)

    raw_numero_grupo = grupo.cabecera.get(LLAVE_NUMERO)
    numero_grupo = _parse_numero_grupo(raw_numero_grupo)
    if numero_grupo is None:
        errores.append(
            _error_fila(
                fila_ref,
                "NUMERO",
                "El NUMERO del Excel es obligatorio para identificar el documento.",
            )
        )
        return False, errores, None

    prefijo_doc = str(doc_payload.get("prefijo") or "").strip()
    if _documento_importacion_duplicado(tipo_documento.id, prefijo_doc, numero_grupo):
        errores.append(
            _error_fila(
                fila_ref,
                "NUMERO",
                (
                    f"Ya existe un documento importado con prefijo "
                    f"{prefijo_doc} y NUMERO {numero_grupo} en el Excel."
                ),
            )
        )
        return False, errores, None

    return True, errores, numero_grupo


def _persistir_grupo_importacion_movimiento_excel(
    user: AbstractUser,
    grupo: GrupoDocumentoImportacion,
    tipo_documento: TipoDocumento,
    doc_payload: Dict[str, Any],
    items_payload: List[Dict[str, Any]],
    *,
    solo_validar: bool,
    forma_pago_id: Optional[int],
    numero_grupo: int,
) -> Tuple[bool, List[Dict[str, Any]], Optional[Dict[str, Any]]]:
    doc_payload["origen"] = OrigenChoices.IMPORTADO
    doc_payload["numero_grupo_importacion"] = numero_grupo

    db_alias = resolve_tenant_db_alias(user)
    try:
        with transaction.atomic(using=db_alias):
            doc_serializer = DocumentoSerializer(data=doc_payload)
            resultado_doc = DocumentoService.crear_documento(user, doc_serializer)
            doc_id = resultado_doc["data"]["id"]
            for item_data in items_payload:
                item_data["documento"] = doc_id
                item_serializer = DocumentoItemSerializer(data=item_data)
                DocumentoItemService.crear_item(user, item_serializer)
            if solo_validar:
                transaction.set_rollback(True)
                return True, [], None
            documento = Documento.objects.get(pk=doc_id)
            if _debe_pagar_documento_importado(tipo_documento) and forma_pago_id:
                DocumentoService.pagar_documento(
                    user,
                    doc_id,
                    {
                        "pagos": [
                            {
                                "forma_pago": forma_pago_id,
                                "valor_pago": str(documento.tot_gran_total),
                            }
                        ],
                        "imprimir": False,
                    },
                )
                documento.refresh_from_db()
            doc_creado = DocumentoSerializer(documento).data
            return True, [], doc_creado
    except Exception as exc:  # pylint: disable=broad-except
        fila = grupo.filas[0] if grupo.filas else 0
        LOGGER.debug("Error importando grupo %s: %s", grupo.grupo, exc, exc_info=True)
        return False, _errores_desde_excepcion(exc, fila), None


def _procesar_grupo(  # pylint: disable=too-many-locals
    user: AbstractUser,
    grupo: GrupoDocumentoImportacion,
    tipo_documento: TipoDocumento,
    *,
    solo_validar: bool,
) -> Tuple[bool, List[Dict[str, Any]], Optional[Dict[str, Any]]]:
    errores: List[Dict[str, Any]] = list(grupo.errores_previos)
    errores.extend(_validar_consistencia_cabecera_grupo(grupo))
    doc_payload, err_doc, forma_pago_id = _construir_payload_documento(
        user, grupo, tipo_documento
    )
    errores.extend(err_doc)
    items_payload, err_items = _construir_payload_items(grupo, tipo_documento)
    errores.extend(err_items)
    if _grupo_importacion_sin_payloads_validos(
        errores, doc_payload, items_payload, tipo_documento, forma_pago_id
    ):
        return False, errores, None

    ok_meta, err_meta, numero_grupo = _validar_fecha_periodo_y_numero_grupo_importacion(
        grupo, tipo_documento, doc_payload, solo_validar
    )
    if not ok_meta:
        errores.extend(err_meta)
        return False, errores, None

    return _persistir_grupo_importacion_movimiento_excel(
        user,
        grupo,
        tipo_documento,
        doc_payload,
        items_payload,
        solo_validar=solo_validar,
        forma_pago_id=forma_pago_id,
        numero_grupo=numero_grupo,
    )


def _preparar_grupos_desde_archivo(tipo: TipoDocumento, archivo: Any) -> Tuple[
    List[GrupoDocumentoImportacion],
    List[Dict[str, Any]],
    set[str],
]:
    campos = obtener_campos_plantilla_movimientos(tipo)
    llaves_item = llaves_item_para_tipo(tipo)
    filas, errores_parse, grupos_bloqueados = _leer_filas_excel(
        archivo, campos, llaves_item
    )
    grupos, errores_agrupar = _agrupar_filas(filas, tipo)
    errores = list(errores_parse) + errores_agrupar
    return grupos, errores, grupos_bloqueados


def _grupo_bloqueado(
    grupo: GrupoDocumentoImportacion, grupos_bloqueados: set[str]
) -> bool:
    return grupo.grupo in grupos_bloqueados or bool(grupo.errores_previos)


def _adjuntar_reporte_errores(contadores: Dict[str, Any]) -> None:
    errores = contadores.get("errores_detalle") or []
    if not errores:
        return
    try:
        from ewoa.importer.utils.s3_error_reports import generate_error_report_s3

        url = generate_error_report_s3(errores, "movimientos_facturacion")
        if url:
            contadores["archivo_errores"] = url
    except Exception as exc:  # pylint: disable=broad-except
        LOGGER.warning("No se generó reporte S3 de errores: %s", exc)


class ImportarMovimientosFacturacionService:
    @staticmethod
    def obtener_tipo_documento(
        user: AbstractUser, tipo_documento_id: int
    ) -> TipoDocumento:
        try:
            tipo = TipoDocumento.objects.get(pk=tipo_documento_id, activo=True)
        except TipoDocumento.DoesNotExist as exc:
            raise ImportarMovimientosFacturacionError(
                message="Tipo de documento no encontrado o inactivo.",
                solution="Seleccione un tipo de documento válido.",
                error_field="tipo_documento_id",
            ) from exc
        if tipo.clase_documento not in CLASES_IMPORTACION_V1:
            raise ImportarMovimientosFacturacionError(
                message="Este tipo de documento no está habilitado para importación.",
                solution=(
                    "Use un tipo del módulo de facturación habilitado "
                    "(no traslados ni saldos iniciales)."
                ),
                error_field="tipo_documento_id",
            )
        if tipo.naturaleza == TipoDocumentoConstants.NATURALEZA_TRASLADO:
            raise ImportarMovimientosFacturacionError(
                message="No se importan documentos de traslado.",
                error_field="tipo_documento_id",
            )
        validar_tipo_documento_permitido_para_usuario(user, tipo.id)
        return tipo

    @classmethod
    def validar_archivo(  # pylint: disable=too-many-locals
        cls,
        user: AbstractUser,
        tipo_documento_id: int,
        archivo: Any,
    ) -> Dict[str, Any]:
        DocumentoService.validate_permissions(user, "create")
        tipo = cls.obtener_tipo_documento(user, tipo_documento_id)
        grupos, errores_detalle, grupos_bloqueados = _preparar_grupos_desde_archivo(
            tipo, archivo
        )

        documentos: List[Dict[str, Any]] = []
        cant_validos = 0
        cant_con_error = 0

        for grupo in grupos:
            if _grupo_bloqueado(grupo, grupos_bloqueados):
                cant_con_error += 1
                documentos.append(
                    {
                        "grupo": grupo.grupo,
                        "filas": grupo.filas,
                        "importable": False,
                        "errores": [],
                        "errores_detalle": [],
                        "resumen": {
                            "prefijo": str(grupo.cabecera.get(LLAVE_PREFIJO) or ""),
                            "fecha": grupo.cabecera.get(LLAVE_FECHA),
                            "lineas": len(grupo.items),
                        },
                    }
                )
                continue
            ok, errores_grupo, _ = _procesar_grupo(user, grupo, tipo, solo_validar=True)
            importable = ok and not errores_grupo
            if importable:
                cant_validos += 1
            else:
                cant_con_error += 1
            errores_detalle.extend(errores_grupo)
            documentos.append(
                {
                    "grupo": grupo.grupo,
                    "filas": grupo.filas,
                    "importable": importable,
                    "errores": [
                        e.get("error") or e.get("mensaje") for e in errores_grupo
                    ],
                    "errores_detalle": errores_grupo,
                    "resumen": {
                        "prefijo": str(grupo.cabecera.get(LLAVE_PREFIJO) or ""),
                        "fecha": grupo.cabecera.get(LLAVE_FECHA),
                        "lineas": len(grupo.items),
                    },
                }
            )

        contadores = {
            "cant_documentos": len(grupos),
            "cant_validos": cant_validos,
            "cant_con_error": cant_con_error,
            "errores_detalle": errores_detalle,
            "documentos": documentos,
            "tipo_documento_id": tipo.id,
        }
        _adjuntar_reporte_errores(contadores)
        return contadores

    @classmethod
    def procesar_archivo(  # pylint: disable=too-many-locals
        cls,
        user: AbstractUser,
        tipo_documento_id: int,
        archivo: Any,
    ) -> Dict[str, Any]:
        """
        Valida e importa en un paso; filas/grupos con error no se persisten.
        """
        DocumentoService.validate_permissions(user, "create")
        tipo = cls.obtener_tipo_documento(user, tipo_documento_id)
        grupos, errores_detalle, grupos_bloqueados = _preparar_grupos_desde_archivo(
            tipo, archivo
        )

        creados: List[Dict[str, Any]] = []
        cant_creados = 0
        cant_con_error = 0

        for grupo in grupos:
            if _grupo_bloqueado(grupo, grupos_bloqueados):
                cant_con_error += 1
                continue
            ok, errores_grupo, doc_data = _procesar_grupo(
                user, grupo, tipo, solo_validar=False
            )
            if ok and doc_data:
                cant_creados += 1
                creados.append(
                    {
                        "grupo": grupo.grupo,
                        "documento_id": doc_data.get("id"),
                        "prefijo": doc_data.get("prefijo"),
                        "numero_documento": doc_data.get("numero_documento"),
                    }
                )
            else:
                cant_con_error += 1
                errores_detalle.extend(errores_grupo)

        contadores = {
            "cant_documentos": len(grupos),
            "cant_creados": cant_creados,
            "cant_con_error": cant_con_error,
            "documentos_creados": creados,
            "errores_detalle": errores_detalle,
            "tipo_documento_id": tipo.id,
        }
        _adjuntar_reporte_errores(contadores)
        return contadores

    @classmethod
    def importar_grupos(
        cls,
        user: AbstractUser,
        tipo_documento_id: int,
        archivo: Any,
        grupos_seleccionados: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Compatibilidad: sin selección procesa todo el archivo.
        """
        if grupos_seleccionados:
            return cls._importar_grupos_seleccionados(
                user, tipo_documento_id, archivo, grupos_seleccionados
            )
        return cls.procesar_archivo(user, tipo_documento_id, archivo)

    @classmethod
    def _importar_grupos_seleccionados(  # pylint: disable=too-many-locals
        cls,
        user: AbstractUser,
        tipo_documento_id: int,
        archivo: Any,
        grupos_seleccionados: List[str],
    ) -> Dict[str, Any]:
        DocumentoService.validate_permissions(user, "create")
        tipo = cls.obtener_tipo_documento(user, tipo_documento_id)
        grupos, errores_detalle, grupos_bloqueados = _preparar_grupos_desde_archivo(
            tipo, archivo
        )
        seleccion = {str(g).strip() for g in grupos_seleccionados}

        creados: List[Dict[str, Any]] = []
        cant_creados = 0
        cant_con_error = 0

        for grupo in grupos:
            if grupo.grupo not in seleccion:
                continue
            if _grupo_bloqueado(grupo, grupos_bloqueados):
                cant_con_error += 1
                continue
            ok, errores_grupo, doc_data = _procesar_grupo(
                user, grupo, tipo, solo_validar=False
            )
            if ok and doc_data:
                cant_creados += 1
                creados.append(
                    {
                        "grupo": grupo.grupo,
                        "documento_id": doc_data.get("id"),
                        "prefijo": doc_data.get("prefijo"),
                        "numero_documento": doc_data.get("numero_documento"),
                    }
                )
            else:
                cant_con_error += 1
                errores_detalle.extend(errores_grupo)

        contadores = {
            "cant_procesados": len(seleccion),
            "cant_creados": cant_creados,
            "cant_con_error": cant_con_error,
            "documentos_creados": creados,
            "errores_detalle": errores_detalle,
        }
        _adjuntar_reporte_errores(contadores)
        return contadores
