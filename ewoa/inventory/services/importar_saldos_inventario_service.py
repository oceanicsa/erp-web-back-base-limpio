"""Importación síncrona de saldos iniciales de inventario (documento SINV).

Una bodega por archivo; carga parcial de filas válidas; Excel de errores en S3.
"""

# pylint: disable=too-many-return-statements,too-many-arguments

from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import Any, Dict, List, Optional, Tuple

from django.contrib.auth.models import AbstractUser
from django.db import transaction
from openpyxl import load_workbook
from rest_framework.exceptions import ValidationError

from ewoa.core.models.mixins import obtener_excel_base_de_campos
from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.importer.validacion_importacion import parse_fecha_importacion_excel
from ewoa.inventory.constants.importar_saldos_inventario_constants import (
    AYUDA_POR_TIPO_ERROR,
    MODO_AGREGAR_AJUSTE,
    MODO_PRIMERA_CARGA,
    MODO_REEMPLAZAR,
    MODOS_VALIDOS,
    OBSERVACION_AJUSTE_SALDOS,
    OBSERVACION_SALDO_INICIAL,
    TIPO_ERR_CANTIDAD_COSTO,
    TIPO_ERR_DESCRIPCION_AMBIGUA,
    TIPO_ERR_NO_ENCONTRADO,
    TIPO_ERR_NO_EXISTENCIAS,
    TIPO_ERR_REPETIDO,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento import DocumentoPrefijoBodegaError
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import Documento, OrigenChoices
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.serializers.documentos import (
    DocumentoItemSerializer,
    DocumentoSerializer,
)
from ewoa.inventory.services.documento_item_services import DocumentoItemService
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.services.importar_movimientos_facturacion_service import (
    _decimal_desde_excel,
    _mapear_columnas_excel,
)
from ewoa.inventory.services.importar_saldos_inventario_campos import (
    filas_plantilla_desde_productos,
    obtener_campos_plantilla_saldos_inventario,
)
from ewoa.users.services.usuario_tipo_documento_service import (
    validar_tipo_documento_permitido_para_usuario,
)

LOGGER = logging.getLogger(__name__)


class ImportarSaldosInventarioError(Exception):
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
class FilaSaldoValida:
    fila_excel: int
    producto_id: int
    cantidad: Decimal
    costo_unitario: Decimal
    uso_costo_ultimo: bool


def clave_descripcion_import(texto: str) -> str:
    """
    Coincidencia exacta con el maestro (solo quita espacios al inicio/fin).
    """
    return (texto or "").strip()


def _error_fila(
    fila: int,
    columna: str,
    error: str,
    *,
    valor: str = "",
    tipo_error: str = "Validación",
) -> Dict[str, Any]:
    return {
        "fila": fila,
        "columna": columna,
        "valor": valor or "(vacío)",
        "error": error,
        "tipo_error": tipo_error,
    }


def _titulo_columna_normalizado(valor: Any) -> str:
    texto = str(valor or "").strip()
    if texto.endswith("*"):
        texto = texto[:-1].strip()
    return texto.upper()


def _adjuntar_reporte_errores_saldos(contadores: Dict[str, Any]) -> None:
    errores = contadores.get("errores_detalle") or []
    if not errores:
        return
    try:
        from ewoa.importer.utils.s3_error_reports import generate_error_report_s3

        url = generate_error_report_s3(errores, "saldos_inventario")
        if url:
            contadores["archivo_errores"] = url
    except Exception as exc:  # pylint: disable=broad-except
        LOGGER.warning("No se generó reporte S3 de errores saldos: %s", exc)


def _fila_encabezado_plantilla(ws) -> Optional[int]:
    for row_idx in range(1, 20):
        celdas = [_titulo_columna_normalizado(c.value) for c in ws[row_idx]]
        tiene_desc = any("DESCRIP" in c for c in celdas)
        tiene_cant = any("CANTIDAD" in c for c in celdas)
        if tiene_desc and tiene_cant:
            return row_idx
    return None


def _leer_filas_saldos_excel(  # pylint: disable=too-many-locals
    archivo: Any,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    campos = obtener_campos_plantilla_saldos_inventario()
    errores: List[Dict[str, Any]] = []
    filas: List[Dict[str, Any]] = []
    archivo.seek(0)
    wb = load_workbook(BytesIO(archivo.read()), data_only=True)
    ws = wb.active
    fila_header = _fila_encabezado_plantilla(ws)
    if fila_header is None:
        errores.append(
            _error_fila(
                1,
                "Encabezado",
                "No se encontró la fila de columnas (Descripción, Cantidad).",
            )
        )
        return filas, errores

    headers = [cell.value for cell in ws[fila_header]]
    mapa = _mapear_columnas_excel(headers, campos)
    if "descripcion" not in mapa:
        errores.append(
            _error_fila(
                fila_header,
                "Descripción",
                "Falta la columna Descripción en el archivo.",
            )
        )
        return filas, errores

    col_desc = mapa["descripcion"]

    for row_idx in range(fila_header + 1, ws.max_row + 1):
        row = ws[row_idx]
        if col_desc >= len(row):
            continue
        desc_raw = row[col_desc].value
        if desc_raw is None or str(desc_raw).strip() == "":
            continue
        valores: Dict[str, Any] = {}
        for llave, col_idx in mapa.items():
            if col_idx < len(row):
                valores[llave] = row[col_idx].value
        filas.append({"fila_excel": row_idx, "valores": valores})

    return filas, errores


def _indice_productos_por_descripcion() -> Dict[str, Optional[Producto]]:
    indice: Dict[str, Optional[Producto]] = {}
    qs = Producto.objects.filter(activo=True).select_related("unidad_medida")
    for producto in qs:
        clave = clave_descripcion_import(producto.descripcion)
        if not clave:
            continue
        if clave in indice:
            indice[clave] = None
        else:
            indice[clave] = producto
    return indice


class ImportarSaldosInventarioService:
    @classmethod
    def validate_permissions(cls, user: AbstractUser) -> None:
        DocumentoService.validate_permissions(user, "create")

    @classmethod
    def resolve_bodega(cls, user: AbstractUser, bodega_id: Any) -> Bodega:
        if bodega_id in (None, ""):
            raise ImportarSaldosInventarioError(
                message="Debe indicar la bodega.",
                solution="Seleccione la bodega a importar.",
                error_field="bodega",
            )
        try:
            bodega = Bodega.objects.get(pk=int(bodega_id), activo=True)
        except (Bodega.DoesNotExist, TypeError, ValueError) as exc:
            raise ImportarSaldosInventarioError(
                message="La bodega no existe o está inactiva.",
                solution="Seleccione una bodega activa.",
                error_field="bodega",
            ) from exc
        try:
            DocumentoService.validate_prefijo_bodega_usuario(
                user, bodega.prefijo, action="create"
            )
        except DocumentoPrefijoBodegaError as exc:
            raise ImportarSaldosInventarioError(
                message=(
                    "No puede importar saldos en una bodega distinta a la asignada "
                    "a su usuario."
                ),
                solution=(
                    "Seleccione su bodega en el modal o solicite a un administrador "
                    "la importación en otra bodega."
                ),
                error_field="bodega",
                status_code=403,
            ) from exc
        return bodega

    @classmethod
    def obtener_tipo_sinv(cls) -> TipoDocumento:
        codigo = TipoDocumentoConstants.CODIGO_TIPO_SALDO_INICIAL_INVENTARIO
        tipo = TipoDocumento.objects.filter(codigo=codigo, activo=True).first()
        if tipo is None:
            raise ImportarSaldosInventarioError(
                message="No está configurado el tipo de documento SINV.",
                solution="Ejecute el poblamiento de tipos de documento del tenant.",
                error_field="tipo_documento",
            )
        return tipo

    @classmethod
    def _qs_sinv_bodega(cls, bodega_id: int):
        codigo = TipoDocumentoConstants.CODIGO_TIPO_SALDO_INICIAL_INVENTARIO
        return (
            Documento.objects.filter(
                tipo_de_documento__codigo=codigo,
                anulado=False,
                documentos_items__bodega_id=bodega_id,
            )
            .distinct()
            .order_by("-fecha", "-id")
        )

    @classmethod
    def contexto_bodega(cls, user: AbstractUser, bodega_id: Any) -> Dict[str, Any]:
        bodega = cls.resolve_bodega(user, bodega_id)
        docs = list(cls._qs_sinv_bodega(bodega.id)[:1])
        doc_info = None
        if docs:
            doc = docs[0]
            tipo = doc.tipo_de_documento
            doc_info = {
                "id": doc.id,
                "fecha": doc.fecha.isoformat(),
                "prefijo": doc.prefijo,
                "numero_documento": doc.numero_documento,
                "etiqueta": f"{tipo.codigo}-{doc.numero_documento:04d}",
            }
        productos = Producto.objects.filter(
            activo=True, maneja_existencias=True
        ).count()
        return {
            "bodega_id": bodega.id,
            "bodega_descripcion": bodega.descripcion,
            "tiene_saldo_inicial": bool(docs),
            "documento_saldo_inicial": doc_info,
            "productos_plantilla": productos,
        }

    @classmethod
    def plantilla_excel(cls, user: AbstractUser, bodega_id: Any):
        cls.validate_permissions(user)
        bodega = cls.resolve_bodega(user, bodega_id)
        campos = obtener_campos_plantilla_saldos_inventario()
        qs = Producto.objects.filter(activo=True, maneja_existencias=True)
        filas = filas_plantilla_desde_productos(qs)
        nombre = f"saldos_{bodega.prefijo or bodega.id}"
        bloqueadas = frozenset({"referencia", "descripcion", "unidad"})
        return obtener_excel_base_de_campos(
            campos,
            nombre,
            filas_ejemplo=filas,
            columnas_bloqueadas_llaves=bloqueadas,
        )

    @classmethod
    def _parse_fecha_corte(cls, raw: Any) -> date:
        try:
            return parse_fecha_importacion_excel(raw)
        except ValueError as exc:
            raise ImportarSaldosInventarioError(
                message=str(exc),
                solution="Use una fecha válida en formato dd/mm/aaaa.",
                error_field="fecha_corte",
            ) from exc

    @classmethod
    def _validar_modo(cls, modo: str, tiene_saldo_previo: bool) -> Tuple[str, str]:
        if modo not in MODOS_VALIDOS:
            raise ImportarSaldosInventarioError(
                message="Modo de importación no válido.",
                solution="Use primera_carga, reemplazar o agregar_ajuste.",
                error_field="modo",
            )
        if tiene_saldo_previo and modo == MODO_PRIMERA_CARGA:
            raise ImportarSaldosInventarioError(
                message="La bodega ya tiene un saldo inicial importado.",
                solution="Elija Reemplazar o Agregar como ajuste.",
                error_field="modo",
            )
        observacion = OBSERVACION_SALDO_INICIAL
        if modo == MODO_AGREGAR_AJUSTE:
            observacion = OBSERVACION_AJUSTE_SALDOS
        elif tiene_saldo_previo and modo == MODO_REEMPLAZAR:
            observacion = OBSERVACION_SALDO_INICIAL
        return modo, observacion

    @classmethod
    def _validar_fila(
        cls,
        fila: Dict[str, Any],
        indice: Dict[str, Optional[Producto]],
        vistos: set[int],
    ) -> Tuple[Optional[FilaSaldoValida], Optional[Dict[str, Any]], bool]:
        """
        Retorna (válida, error, ignorada_sin_cantidad).
        """
        fila_excel = int(fila["fila_excel"])
        vals = fila["valores"]
        desc_raw = str(vals.get("descripcion") or "").strip()
        cantidad_raw = vals.get("cantidad")
        costo_raw = vals.get("costo_unitario")

        if cantidad_raw is None or str(cantidad_raw).strip() == "":
            return None, None, True

        cantidad = _decimal_desde_excel(cantidad_raw)
        if cantidad is None:
            return (
                None,
                _error_fila(
                    fila_excel,
                    "Cantidad",
                    "La cantidad no es un número válido.",
                    valor=str(cantidad_raw),
                    tipo_error=TIPO_ERR_CANTIDAD_COSTO,
                ),
                False,
            )
        if cantidad < 0:
            return (
                None,
                _error_fila(
                    fila_excel,
                    "Cantidad",
                    "La cantidad debe ser mayor o igual a cero.",
                    valor=str(cantidad_raw),
                    tipo_error=TIPO_ERR_CANTIDAD_COSTO,
                ),
                False,
            )
        if cantidad == 0:
            return (
                None,
                _error_fila(
                    fila_excel,
                    "Cantidad",
                    "La cantidad cero no es válida; deje la celda vacía para ignorar.",
                    valor="0",
                    tipo_error=TIPO_ERR_CANTIDAD_COSTO,
                ),
                False,
            )

        clave = clave_descripcion_import(desc_raw)
        producto = indice.get(clave)
        if producto is None and clave not in indice:
            return (
                None,
                _error_fila(
                    fila_excel,
                    "Descripción",
                    f"No existe producto con descripción «{desc_raw}».",
                    valor=desc_raw,
                    tipo_error=TIPO_ERR_NO_ENCONTRADO,
                ),
                False,
            )
        if producto is None:
            return (
                None,
                _error_fila(
                    fila_excel,
                    "Descripción",
                    (
                        "Hay más de un producto con la misma descripción. "
                        "Se recomienda poner otro nombre al producto en el maestro."
                    ),
                    valor=desc_raw,
                    tipo_error=TIPO_ERR_DESCRIPCION_AMBIGUA,
                ),
                False,
            )
        if not producto.maneja_existencias:
            return (
                None,
                _error_fila(
                    fila_excel,
                    "Descripción",
                    "El producto no maneja existencias.",
                    valor=desc_raw,
                    tipo_error=TIPO_ERR_NO_EXISTENCIAS,
                ),
                False,
            )
        if producto.id in vistos:
            return (
                None,
                _error_fila(
                    fila_excel,
                    "Descripción",
                    "El producto está repetido en el archivo.",
                    valor=desc_raw,
                    tipo_error=TIPO_ERR_REPETIDO,
                ),
                False,
            )
        vistos.add(producto.id)

        costo = _decimal_desde_excel(costo_raw)
        uso_costo_ultimo = False
        if costo is None:
            costo = producto.costo_ultimo or Decimal("0")
            uso_costo_ultimo = True
        elif costo < 0:
            return (
                None,
                _error_fila(
                    fila_excel,
                    "Costo unitario",
                    "El costo debe ser mayor o igual a cero.",
                    valor=str(costo_raw),
                    tipo_error=TIPO_ERR_CANTIDAD_COSTO,
                ),
                False,
            )

        return (
            FilaSaldoValida(
                fila_excel=fila_excel,
                producto_id=producto.id,
                cantidad=cantidad,
                costo_unitario=costo,
                uso_costo_ultimo=uso_costo_ultimo,
            ),
            None,
            False,
        )

    @classmethod
    def _anular_sinv_bodega(cls, user: AbstractUser, bodega_id: int) -> None:
        for documento in cls._qs_sinv_bodega(bodega_id):
            motivo_bloqueo = DocumentoService.mensaje_bloqueo_anulacion(
                documento, user=user
            )
            if motivo_bloqueo:
                raise ImportarSaldosInventarioError(
                    message=(
                        f"No se puede reemplazar: {motivo_bloqueo} "
                        f"(documento {documento.id})."
                    ),
                    solution="Anule manualmente los SINV previos o use ajuste.",
                    error_field="modo",
                )
            DocumentoService.anular_documento(user, documento.id)

    @classmethod
    def _crear_documento_con_items(
        cls,
        user: AbstractUser,
        tipo: TipoDocumento,
        bodega: Bodega,
        fecha_corte: date,
        observaciones: str,
        filas_validas: List[FilaSaldoValida],
    ) -> Documento:
        validar_tipo_documento_permitido_para_usuario(user, tipo.id)
        db_alias = resolve_tenant_db_alias(user)
        with transaction.atomic(using=db_alias):
            doc_data: Dict[str, Any] = {
                "tipo_de_documento": tipo.id,
                "prefijo": bodega.prefijo,
                "fecha": fecha_corte.isoformat(),
                "observaciones": observaciones,
                "origen": OrigenChoices.IMPORTADO,
            }
            doc_serializer = DocumentoSerializer(data=doc_data)
            resultado = DocumentoService.crear_documento(user, doc_serializer)
            doc_id = resultado["data"]["id"]
            for fila in filas_validas:
                item_data = {
                    "documento": doc_id,
                    "bodega": bodega.id,
                    "producto": fila.producto_id,
                    "cantidad": str(fila.cantidad),
                    "costo_unitario": str(fila.costo_unitario),
                }
                item_serializer = DocumentoItemSerializer(data=item_data)
                DocumentoItemService.crear_item(user, item_serializer)
            return Documento.objects.get(pk=doc_id)

    @classmethod
    def _agrupar_errores(cls, errores: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        conteo = Counter(e.get("tipo_error", "Validación") for e in errores)
        resultado: List[Dict[str, Any]] = []
        for causa, cantidad in sorted(conteo.items(), key=lambda x: (-x[1], x[0])):
            resultado.append(
                {
                    "causa": causa,
                    "mensaje_ayuda": AYUDA_POR_TIPO_ERROR.get(causa, ""),
                    "cantidad": cantidad,
                }
            )
        return resultado

    @classmethod
    def procesar_archivo(  # pylint: disable=too-many-locals
        cls,
        user: AbstractUser,
        *,
        bodega_id: Any,
        fecha_corte_raw: Any,
        modo: str,
        archivo: Any,
    ) -> Dict[str, Any]:
        cls.validate_permissions(user)
        bodega = cls.resolve_bodega(user, bodega_id)
        if not archivo or not str(archivo.name).lower().endswith(".xlsx"):
            raise ImportarSaldosInventarioError(
                message="El archivo debe ser Excel (.xlsx).",
                solution="Descargue y use la plantilla del sistema.",
            )
        fecha_corte = cls._parse_fecha_corte(fecha_corte_raw)
        DocumentoService.validate_fecha_periodo(fecha_corte.isoformat())

        tiene_previo = cls._qs_sinv_bodega(bodega.id).exists()
        modo, observacion = cls._validar_modo(modo, tiene_previo)
        tipo = cls.obtener_tipo_sinv()

        filas_excel, errores_parse = _leer_filas_saldos_excel(archivo)
        errores: List[Dict[str, Any]] = list(errores_parse)
        validas: List[FilaSaldoValida] = []
        filas_ignoradas = 0
        costo_ultimo_count = 0
        indice = _indice_productos_por_descripcion()
        vistos: set[int] = set()

        for fila in filas_excel:
            fila_ok, err, ignorada = cls._validar_fila(fila, indice, vistos)
            if ignorada:
                filas_ignoradas += 1
                continue
            if err:
                errores.append(err)
                continue
            if fila_ok:
                validas.append(fila_ok)
                if fila_ok.uso_costo_ultimo:
                    costo_ultimo_count += 1

        cant_procesados = len(filas_excel)
        cant_con_error = len(errores)
        documento_data = None

        if validas and modo == MODO_REEMPLAZAR and tiene_previo:
            cls._anular_sinv_bodega(user, bodega.id)

        if validas:
            try:
                documento = cls._crear_documento_con_items(
                    user,
                    tipo,
                    bodega,
                    fecha_corte,
                    observacion,
                    validas,
                )
                tipo_cod = documento.tipo_de_documento.codigo
                documento_data = {
                    "id": documento.id,
                    "fecha": documento.fecha.isoformat(),
                    "etiqueta": f"{tipo_cod}-{documento.numero_documento:04d}",
                    "prefijo": documento.prefijo,
                    "numero_documento": documento.numero_documento,
                }
            except (ValidationError, ImportarSaldosInventarioError):
                raise
            except Exception as exc:  # pylint: disable=broad-except
                LOGGER.exception("Error creando SINV importación: %s", exc)
                raise ImportarSaldosInventarioError(
                    message="No se pudo crear el documento de saldos.",
                    solution=str(exc),
                ) from exc

        unidades = sum((f.cantidad for f in validas), Decimal("0"))
        valor = sum((f.cantidad * f.costo_unitario for f in validas), Decimal("0"))

        contadores: Dict[str, Any] = {
            "cant_procesados": cant_procesados,
            "cant_items_importados": len(validas),
            "cant_con_error": cant_con_error,
            "filas_ignoradas_sin_cantidad": filas_ignoradas,
            "productos_costo_ultimo": costo_ultimo_count,
            "unidades_total": str(unidades),
            "valor_inventario": str(valor),
            "documento": documento_data,
            "errores_detalle": errores,
            "errores_por_causa": cls._agrupar_errores(errores),
            "bodega_id": bodega.id,
            "fecha_corte": fecha_corte.isoformat(),
            "modo": modo,
            "exito_parcial_o_total": bool(validas),
        }
        _adjuntar_reporte_errores_saldos(contadores)
        return contadores
