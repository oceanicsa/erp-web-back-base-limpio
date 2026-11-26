"""
Importación Excel — configuración terceros/productos facturación masiva.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import Any, BinaryIO, Dict, List

from django.contrib.auth.models import AbstractUser
from django.db import transaction
from django.utils.translation import gettext as _
from openpyxl import Workbook, load_workbook

from ewoa.common.models.tercero import Tercero
from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.importer.validacion_importacion import normalizar_identificacion_excel
from ewoa.inventory.constants.facturacion_masiva_import import (
    COLUMNAS_IMPORT_CONFIG,
    LLAVE_ACTIVO,
    LLAVE_CANTIDAD,
    LLAVE_CODIGO_PRODUCTO,
    LLAVE_IDENTIFICACION,
    LLAVE_PRECIO,
)
from ewoa.inventory.errors.errores_facturacion_masiva import FacturacionMasivaError
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.services.facturacion_masiva_config_service import (
    FacturacionMasivaConfigService,
)
from ewoa.inventory.services.facturacion_masiva_helpers import validar_cantidad_config


def generar_plantilla_excel() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Configuracion"
    ws.append([titulo for _, titulo in COLUMNAS_IMPORT_CONFIG])
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def _mapa_columnas(header: tuple) -> Dict[str, int]:
    titulos = {
        titulo.upper().strip(): llave for llave, titulo in COLUMNAS_IMPORT_CONFIG
    }
    col_map: Dict[str, int] = {}
    for idx, celda in enumerate(header):
        texto = str(celda or "").strip().upper()
        if not texto:
            continue
        llave = titulos.get(texto)
        if llave:
            col_map[llave] = idx
    return col_map


def _valor_fila(row: tuple, col_map: Dict[str, int], llave: str) -> Any:
    idx = col_map.get(llave)
    if idx is None or idx >= len(row):
        return None
    return row[idx]


def _parse_activo(valor: Any) -> bool:
    if valor is None or str(valor).strip() == "":
        return True
    texto = str(valor).strip().upper()
    if texto in ("S", "SI", "1", "TRUE", "VERDADERO"):
        return True
    if texto in ("N", "NO", "0", "FALSE", "FALSO"):
        return False
    raise ValueError(_("Valor de activo no válido (use S o N)."))


def _parse_decimal_opcional(valor: Any) -> Decimal | None:
    if valor is None or str(valor).strip() == "":
        return None
    try:
        return Decimal(str(valor).replace(",", "."))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(_("Número no válido.")) from exc


def _leer_excel_desde_archivo(archivo: BinaryIO) -> list[tuple]:
    if hasattr(archivo, "read"):
        datos = archivo.read()
        if not datos:
            raise FacturacionMasivaError(
                message=_("El archivo Excel está vacío."),
                field="archivo",
                code="FMAS_030",
            )
        buffer = BytesIO(datos)
    else:
        buffer = BytesIO(archivo)
    wb = load_workbook(filename=buffer, read_only=True, data_only=True)
    ws = wb.active
    filas = list(ws.iter_rows(values_only=True))
    if not filas:
        raise FacturacionMasivaError(
            message=_("El archivo Excel está vacío."),
            field="archivo",
            code="FMAS_030",
        )
    return filas


def _mensaje_error(exc: Exception) -> str:
    if isinstance(exc, FacturacionMasivaError):
        return str(exc.detail.get("message") or exc)
    return str(exc)


def _errores_fila(
    num_fila: int, row: tuple, col_map: Dict[str, int]
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Valida una fila y devuelve (errores, datos_válidos).

    Acumula todos los errores de la fila antes de devolver.
    """
    errores: list[dict[str, Any]] = []
    ident_raw = _valor_fila(row, col_map, LLAVE_IDENTIFICACION)
    ident = ""
    try:
        ident = normalizar_identificacion_excel(ident_raw) or ""
    except (ValueError, TypeError) as exc:
        errores.append(
            {
                "fila": num_fila,
                "campo": LLAVE_IDENTIFICACION,
                "message": _mensaje_error(exc),
            }
        )
    if not errores and not ident:
        errores.append(
            {
                "fila": num_fila,
                "campo": LLAVE_IDENTIFICACION,
                "message": _("Identificación obligatoria."),
            }
        )

    codigo = str(_valor_fila(row, col_map, LLAVE_CODIGO_PRODUCTO) or "").strip()
    if not codigo:
        errores.append(
            {
                "fila": num_fila,
                "campo": LLAVE_CODIGO_PRODUCTO,
                "message": _("Código de producto obligatorio."),
            }
        )

    tercero = None
    if ident and not any(e.get("campo") == LLAVE_IDENTIFICACION for e in errores):
        tercero = Tercero.objects.filter(identificacion=ident, activo=True).first()
        if not tercero:
            errores.append(
                {
                    "fila": num_fila,
                    "campo": LLAVE_IDENTIFICACION,
                    "message": _("Tercero no encontrado o inactivo."),
                }
            )

    producto = None
    if codigo:
        producto = Producto.objects.filter(codigo=codigo, activo=True).first()
        if not producto:
            errores.append(
                {
                    "fila": num_fila,
                    "campo": LLAVE_CODIGO_PRODUCTO,
                    "message": _("Producto no encontrado o inactivo."),
                }
            )

    cantidad = None
    try:
        cantidad = _parse_decimal_opcional(_valor_fila(row, col_map, LLAVE_CANTIDAD))
        validar_cantidad_config(cantidad)
    except (ValueError, FacturacionMasivaError) as exc:
        errores.append(
            {
                "fila": num_fila,
                "campo": LLAVE_CANTIDAD,
                "message": _mensaje_error(exc),
            }
        )

    precio = None
    try:
        precio = _parse_decimal_opcional(_valor_fila(row, col_map, LLAVE_PRECIO))
    except ValueError as exc:
        errores.append(
            {
                "fila": num_fila,
                "campo": LLAVE_PRECIO,
                "message": _mensaje_error(exc),
            }
        )

    activo = True
    try:
        activo = _parse_activo(_valor_fila(row, col_map, LLAVE_ACTIVO))
    except ValueError as exc:
        errores.append(
            {
                "fila": num_fila,
                "campo": LLAVE_ACTIVO,
                "message": _mensaje_error(exc),
            }
        )

    if errores or not tercero or not producto:
        return errores, None

    return errores, {
        "tercero_id": tercero.id,
        "activo": activo,
        "producto_id": producto.id,
        "cantidad": cantidad,
        "precio_unitario": precio,
    }


