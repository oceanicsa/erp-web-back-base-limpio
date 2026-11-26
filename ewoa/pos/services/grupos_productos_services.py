"""
Servicio para construir el endpoint compuesto:
GET /api/pos/grupos-productos
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Iterable

from dateutil.relativedelta import relativedelta
from django.db.models import Q, Sum
from django.db.models.functions import Coalesce

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import DocumentoItem, EstadoEdicionChoices
from ewoa.inventory.models.grupo import Grupo
from ewoa.inventory.models.productos import (
    Producto,
    ProductoCodigoBarra,
    ProductoPrecio,
)
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.services.producto_saldo_listado_service import (
    ProductoSaldoListadoService,
)
from ewoa.inventory.services.productos_mas_vendidos_service import (
    ProductosMasVendidosService,
)
from ewoa.inventory.utils.producto_busqueda import q_busqueda_producto_texto
from ewoa.inventory.utils.producto_usar_en_facturacion import (
    aplicar_filtro_usar_en_facturacion_en_catalogo,
    clase_documento_requiere_usar_en_facturacion,
)
from ewoa.inventory.utils.s3_adjuntos import get_adjunto_presigned_url
from ewoa.inventory.utils.s3_productos import get_producto_foto_presigned_url
from ewoa.pos.constants import CONFIG_POS_GRUPO_PREDETERMINADO
from ewoa.pos.utils.fecha_operativa import (
    obtener_fecha_operativa_pos,
    q_fecha_operativa_documento_rango,
)

_TOP_VENTAS_LIMITE = 10

_CLASES_COMPRA_USAR_COSTO = (
    TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
    TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA,
)


class GruposProductosService:
    @staticmethod
    def _resolver_grupo_predeterminado(grupos: list[Grupo]) -> int | None:
        if not grupos:
            return None
        cfg_id = ConfiguracionGeneral.get_int(
            CONFIG_POS_GRUPO_PREDETERMINADO, default=None
        )
        if cfg_id is not None and any(g.id == cfg_id for g in grupos):
            return int(cfg_id)
        return grupos[0].id

    @staticmethod
    def _usar_costo_para_tipo_documento(tipo_documento_id: int | None) -> bool:
        if not tipo_documento_id:
            return False
        try:
            clase = (
                TipoDocumento.objects.filter(id=tipo_documento_id, activo=True)
                .values_list("clase_documento", flat=True)
                .get()
            )
        except TipoDocumento.DoesNotExist:
            return False
        return clase in _CLASES_COMPRA_USAR_COSTO

    @staticmethod
    def _clase_documento_tipo(tipo_documento_id: int | None) -> int | None:
        if not tipo_documento_id:
            return None
        try:
            return int(
                TipoDocumento.objects.filter(id=tipo_documento_id, activo=True)
                .values_list("clase_documento", flat=True)
                .get()
            )
        except (TipoDocumento.DoesNotExist, TypeError, ValueError):
            return None

    @staticmethod
    def _catalogo_exige_usar_en_facturacion(tipo_documento_id: int | None) -> bool:
        """Catálogo POS / Diseño B: solo FV, NC FV y ND FV ocultan productos sin flag.

        Sin tipo de documento se mantiene el filtro (comportamiento POS clásico).
        """
        if not tipo_documento_id:
            return True
        clase = GruposProductosService._clase_documento_tipo(tipo_documento_id)
        return clase_documento_requiere_usar_en_facturacion(clase)

    @staticmethod
    def _filtros_producto_catalogo(
        *,
        solo_productos_activos: bool,
        exigir_usar_en_facturacion: bool,
        sin_grupo: bool = False,
    ) -> dict[str, Any]:
        filtros: dict[str, Any] = {}
        if sin_grupo:
            filtros["grupo_id__isnull"] = True
        if solo_productos_activos:
            filtros["activo"] = True
        return filtros

    @staticmethod
    def _pedir_precios_cero_factura_compra(tipo_documento_id: int | None) -> bool:
        if not ConfiguracionGeneral.pedir_precios_compras():
            return False
        if not tipo_documento_id:
            return False
        try:
            clase = (
                TipoDocumento.objects.filter(id=tipo_documento_id, activo=True)
                .values_list("clase_documento", flat=True)
                .get()
            )
        except TipoDocumento.DoesNotExist:
            return False
        return clase == TipoDocumentoConstants.CLASE_FACTURA_COMPRA

    @staticmethod
    def _cargar_precios_y_codigos(
        producto_ids: Iterable[int],
        *,
        usar_costo: bool = False,
        forzar_precio_cero: bool = False,
    ) -> tuple[dict[int, float], dict[int, list[str]]]:
        ids = list(dict.fromkeys(producto_ids))
        precios_por_producto: dict[int, float] = {}
        codigos_por_producto: dict[int, list[str]] = {pid: [] for pid in ids}

        if not ids:
            return precios_por_producto, codigos_por_producto

        if forzar_precio_cero:
            for row in Producto.objects.filter(id__in=ids).values("id"):
                precios_por_producto[row["id"]] = 0.0
        elif usar_costo:
            for row in Producto.objects.filter(id__in=ids).values("id", "costo_ultimo"):
                precios_por_producto[row["id"]] = float(row["costo_ultimo"] or 0)
        else:
            precios = ProductoPrecio.objects.filter(producto_id__in=ids).order_by(
                "producto_id", "numero_precio"
            )
            for pr in precios:
                if pr.producto_id not in precios_por_producto:
                    precios_por_producto[pr.producto_id] = float(pr.precio)

        codigos = ProductoCodigoBarra.objects.filter(producto_id__in=ids).order_by(
            "producto_id", "codigo_barra"
        )
        for cb in codigos:
            codigos_por_producto.setdefault(cb.producto_id, []).append(cb.codigo_barra)

        return precios_por_producto, codigos_por_producto

    @staticmethod
    def _item_producto_payload(
        p: Producto,
        precios_por_producto: dict[int, float],
        codigos_por_producto: dict[int, list[str]],
    ) -> dict[str, Any]:
        foto_url = None
        if p.foto:
            foto_raw = p.foto.strip()
            if foto_raw.startswith("data:image/"):
                foto_url = foto_raw
            else:
                foto_url = get_adjunto_presigned_url(foto_raw, expires_in=28800)
        return {
            "id": p.id,
            "codigo": p.codigo,
            "descripcion": p.descripcion,
            "detalles": p.detalles,
            "activo": p.activo,
            "foto": p.foto,
            "foto_url": foto_url,
            "precio": precios_por_producto.get(p.id, 0),
            "costo_ultimo": float(p.costo_ultimo or 0),
            "codigos_barra": codigos_por_producto.get(p.id, []),
            "unidad_medida": (
                getattr(p.unidad_medida, "descripcion", None)
                if p.unidad_medida_id
                else None
            ),
            "tarifa_iva": (
                getattr(p.tarifa_iva, "descripcion", None) if p.tarifa_iva_id else None
            ),
            "iva_porcentaje": (
                float(p.tarifa_iva.porcentaje)
                if p.tarifa_iva_id and p.tarifa_iva
                else 0.0
            ),
            "inc_porcentaje": (
                float(p.tarifa_inc.porcentaje)
                if p.tarifa_inc_id and p.tarifa_inc
                else 0.0
            ),
            "maneja_existencias": bool(p.maneja_existencias),
            "saldo_bodega": None,
        }

    @staticmethod
    def _enriquecer_saldos_en_respuesta(
        data: dict[str, Any], bodega_id: int | None
    ) -> None:
        if not bodega_id:
            return

        producto_ids: set[int] = set()

        def _recolectar_ids(items: Iterable[dict[str, Any]]) -> None:
            for item in items:
                if item.get("maneja_existencias"):
                    pid = item.get("id")
                    if pid is not None:
                        producto_ids.add(int(pid))

        for grupo in data.get("grupos", []):
            _recolectar_ids(grupo.get("productos", []))
        _recolectar_ids(data.get("productos_sin_grupo", []))
        _recolectar_ids(data.get("top_ventas", []))
        _recolectar_ids(data.get("productos", []))

        saldos_map: dict[int, float] = {
            pid: ProductoSaldoListadoService._calcular_saldo(pid, int(bodega_id))
            for pid in producto_ids
        }

        def _aplicar_saldos(items: Iterable[dict[str, Any]]) -> None:
            for item in items:
                if item.get("maneja_existencias"):
                    pid = item.get("id")
                    item["saldo_bodega"] = (
                        saldos_map.get(int(pid), 0.0) if pid is not None else 0.0
                    )
                else:
                    item["saldo_bodega"] = None

        for grupo in data.get("grupos", []):
            _aplicar_saldos(grupo.get("productos", []))
        _aplicar_saldos(data.get("productos_sin_grupo", []))
        _aplicar_saldos(data.get("top_ventas", []))
        _aplicar_saldos(data.get("productos", []))

    @staticmethod
    def buscar_productos_catalogo(
        user,
        *,
        search: str,
        solo_productos_activos: bool = True,
        tipo_documento_id: int | None = None,
        bodega_id: int | None = None,
        limite: int = 50,
    ) -> dict[str, Any]:
        """
        Productos del catálogo POS que coinciden con texto o código de barras.
        """
        _ = user
        termino = (search or "").strip()
        if not termino:
            return {"productos": []}

        usar_costo = GruposProductosService._usar_costo_para_tipo_documento(
            tipo_documento_id
        )
        forzar_precio_cero = GruposProductosService._pedir_precios_cero_factura_compra(
            tipo_documento_id
        )
        exigir_usar_en_facturacion = (
            GruposProductosService._catalogo_exige_usar_en_facturacion(
                tipo_documento_id
            )
        )
        filtros = GruposProductosService._filtros_producto_catalogo(
            solo_productos_activos=solo_productos_activos,
            exigir_usar_en_facturacion=exigir_usar_en_facturacion,
        )
        from ewoa.core.utils.busqueda_texto import producto_instancia_coincide

        qs = Producto.objects.filter(**filtros).filter(
            q_busqueda_producto_texto(termino)
        )
        qs = aplicar_filtro_usar_en_facturacion_en_catalogo(
            qs,
            exigir=exigir_usar_en_facturacion,
        )
        max_filas = max(1, min(int(limite), 50))
        candidatos = list(
            qs.select_related("unidad_medida", "tarifa_iva", "tarifa_inc")
            .prefetch_related("producto_codigo_barra")
            .distinct()
            .order_by("descripcion", "codigo")[: max_filas * 8]
        )
        instancias = []
        for producto in candidatos:
            if not producto_instancia_coincide(producto, termino):
                continue
            instancias.append(producto)
            if len(instancias) >= max_filas:
                break
        ids = [p.id for p in instancias]
        if not ids:
            return {"productos": []}

        precios_por_producto, codigos_por_producto = (
            GruposProductosService._cargar_precios_y_codigos(
                ids,
                usar_costo=usar_costo and not forzar_precio_cero,
                forzar_precio_cero=forzar_precio_cero,
            )
        )
        productos_out = [
            GruposProductosService._item_producto_payload(
                p, precios_por_producto, codigos_por_producto
            )
            for p in instancias
        ]
        result = {"productos": productos_out}
        GruposProductosService._enriquecer_saldos_en_respuesta(result, bodega_id)
        return result

    @staticmethod
    def _obtener_top_ventas_producto_ids(user) -> list[int]:
        """
        Hasta 10 productos con mayor suma de cantidad vendida en ítems de documentos de
        venta (mismos criterios que informes de productos más vendidos), últimos 2 meses
        calendario (relativo a hoy), solo documentos no anulados y en edición cerrada;
        solo productos activos y usar_en_facturacion en el ítem.
        """
        tipos_ids = ProductosMasVendidosService._obtener_tipos_documento_venta()
        if not tipos_ids:
            return []

        hoy = obtener_fecha_operativa_pos(user=user)
        fecha_desde = hoy - relativedelta(months=2)
        filtros = Q(
            documento__tipo_de_documento_id__in=tipos_ids,
            documento__estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            documento__anulado=False,
            producto__activo=True,
            producto__usar_en_facturacion=True,
        ) & q_fecha_operativa_documento_rango(
            fecha_desde,
            hoy,
            field_prefix="documento__",
        )
        rows = (
            DocumentoItem.objects.filter(filtros)
            .values("producto_id")
            .annotate(cantidad_vendida=Coalesce(Sum("cantidad"), Decimal("0")))
            .order_by("-cantidad_vendida")[:_TOP_VENTAS_LIMITE]
        )
        return [r["producto_id"] for r in rows]

    @staticmethod
    def _build_top_ventas_payload(
        ordered_ids: list[int],
        precios_por_producto: dict[int, float],
        codigos_por_producto: dict[int, list[str]],
    ) -> list[dict[str, Any]]:
        if not ordered_ids:
            return []
        productos = Producto.objects.filter(
            id__in=ordered_ids,
            activo=True,
            usar_en_facturacion=True,
        ).select_related("unidad_medida", "tarifa_iva", "tarifa_inc")
        productos_map = {p.id: p for p in productos}
        out: list[dict[str, Any]] = []
        orden = 0
        for pid in ordered_ids:
            p = productos_map.get(pid)
            if not p:
                continue
            orden += 1
            base = GruposProductosService._item_producto_payload(
                p, precios_por_producto, codigos_por_producto
            )
            out.append({"orden": orden, **base})
        return out

    @staticmethod
    def _productos_por_grupo_instancias(
        grupos: list[Grupo],
        grupos_qs,
        limite_por_grupo: int | None,
        *,
        solo_productos_activos: bool = True,
        exigir_usar_en_facturacion: bool = True,
    ) -> tuple[dict[int, list[Producto]], list[int]]:
        productos_por_grupo_inst: dict[int, list[Producto]] = {g.id: [] for g in grupos}
        producto_ids_grupos: list[int] = []
        filtros_producto = GruposProductosService._filtros_producto_catalogo(
            solo_productos_activos=solo_productos_activos,
            exigir_usar_en_facturacion=exigir_usar_en_facturacion,
        )

        if limite_por_grupo is not None and limite_por_grupo > 0:
            limite = int(limite_por_grupo)
            for g in grupos:
                chunk_qs = Producto.objects.filter(
                    **filtros_producto,
                    grupo_id=g.id,
                ).order_by("descripcion", "codigo")
                chunk_qs = aplicar_filtro_usar_en_facturacion_en_catalogo(
                    chunk_qs,
                    exigir=exigir_usar_en_facturacion,
                )
                chunk = list(
                    chunk_qs.select_related(
                        "unidad_medida", "tarifa_iva", "tarifa_inc"
                    )[:limite]
                )
                productos_por_grupo_inst[g.id] = chunk
                producto_ids_grupos.extend(p.id for p in chunk)
            return productos_por_grupo_inst, producto_ids_grupos

        productos_qs = Producto.objects.filter(
            **filtros_producto,
            grupo__in=grupos_qs,
        ).order_by("grupo_id", "descripcion", "codigo")
        productos_qs = aplicar_filtro_usar_en_facturacion_en_catalogo(
            productos_qs,
            exigir=exigir_usar_en_facturacion,
        )
        productos = list(
            productos_qs.select_related(
                "grupo", "unidad_medida", "tarifa_iva", "tarifa_inc"
            )
        )
        for p in productos:
            productos_por_grupo_inst[p.grupo_id].append(p)
            producto_ids_grupos.append(p.id)
        return productos_por_grupo_inst, producto_ids_grupos

    @staticmethod
    def _productos_sin_grupo_instancias(
        *,
        solo_productos_activos: bool = True,
        exigir_usar_en_facturacion: bool = True,
    ) -> list[Producto]:
        """
        Productos sin grupo; se listan en la categoría «Todos» del POS.
        """
        filtros_producto = GruposProductosService._filtros_producto_catalogo(
            solo_productos_activos=solo_productos_activos,
            exigir_usar_en_facturacion=exigir_usar_en_facturacion,
            sin_grupo=True,
        )
        qs = Producto.objects.filter(**filtros_producto).order_by(
            "descripcion", "codigo"
        )
        qs = aplicar_filtro_usar_en_facturacion_en_catalogo(
            qs,
            exigir=exigir_usar_en_facturacion,
        )
        return list(qs.select_related("unidad_medida", "tarifa_iva", "tarifa_inc"))

    @staticmethod
    def get_grupos_con_productos(
        user,
        *,
        limite_por_grupo: int | None = None,
        solo_productos_activos: bool = True,
        tipo_documento_id: int | None = None,
        bodega_id: int | None = None,
        solo_grupos_habilitados_facturacion: bool = False,
    ) -> dict[str, Any]:
        # `user` se mantiene por consistencia con otros servicios POS.
        _ = user

        usar_costo = GruposProductosService._usar_costo_para_tipo_documento(
            tipo_documento_id
        )
        forzar_precio_cero = GruposProductosService._pedir_precios_cero_factura_compra(
            tipo_documento_id
        )
        exigir_usar_en_facturacion = (
            solo_grupos_habilitados_facturacion
            or GruposProductosService._catalogo_exige_usar_en_facturacion(
                tipo_documento_id
            )
        )

        grupos_qs = Grupo.objects.filter(activo=True).order_by("descripcion")
        if exigir_usar_en_facturacion:
            grupos_qs = grupos_qs.filter(usar_en_facturacion=True)
        grupos = list(grupos_qs)
        grupo_predeterminado = GruposProductosService._resolver_grupo_predeterminado(
            grupos
        )

        productos_sin_grupo_inst = (
            GruposProductosService._productos_sin_grupo_instancias(
                solo_productos_activos=solo_productos_activos,
                exigir_usar_en_facturacion=exigir_usar_en_facturacion,
            )
        )
        producto_ids_sin_grupo = [p.id for p in productos_sin_grupo_inst]

        if not grupos:
            top_ids_ordered = GruposProductosService._obtener_top_ventas_producto_ids(
                user
            )
            all_ids_sin_grupos = list(
                dict.fromkeys([*producto_ids_sin_grupo, *top_ids_ordered])
            )
            precios_por_producto, codigos_por_producto = (
                GruposProductosService._cargar_precios_y_codigos(
                    all_ids_sin_grupos,
                    usar_costo=usar_costo and not forzar_precio_cero,
                    forzar_precio_cero=forzar_precio_cero,
                )
                if all_ids_sin_grupos
                else ({}, {})
            )
            productos_sin_grupo_out = [
                GruposProductosService._item_producto_payload(
                    p, precios_por_producto, codigos_por_producto
                )
                for p in productos_sin_grupo_inst
            ]
            top_ventas_out = GruposProductosService._build_top_ventas_payload(
                top_ids_ordered, precios_por_producto, codigos_por_producto
            )
            result_sin_grupos = {
                "grupo_predeterminado": grupo_predeterminado,
                "grupos": [],
                "productos_sin_grupo": productos_sin_grupo_out,
                "top_ventas": top_ventas_out,
            }
            GruposProductosService._enriquecer_saldos_en_respuesta(
                result_sin_grupos, bodega_id
            )
            return result_sin_grupos

        top_ids_ordered = GruposProductosService._obtener_top_ventas_producto_ids(user)

        productos_por_grupo_inst, producto_ids_grupos = (
            GruposProductosService._productos_por_grupo_instancias(
                grupos,
                grupos_qs,
                limite_por_grupo,
                solo_productos_activos=solo_productos_activos,
                exigir_usar_en_facturacion=exigir_usar_en_facturacion,
            )
        )

        all_ids = list(
            dict.fromkeys(
                [*producto_ids_grupos, *producto_ids_sin_grupo, *top_ids_ordered]
            )
        )
        precios_por_producto, codigos_por_producto = (
            GruposProductosService._cargar_precios_y_codigos(
                all_ids,
                usar_costo=usar_costo and not forzar_precio_cero,
                forzar_precio_cero=forzar_precio_cero,
            )
        )

        productos_por_grupo: dict[int, list[dict[str, Any]]] = {
            g.id: [
                GruposProductosService._item_producto_payload(
                    p, precios_por_producto, codigos_por_producto
                )
                for p in productos_por_grupo_inst[g.id]
            ]
            for g in grupos
        }

        grupos_out = [
            {
                "id": g.id,
                "descripcion": g.descripcion,
                "productos": productos_por_grupo.get(g.id, []),
            }
            for g in grupos
        ]

        productos_sin_grupo_out = [
            GruposProductosService._item_producto_payload(
                p, precios_por_producto, codigos_por_producto
            )
            for p in productos_sin_grupo_inst
        ]

        top_ventas_out = GruposProductosService._build_top_ventas_payload(
            top_ids_ordered, precios_por_producto, codigos_por_producto
        )

        result = {
            "grupo_predeterminado": grupo_predeterminado,
            "grupos": grupos_out,
            "productos_sin_grupo": productos_sin_grupo_out,
            "top_ventas": top_ventas_out,
        }
        GruposProductosService._enriquecer_saldos_en_respuesta(result, bodega_id)
        return result
