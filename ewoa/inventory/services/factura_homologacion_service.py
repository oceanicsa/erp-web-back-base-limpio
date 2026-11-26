"""Homologación de ítems leídos por OCR contra el catálogo de productos ERP.

Estrategia (sin forzar match):
1. Búsqueda exacta en ProductoTerceroMapeo por (tercero, codigo_proveedor).
2. Fallback: búsqueda case-insensitive por descripción en Producto.
3. Si no hay match de producto, clasificar como gasto y buscar en catálogo Gasto.
4. Si ninguna opción da resultado → estado "sin_homologar".
   El usuario vincula o crea el producto/gasto manualmente.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional

from ewoa.inventory.models.gasto import Gasto
from ewoa.inventory.models.producto_tercero_mapeo import ProductoTerceroMapeo
from ewoa.inventory.models.productos import Producto

logger = logging.getLogger(__name__)

ESTADO_VINCULADO = "vinculado"
ESTADO_SIN_HOMOLOGAR = "sin_homologar"

_VALORES_TEXTO_VACIO = frozenset({"none", "null", "n/a", "na", "undefined"})

TIPO_LINEA_PRODUCTO = "producto"
TIPO_LINEA_GASTO = "gasto"

_PALABRAS_CLAVE_GASTO = (
    "servicio",
    "arriendo",
    "alquiler",
    "honorario",
    "honorarios",
    "flete",
    "transporte",
    "mensajería",
    "mensajeria",
    "energía",
    "energia",
    "agua",
    "internet",
    "telefonía",
    "telefonia",
    "mantenimiento",
    "consultoría",
    "consultoria",
    "asesoría",
    "asesoria",
    "seguro",
    "publicidad",
    "papelería",
    "papeleria",
    "aseo",
    "limpieza",
    "comisión",
    "comision",
    "suscripción",
    "suscripcion",
    "licencia",
    "software",
    "hosting",
    "dominio",
    "nómina",
    "nomina",
    "salario",
    "viático",
    "viatico",
    "peaje",
    "parqueadero",
    "estacionamiento",
    "combustible",
    "gasolina",
    "diesel",
    "acueducto",
    "alcantarillado",
    "gas natural",
    "telecomunicaciones",
)


class FacturaHomologacionService:
    @staticmethod
    def _nombre_producto_erp(producto: Producto) -> str:
        descripcion = (producto.descripcion or "").strip()
        codigo = (producto.codigo or "").strip()
        if descripcion and descripcion.lower() not in _VALORES_TEXTO_VACIO:
            return descripcion
        if codigo:
            return codigo
        return f"Producto #{producto.id}"

    @staticmethod
    def _texto_valido(valor: Optional[str]) -> bool:
        texto = (valor or "").strip()
        return bool(texto) and texto.lower() not in _VALORES_TEXTO_VACIO

    @staticmethod
    def homologar_items(
        items: List[Dict[str, Any]],
        tercero_id: Optional[int],
    ) -> List[Dict[str, Any]]:
        """
        Agrega campos de homologación a cada ítem.

        Args:
            items: Lista de dicts con al menos ``descripcion`` y opcionalmente ``codigo_proveedor``.
            tercero_id: ID del Tercero (proveedor) para buscar en ProductoTerceroMapeo.

        Returns:
            Misma lista con campos extra de homologación y ``tipo_linea``.
        """
        resultado: List[Dict[str, Any]] = []
        for item in items:
            homologado = FacturaHomologacionService._homologar_item(item, tercero_id)
            resultado.append({**item, **homologado})
        return resultado

    @staticmethod
    def _homologar_item(
        item: Dict[str, Any],
        tercero_id: Optional[int],
    ) -> Dict[str, Any]:
        codigo_proveedor: str = (item.get("codigo_proveedor") or "").strip()
        descripcion: str = (item.get("descripcion") or "").strip()

        producto_match = FacturaHomologacionService._buscar_producto(
            tercero_id=tercero_id,
            codigo_proveedor=codigo_proveedor,
            descripcion=descripcion,
        )
        if producto_match:
            return {
                **producto_match,
                "tipo_linea": TIPO_LINEA_PRODUCTO,
                "gasto_id": None,
                "gasto_codigo": None,
                "gasto_nombre": None,
            }

        es_gasto = FacturaHomologacionService._parece_gasto(descripcion)
        gasto_match = FacturaHomologacionService._buscar_gasto(descripcion)

        if gasto_match:
            return {
                **gasto_match,
                "tipo_linea": TIPO_LINEA_GASTO,
                "producto_id": None,
                "producto_codigo": None,
                "producto_nombre_erp": None,
            }

        if es_gasto:
            return {
                "estado_homologacion": ESTADO_SIN_HOMOLOGAR,
                "tipo_linea": TIPO_LINEA_GASTO,
                "producto_id": None,
                "producto_codigo": None,
                "producto_nombre_erp": None,
                "gasto_id": None,
                "gasto_codigo": None,
                "gasto_nombre": None,
            }

        return {
            "estado_homologacion": ESTADO_SIN_HOMOLOGAR,
            "tipo_linea": TIPO_LINEA_PRODUCTO,
            "producto_id": None,
            "producto_codigo": None,
            "producto_nombre_erp": None,
            "gasto_id": None,
            "gasto_codigo": None,
            "gasto_nombre": None,
        }

    @staticmethod
    def _buscar_producto(
        tercero_id: Optional[int],
        codigo_proveedor: str,
        descripcion: str,
    ) -> Optional[Dict[str, Any]]:
        if tercero_id and codigo_proveedor:
            mapeo = (
                ProductoTerceroMapeo.objects.filter(
                    tercero_id=tercero_id,
                    codigo_producto_proveedor__iexact=codigo_proveedor,
                    activo=True,
                )
                .select_related("producto")
                .first()
            )
            if mapeo and mapeo.producto_id:
                return {
                    "estado_homologacion": ESTADO_VINCULADO,
                    "producto_id": mapeo.producto_id,
                    "producto_codigo": mapeo.producto.codigo,
                    "producto_nombre_erp": FacturaHomologacionService._nombre_producto_erp(
                        mapeo.producto
                    ),
                }

        if FacturaHomologacionService._texto_valido(descripcion):
            producto = (
                Producto.objects.filter(
                    descripcion__icontains=descripcion[:50],
                    activo=True,
                )
                .only("id", "codigo", "descripcion")
                .first()
            )
            if producto:
                return {
                    "estado_homologacion": ESTADO_VINCULADO,
                    "producto_id": producto.id,
                    "producto_codigo": producto.codigo,
                    "producto_nombre_erp": FacturaHomologacionService._nombre_producto_erp(
                        producto
                    ),
                }

        return None

    @staticmethod
    def _buscar_gasto(descripcion: str) -> Optional[Dict[str, Any]]:
        if not descripcion:
            return None

        fragmento = descripcion[:50].strip()
        if not fragmento:
            return None

        gasto = (
            Gasto.objects.filter(
                nombre__icontains=fragmento,
                activo=True,
            )
            .only("id", "codigo", "nombre")
            .first()
        )
        if not gasto:
            return None

        return {
            "estado_homologacion": ESTADO_VINCULADO,
            "gasto_id": gasto.id,
            "gasto_codigo": gasto.codigo,
            "gasto_nombre": gasto.nombre,
        }

    @staticmethod
    def _parece_gasto(descripcion: str) -> bool:
        if not descripcion:
            return False

        texto = descripcion.lower()
        texto = re.sub(r"\s+", " ", texto).strip()
        return any(palabra in texto for palabra in _PALABRAS_CLAVE_GASTO)
