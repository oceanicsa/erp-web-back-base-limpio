"""Agregaciones y estadísticas de solo lectura para análisis MCP."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from django.db import router
from django.db.models import (
    Avg,
    Case,
    CharField,
    Count,
    Exists,
    OuterRef,
    Sum,
    Value,
    When,
)
from django.db.models.functions import TruncMonth
from django.utils import timezone

from ewoa.common.models.tercero import Tercero
from ewoa.common.models.vendedor import Vendedores
from ewoa.inventory.models.documentos import DocumentoItem
from ewoa.mcp.selectors import cartera as selector_cxc
from ewoa.mcp.selectors import cxp as selector_cxp
from ewoa.mcp.selectors import documentos as selector_documentos
from ewoa.mcp.selectors import productos as selector_productos
from ewoa.mcp.selectors import terceros as selector_terceros
from ewoa.mcp.utils.db_schema import campos_disponibles

_AGRUPACIONES_DOCUMENTO = frozenset(
    {"mes", "tercero", "vendedor", "forma_pago", "producto"}
)
_AGRUPACIONES_CARTERA = frozenset({"tercero", "antiguedad", "vendedor"})
_AGRUPACIONES_TERCEROS = frozenset({"ciudad", "vendedor", "tipo"})


def analizar_documentos(
    *,
    clase: str,
    fecha_desde: date,
    fecha_hasta: date,
    agrupar_por: str,
    limite: int = 50,
    comparar_periodos: bool = False,
) -> dict[str, Any]:
    if agrupar_por not in _AGRUPACIONES_DOCUMENTO:
        raise ValueError(
            f"agrupar_por debe ser uno de: {', '.join(sorted(_AGRUPACIONES_DOCUMENTO))}."
        )

    inicio, fin = fecha_desde, fecha_hasta
    base = selector_documentos.consultar_facturas(
        clase=clase,
        fecha_desde=inicio,
        fecha_hasta=fin,
    )

    if agrupar_por == "producto":
        resultado = _analizar_por_producto(base, inicio, fin, clase, limite)
        if comparar_periodos:
            resultado["comparacion"] = _comparar_periodo_anterior(
                clase=clase,
                fecha_desde=inicio,
                fecha_hasta=fin,
            )
        return resultado

    mapeo = {
        "mes": ("fecha", TruncMonth("fecha")),
        "tercero": ("tercero_id", "tercero__descripcion"),
        "vendedor": ("vendedor_id", "vendedor__nombre"),
        "forma_pago": ("forma_de_pago_id", "forma_de_pago__descripcion"),
    }
    id_campo, etiqueta_campo = mapeo[agrupar_por]
    annotate_kw: dict[str, Any] = {
        "cantidad": Count("id"),
        "total": Sum("tot_gran_total"),
        "promedio": Avg("tot_gran_total"),
    }

    if agrupar_por == "mes":
        filas = (
            base.annotate(periodo=TruncMonth("fecha"))
            .values("periodo")
            .annotate(**annotate_kw)
            .order_by("periodo")[:limite]
        )
        grupos = [
            {
                "etiqueta": (
                    fila["periodo"].strftime("%Y-%m")
                    if fila["periodo"]
                    else "Sin fecha"
                ),
                "cantidad_documentos": fila["cantidad"],
                "total": float(fila["total"] or 0),
                "promedio": float(fila["promedio"] or 0),
            }
            for fila in filas
        ]
    else:
        filas = (
            base.values(id_campo, etiqueta_campo)
            .annotate(**annotate_kw)
            .order_by("-total")[:limite]
        )
        grupos = [
            {
                "id": fila[id_campo],
                "etiqueta": fila.get(etiqueta_campo) or "(Sin clasificar)",
                "cantidad_documentos": fila["cantidad"],
                "total": float(fila["total"] or 0),
                "promedio": float(fila["promedio"] or 0),
            }
            for fila in filas
        ]

    resultado = {
        "clase": clase,
        "fecha_desde": inicio.isoformat(),
        "fecha_hasta": fin.isoformat(),
        "agrupar_por": agrupar_por,
        "grupos": grupos,
        "total_grupos": len(grupos),
    }

    if comparar_periodos:
        resultado["comparacion"] = _comparar_periodo_anterior(
            clase=clase,
            fecha_desde=inicio,
            fecha_hasta=fin,
        )

    return resultado


def _comparar_periodo_anterior(
    *,
    clase: str,
    fecha_desde: date,
    fecha_hasta: date,
) -> dict[str, Any]:
    dias = (fecha_hasta - fecha_desde).days + 1
    fin_anterior = fecha_desde - timedelta(days=1)
    inicio_anterior = fin_anterior - timedelta(days=dias - 1)

    actual = selector_documentos.consultar_facturas(
        clase=clase,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
    )
    anterior = selector_documentos.consultar_facturas(
        clase=clase,
        fecha_desde=inicio_anterior,
        fecha_hasta=fin_anterior,
    )

    tot_actual = selector_documentos.totales_facturas(actual)
    tot_anterior = selector_documentos.totales_facturas(anterior)

    variacion = 0.0
    if tot_anterior["sum_total"]:
        variacion = (
            (tot_actual["sum_total"] - tot_anterior["sum_total"])
            / tot_anterior["sum_total"]
            * 100
        )

    return {
        "periodo_anterior_desde": inicio_anterior.isoformat(),
        "periodo_anterior_hasta": fin_anterior.isoformat(),
        "actual": tot_actual,
        "anterior": tot_anterior,
        "variacion_porcentaje_total": round(variacion, 2),
    }


def _analizar_por_producto(
    base,
    inicio: date,
    fin: date,
    clase: str,
    limite: int,
) -> dict[str, Any]:
    db_alias = router.db_for_read(DocumentoItem)
    documento_ids = base.values_list("id", flat=True)
    filas = (
        DocumentoItem.objects.using(db_alias)
        .filter(documento_id__in=documento_ids)
        .values("producto_id", "producto__descripcion", "producto__codigo")
        .annotate(
            cantidad_unidades=Sum("cantidad"),
            total_valor=Sum("precio_total"),
            cantidad_documentos=Count("documento_id", distinct=True),
        )
        .order_by("-total_valor")[:limite]
    )
    grupos = [
        {
            "id": fila["producto_id"],
            "etiqueta": fila["producto__descripcion"],
            "codigo": fila["producto__codigo"],
            "cantidad_documentos": fila["cantidad_documentos"],
            "cantidad_unidades": float(fila["cantidad_unidades"] or 0),
            "total": float(fila["total_valor"] or 0),
        }
        for fila in filas
    ]
    return {
        "clase": clase,
        "fecha_desde": inicio.isoformat(),
        "fecha_hasta": fin.isoformat(),
        "agrupar_por": "producto",
        "grupos": grupos,
        "total_grupos": len(grupos),
    }


def analizar_productos(
    *,
    agrupar_por: str,
    solo_activos: bool = True,
    limite: int = 50,
    sin_movimiento_desde: date | None = None,
    sin_movimiento_hasta: date | None = None,
) -> dict[str, Any]:
    if agrupar_por == "sin_movimiento":
        if not sin_movimiento_desde or not sin_movimiento_hasta:
            raise ValueError(
                "Para agrupar_por=sin_movimiento indique sin_movimiento_desde y "
                "sin_movimiento_hasta."
            )
        return _productos_sin_movimiento(
            fecha_desde=sin_movimiento_desde,
            fecha_hasta=sin_movimiento_hasta,
            solo_activos=solo_activos,
            limite=limite,
        )

    grupos_completos = selector_productos.agrupar_catalogo(
        agrupar_por=agrupar_por,
        solo_activos=solo_activos,
    )
    total = sum(g["cantidad"] for g in grupos_completos)
    grupos = grupos_completos[:limite]
    return {
        "agrupar_por": agrupar_por,
        "solo_activos": solo_activos,
        "grupos": grupos,
        "total_productos": total,
    }


def _productos_sin_movimiento(
    *,
    fecha_desde: date,
    fecha_hasta: date,
    solo_activos: bool,
    limite: int,
) -> dict[str, Any]:
    base = selector_productos.buscar("", solo_activos=solo_activos)
    docs = selector_documentos.consultar_facturas(
        clase="venta",
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
    )
    db_alias = router.db_for_read(DocumentoItem)
    items_en_periodo = DocumentoItem.objects.using(db_alias).filter(
        documento_id__in=docs.values("id"),
        producto_id=OuterRef("pk"),
    )
    sin_mov_qs = base.annotate(tiene_movimiento=Exists(items_en_periodo)).filter(
        tiene_movimiento=False
    )
    total_sin = sin_mov_qs.count()
    sin_mov = sin_mov_qs.order_by("descripcion")[:limite]
    productos = [
        selector_productos.serializar_producto(p, db_alias=base.db) for p in sin_mov
    ]

    return {
        "agrupar_por": "sin_movimiento",
        "fecha_desde": fecha_desde.isoformat(),
        "fecha_hasta": fecha_hasta.isoformat(),
        "total_sin_movimiento": total_sin,
        "productos": productos,
        "mostrados": len(productos),
    }


def analizar_cartera(
    *,
    tipo: str,
    agrupar_por: str,
    saldo_minimo: Decimal = Decimal("0"),
    limite: int = 50,
) -> dict[str, Any]:
    if tipo not in {"cxc", "cxp"}:
        raise ValueError("tipo debe ser cxc o cxp.")
    if agrupar_por not in _AGRUPACIONES_CARTERA:
        raise ValueError(
            f"agrupar_por debe ser uno de: {', '.join(sorted(_AGRUPACIONES_CARTERA))}."
        )

    if agrupar_por == "tercero":
        selector = selector_cxc if tipo == "cxc" else selector_cxp
        filas = selector.terceros_con_saldo(
            saldo_minimo=saldo_minimo,
            offset=0,
            limite=limite,
        )
        total = float(selector.saldo_pendiente_total(saldo_minimo=saldo_minimo))

        grupos = [
            {
                "tercero_id": fila["tercero_id"],
                "etiqueta": fila["razon_social"],
                "identificacion": fila["identificacion"],
                "saldo_total": float(fila["saldo_total"]),
            }
            for fila in filas
        ]
        return {
            "tipo": tipo,
            "agrupar_por": agrupar_por,
            "grupos": grupos,
            "saldo_consolidado": total,
            "fecha_corte": timezone.localdate().isoformat(),
            "nota_saldo": "Saldo actual del sistema, no snapshot histórico.",
        }

    if agrupar_por == "vendedor":
        return _analizar_cartera_por_vendedor(
            tipo=tipo, saldo_minimo=saldo_minimo, limite=limite
        )

    return _analizar_antiguedad(tipo=tipo, saldo_minimo=saldo_minimo)


def _analizar_antiguedad(*, tipo: str, saldo_minimo: Decimal) -> dict[str, Any]:
    hoy = timezone.localdate()

    if tipo == "cxc":
        consulta = selector_cxc.documentos_pendientes(saldo_minimo=saldo_minimo)
        modelo = consulta.model
    else:
        consulta = selector_cxp.documentos_pendientes(saldo_minimo=saldo_minimo)
        modelo = consulta.model

    db_alias = router.db_for_read(modelo)
    if "fecha_vencimiento" not in campos_disponibles(
        db_alias, modelo._meta.db_table, ("fecha_vencimiento",)
    ):
        return {
            "tipo": tipo,
            "agrupar_por": "antiguedad",
            "grupos": [],
            "saldo_consolidado": 0.0,
            "fecha_corte": hoy.isoformat(),
            "nota": "La base de datos no expone fecha de vencimiento para este tenant.",
        }

    buckets: dict[str, dict[str, Any]] = {
        "Corriente (no vencido)": {
            "cantidad_documentos": 0,
            "saldo_total": Decimal("0"),
        },
        "1 a 30 días": {"cantidad_documentos": 0, "saldo_total": Decimal("0")},
        "31 a 60 días": {"cantidad_documentos": 0, "saldo_total": Decimal("0")},
        "61 a 90 días": {"cantidad_documentos": 0, "saldo_total": Decimal("0")},
        "Más de 90 días": {"cantidad_documentos": 0, "saldo_total": Decimal("0")},
    }

    d30 = hoy - timedelta(days=30)
    d60 = hoy - timedelta(days=60)
    d90 = hoy - timedelta(days=90)

    agregados = (
        consulta.annotate(
            bucket=Case(
                When(fecha_vencimiento__gte=hoy, then=Value("Corriente (no vencido)")),
                When(fecha_vencimiento__gte=d30, then=Value("1 a 30 días")),
                When(fecha_vencimiento__gte=d60, then=Value("31 a 60 días")),
                When(fecha_vencimiento__gte=d90, then=Value("61 a 90 días")),
                default=Value("Más de 90 días"),
                output_field=CharField(),
            )
        )
        .values("bucket")
        .annotate(
            cantidad_documentos=Count("id"),
            saldo_total=Sum("saldo"),
        )
    )

    for fila in agregados:
        etiqueta = fila["bucket"]
        if etiqueta not in buckets:
            continue
        buckets[etiqueta]["cantidad_documentos"] = fila["cantidad_documentos"]
        buckets[etiqueta]["saldo_total"] = fila["saldo_total"] or Decimal("0")

    grupos = [
        {
            "etiqueta": etiqueta,
            "cantidad_documentos": datos["cantidad_documentos"],
            "saldo_total": float(datos["saldo_total"]),
        }
        for etiqueta, datos in buckets.items()
    ]
    selector = selector_cxc if tipo == "cxc" else selector_cxp
    total = float(selector.saldo_pendiente_total(saldo_minimo=saldo_minimo))
    return {
        "tipo": tipo,
        "agrupar_por": "antiguedad",
        "grupos": grupos,
        "saldo_consolidado": total,
        "fecha_corte": hoy.isoformat(),
    }


def _analizar_cartera_por_vendedor(
    *,
    tipo: str,
    saldo_minimo: Decimal,
    limite: int,
) -> dict[str, Any]:
    if tipo != "cxc":
        return {
            "tipo": tipo,
            "agrupar_por": "vendedor",
            "grupos": [],
            "saldo_consolidado": 0.0,
            "nota": "Agrupación por vendedor solo disponible para cartera CxC.",
        }

    consulta = selector_cxc.documentos_pendientes(saldo_minimo=saldo_minimo)
    db_alias = router.db_for_read(Tercero)
    if "vendedor_id" not in campos_disponibles(
        db_alias,
        Tercero._meta.db_table,
        ("vendedor_id",),
    ):
        return {
            "tipo": tipo,
            "agrupar_por": "vendedor",
            "grupos": [],
            "saldo_consolidado": 0.0,
            "nota": "Este tenant no expone vendedor en terceros.",
        }

    filas = (
        consulta.values(
            "documento__tercero__vendedor_id",
            "documento__tercero__vendedor__nombre",
        )
        .annotate(saldo_total=Sum("saldo"), cantidad_documentos=Count("id"))
        .order_by("-saldo_total")[:limite]
    )
    grupos = [
        {
            "vendedor_id": fila["documento__tercero__vendedor_id"],
            "etiqueta": fila.get("documento__tercero__vendedor__nombre")
            or "(Sin vendedor)",
            "saldo_total": float(fila["saldo_total"] or 0),
            "cantidad_documentos": fila["cantidad_documentos"],
        }
        for fila in filas
    ]
    total = float(selector_cxc.saldo_pendiente_total(saldo_minimo=saldo_minimo))
    return {
        "tipo": tipo,
        "agrupar_por": "vendedor",
        "grupos": grupos,
        "saldo_consolidado": total,
        "fecha_corte": timezone.localdate().isoformat(),
    }


def analizar_terceros(
    *,
    agrupar_por: str,
    limite: int = 50,
) -> dict[str, Any]:
    if agrupar_por not in _AGRUPACIONES_TERCEROS:
        raise ValueError(
            f"agrupar_por debe ser uno de: {', '.join(sorted(_AGRUPACIONES_TERCEROS))}."
        )

    base = selector_terceros.listar_todos()
    alias = base.db

    if agrupar_por == "tipo":
        cols = campos_disponibles(
            alias, Tercero._meta.db_table, ("es_cliente", "es_proveedor")
        )
        grupos: list[dict[str, Any]] = []
        if "es_cliente" in cols:
            grupos.append(
                {
                    "etiqueta": "Clientes",
                    "cantidad": base.filter(es_cliente=True).count(),
                }
            )
        if "es_proveedor" in cols:
            grupos.append(
                {
                    "etiqueta": "Proveedores",
                    "cantidad": base.filter(es_proveedor=True).count(),
                }
            )
        return {
            "agrupar_por": agrupar_por,
            "grupos": grupos[:limite],
            "total_terceros": base.count(),
        }

    campo_id, campo_etiqueta = {
        "ciudad": ("ciudad_id", "ciudad__descripcion"),
        "vendedor": ("vendedor_id", "vendedor__nombre"),
    }[agrupar_por]

    filas = (
        base.values(campo_id, campo_etiqueta)
        .annotate(cantidad=Count("id"))
        .order_by("-cantidad")[:limite]
    )
    grupos = [
        {
            "id": fila[campo_id],
            "etiqueta": fila.get(campo_etiqueta) or "(Sin clasificar)",
            "cantidad": fila["cantidad"],
        }
        for fila in filas
    ]
    return {
        "agrupar_por": agrupar_por,
        "grupos": grupos,
        "total_terceros": base.count(),
    }


def analizar_vendedores(
    *,
    fecha_desde: date,
    fecha_hasta: date,
    limite: int = 50,
) -> dict[str, Any]:
    ventas = selector_documentos.consultar_facturas(
        clase="venta",
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
    )
    db_alias = router.db_for_read(Vendedores)
    cols = campos_disponibles(
        db_alias, Vendedores._meta.db_table, ("porcentaje_comision",)
    )

    filas = (
        ventas.values(
            "vendedor_id", "vendedor__nombre", "vendedor__porcentaje_comision"
        )
        .annotate(
            cantidad_documentos=Count("id"),
            total=Sum("tot_gran_total"),
        )
        .order_by("-total")[:limite]
    )

    vendedor_ids = [fila["vendedor_id"] for fila in filas if fila["vendedor_id"]]
    clientes_por_vendedor: dict[int, int] = {}
    if vendedor_ids:
        clientes_por_vendedor = dict(
            Tercero.objects.filter(vendedor_id__in=vendedor_ids, es_cliente=True)
            .values("vendedor_id")
            .annotate(cantidad=Count("id"))
            .values_list("vendedor_id", "cantidad")
        )

    grupos = []
    for fila in filas:
        total = float(fila["total"] or 0)
        comision_pct = float(fila.get("vendedor__porcentaje_comision") or 0)
        clientes = clientes_por_vendedor.get(fila["vendedor_id"] or 0, 0)

        grupo: dict[str, Any] = {
            "vendedor_id": fila["vendedor_id"],
            "etiqueta": fila.get("vendedor__nombre") or "(Sin vendedor)",
            "cantidad_documentos": fila["cantidad_documentos"],
            "total_ventas": total,
            "clientes_asignados": clientes,
        }
        if "porcentaje_comision" in cols:
            grupo["comision_estimada"] = round(total * comision_pct / 100, 2)
            grupo["porcentaje_comision"] = comision_pct
        grupos.append(grupo)

    return {
        "fecha_desde": fecha_desde.isoformat(),
        "fecha_hasta": fecha_hasta.isoformat(),
        "grupos": grupos,
        "total_vendedores": len(grupos),
    }


def analizar_formas_pago(
    *,
    clase: str,
    fecha_desde: date,
    fecha_hasta: date,
    limite: int = 50,
) -> dict[str, Any]:
    if clase not in {"venta", "compra"}:
        raise ValueError("clase debe ser venta o compra.")

    base = selector_documentos.consultar_facturas(
        clase=clase,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
    )
    totales = selector_documentos.totales_facturas(base)
    total_general = totales["sum_total"] or 0

    filas = (
        base.values("forma_de_pago_id", "forma_de_pago__descripcion")
        .annotate(
            cantidad_documentos=Count("id"),
            total=Sum("tot_gran_total"),
        )
        .order_by("-total")[:limite]
    )

    grupos = []
    for fila in filas:
        total = float(fila["total"] or 0)
        participacion = (total / total_general * 100) if total_general else 0.0
        grupos.append(
            {
                "forma_pago_id": fila["forma_de_pago_id"],
                "etiqueta": fila.get("forma_de_pago__descripcion")
                or "(Sin forma de pago)",
                "cantidad_documentos": fila["cantidad_documentos"],
                "total": total,
                "participacion_porcentaje": round(participacion, 2),
            }
        )

    return {
        "clase": clase,
        "fecha_desde": fecha_desde.isoformat(),
        "fecha_hasta": fecha_hasta.isoformat(),
        "total_general": total_general,
        "grupos": grupos,
    }