class FacturacionMasivaImportService:
    @classmethod
    def procesar_archivo(  # pylint: disable=too-many-locals
        cls,
        user: AbstractUser,
        archivo: BinaryIO,
        *,
        solo_validar: bool = False,
    ) -> dict[str, Any]:
        FacturacionMasivaConfigService.validar_gestion(user)
        rows = _leer_excel_desde_archivo(archivo)
        col_map = _mapa_columnas(rows[0])
        for llave, titulo in COLUMNAS_IMPORT_CONFIG[:2]:
            if llave not in col_map:
                raise FacturacionMasivaError(
                    message=_("Falta la columna «%(col)s» en el Excel.")
                    % {"col": titulo},
                    field="archivo",
                    code="FMAS_031",
                )
        errores: List[dict[str, Any]] = []
        agrupado: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"activo": True, "productos_por_id": {}}
        )
        for num_fila, row in enumerate(rows[1:], start=2):
            if not any(row):
                continue
            errores_fila, datos = _errores_fila(num_fila, row, col_map)
            if errores_fila:
                errores.extend(errores_fila)
                continue
            assert datos is not None
            clave = str(datos["tercero_id"])
            agrupado[clave]["tercero_id"] = datos["tercero_id"]
            agrupado[clave]["activo"] = datos["activo"]
            agrupado[clave]["productos_por_id"][datos["producto_id"]] = {
                "producto_id": datos["producto_id"],
                "cantidad": datos["cantidad"],
                "precio_unitario": datos["precio_unitario"],
            }
        if errores:
            return {
                "valido": False,
                "cant_filas": len(rows) - 1,
                "cant_errores": len(errores),
                "errores": errores[:100],
            }
        if solo_validar:
            return {
                "valido": True,
                "cant_terceros": len(agrupado),
                "cant_filas": sum(
                    len(v["productos_por_id"]) for v in agrupado.values()
                ),
            }
        db_alias = resolve_tenant_db_alias(user)
        guardados = 0
        with transaction.atomic(using=db_alias):
            for datos in agrupado.values():
                productos = list(datos["productos_por_id"].values())
                FacturacionMasivaConfigService.guardar_tercero_config(
                    user,
                    tercero_id=datos["tercero_id"],
                    activo=datos["activo"],
                    productos=productos,
                )
                guardados += 1
        return {
            "valido": True,
            "cant_terceros": guardados,
            "cant_filas": sum(len(v["productos_por_id"]) for v in agrupado.values()),
        }
