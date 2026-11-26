"""
Informe analítico KDS: tiempos de preparación por orden y por ítem.

Filtra por fechas (Coalesce(fecha_cierre, fecha) del documento), secciones KDS
(vía ``PosKdsGrupoSeccion``), estado del pedido KDS y opcionalmente productos.
"""

from __future__ import annotations
from django.utils.translation import gettext as _

import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from io import BytesIO
from typing import Any, Dict, List, Optional, Sequence, Tuple

from django.db.models import DateField
from django.db.models.functions import Coalesce
from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils import timezone
from weasyprint import HTML

from ewoa.inventory.models.documentos import KdsEstadoItemsDocumentoChoices
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.pos.models.kds import (
    EstadoPreparacionChoices,
    PosKdsGrupoSeccion,
    PosKdsItemInfo,
    PosKdsSeccion,
)
from ewoa.utils.date_utils import validar_rango_fechas
from ewoa.utils.formatters import formato_colombiano

logger = logging.getLogger(__name__)


def _marca_lista(row: dict) -> Optional[datetime]:
    hl = row.get("hora_lista")
    fp = row.get("fin_preparacion")
    return hl or fp


@dataclass
class InformeKdsParams:
    fecha_inicial: str
    fecha_final: str
    kds_secciones: List[int]
    estados_orden: Optional[List[int]] = None
    producto_ids: Optional[List[int]] = None


class InformeKdsTiemposService:
    """Genera JSON del informe (bloque resumen órdenes + bloque por producto agrupado)."""

    @staticmethod
    def _grupos_para_secciones(seccion_ids: Sequence[int]) -> List[int]:
        return list(
            PosKdsGrupoSeccion.objects.filter(seccion_id__in=seccion_ids).values_list(
                "grupo_id", flat=True
            )
        )

    @classmethod
    def construir_queryset_base(
        cls,
        fecha_ini: date,
        fecha_fin: date,
        grupo_ids: Sequence[int],
        estados_orden: Optional[List[int]],
        producto_ids: Optional[List[int]],
    ):
        if not grupo_ids:
            return PosKdsItemInfo.objects.none()

        qs = (
            PosKdsItemInfo.objects.filter(
                documento_item__documento__anulado=False,
                documento_item__documento__documento_kds__isnull=False,
                documento_item__producto__grupo_id__in=grupo_ids,
            )
            .annotate(
                fecha_ref=Coalesce(
                    "documento_item__documento__fecha_cierre",
                    "documento_item__documento__fecha",
                    output_field=DateField(),
                )
            )
            .filter(
                fecha_ref__gte=fecha_ini,
                fecha_ref__lte=fecha_fin,
            )
        )

        if estados_orden:
            qs = qs.filter(
                documento_item__documento__documento_kds__kds_estado_items__in=estados_orden
            )
        else:
            qs = qs.filter(
                documento_item__documento__documento_kds__kds_pedido_completado=True
            )

        if producto_ids:
            qs = qs.filter(documento_item__producto_id__in=producto_ids)

        return qs

    @classmethod
    def generar_informe(cls, params: InformeKdsParams) -> Dict[str, Any]:
        fecha_ini, fecha_fin = validar_rango_fechas(
            params.fecha_inicial, params.fecha_final
        )

        if not params.kds_secciones:
            raise ValueError(
                _("Debe indicar al menos una sección KDS (kds_secciones).")
            )

        grupo_ids = cls._grupos_para_secciones(params.kds_secciones)
        if not grupo_ids:
            raise ValueError(
                "Las secciones indicadas no tienen grupos de producto asociados."
            )

        qs = cls.construir_queryset_base(
            fecha_ini,
            fecha_fin,
            grupo_ids,
            params.estados_orden,
            params.producto_ids,
        )

        base_rows_qs = qs.values(
            "id",
            "created_at",
            "hora_lista",
            "fin_preparacion",
            "estado_preparacion",
            "documento_item__documento_id",
            "documento_item__producto_id",
            "documento_item__producto__descripcion",
            "documento_item__producto__grupo_id",
            "documento_item__producto__grupo__descripcion",
        )

        ingreso_por_doc: Dict[int, datetime] = {}
        ultima_marca_por_doc: Dict[int, datetime] = {}
        preparados: List[Dict[str, Any]] = []
        for r in base_rows_qs.iterator():
            did = r["documento_item__documento_id"]
            c = r["created_at"]
            if did not in ingreso_por_doc or c < ingreso_por_doc[did]:
                ingreso_por_doc[did] = c

            if r["estado_preparacion"] != EstadoPreparacionChoices.PREPARADO:
                continue
            marca = _marca_lista(r)
            if marca is None:
                continue
            preparados.append(r)
            if did not in ultima_marca_por_doc or marca > ultima_marca_por_doc[did]:
                ultima_marca_por_doc[did] = marca

        tiempos_orden: List[float] = []
        for did, ultimo in ultima_marca_por_doc.items():
            ingreso = ingreso_por_doc.get(did)
            if not ingreso:
                continue
            sec = (ultimo - ingreso).total_seconds()
            if sec >= 0:
                tiempos_orden.append(float(sec))

        resumen_ordenes = {
            "total_ordenes": len(tiempos_orden),
            "tiempo_promedio_segundos": (
                round(sum(tiempos_orden) / len(tiempos_orden), 2)
                if tiempos_orden
                else 0.0
            ),
            "tiempo_minimo_segundos": (
                round(min(tiempos_orden), 2) if tiempos_orden else None
            ),
            "tiempo_maximo_segundos": (
                round(max(tiempos_orden), 2) if tiempos_orden else None
            ),
        }

        duraciones_por_producto: Dict[int, List[float]] = defaultdict(list)
        meta_producto: Dict[int, Tuple[str, int, str]] = {}
        for r in preparados:
            pid = r["documento_item__producto_id"]
            did = r["documento_item__documento_id"]
            ingreso = ingreso_por_doc.get(did)
            marca = _marca_lista(r)
            if not ingreso or not marca:
                continue
            sec = (marca - ingreso).total_seconds()
            if sec < 0:
                continue
            duraciones_por_producto[pid].append(float(sec))
            if pid not in meta_producto:
                meta_producto[pid] = (
                    r["documento_item__producto__descripcion"] or "",
                    r["documento_item__producto__grupo_id"],
                    r["documento_item__producto__grupo__descripcion"] or "",
                )

        filas_producto: List[Dict[str, Any]] = []
        for pid, durs in duraciones_por_producto.items():
            desc, gid, gdesc = meta_producto[pid]
            n = len(durs)
            suma_durs = sum(durs)
            prom = suma_durs / n if n else 0.0
            mn = min(durs)
            mx = max(durs)
            filas_producto.append(
                {
                    "producto_id": pid,
                    "descripcion": desc,
                    "grupo_id": gid,
                    "grupo_descripcion": gdesc,
                    "veces_preparado": n,
                    "tiempo_promedio_segundos": round(prom, 2),
                    "tiempo_minimo_segundos": round(mn, 2),
                    "tiempo_maximo_segundos": round(mx, 2),
                    # Campos internos sin redondeo para cálculos agregados exactos.
                    "_suma_duraciones": suma_durs,
                    "_min_duracion": mn,
                    "_max_duracion": mx,
                }
            )

        filas_producto.sort(
            key=lambda x: (
                x["grupo_descripcion"] or "",
                x["descripcion"] or "",
            )
        )

        por_grupo: Dict[int, Dict[str, Any]] = {}
        for row in filas_producto:
            gid = row["grupo_id"]
            if gid not in por_grupo:
                por_grupo[gid] = {
                    "grupo_id": gid,
                    "grupo_descripcion": row["grupo_descripcion"],
                    "productos": [],
                    "totales_grupo": {},
                }
            por_grupo[gid]["productos"].append(row)

        totales_generales: Dict[str, Any] = {}

        for g in por_grupo.values():
            prods = g["productos"]
            mins = [p["_min_duracion"] for p in prods]
            maxs = [p["_max_duracion"] for p in prods]

            if len(prods) > 1:
                # Destacar fila según el menor/mayor tiempo de preparación (columnas Mínimo / Máximo),
                # no según el promedio del producto.
                mins_grupo = [p["tiempo_minimo_segundos"] for p in prods]
                maxs_grupo = [p["tiempo_maximo_segundos"] for p in prods]
                min_del_grupo = min(mins_grupo)
                max_del_grupo = max(maxs_grupo)
                for p in prods:
                    p["destacado_min"] = p["tiempo_minimo_segundos"] == min_del_grupo
                    p["destacado_max"] = p["tiempo_maximo_segundos"] == max_del_grupo
            else:
                for p in prods:
                    p["destacado_min"] = False
                    p["destacado_max"] = False

            total_veces = sum(p["veces_preparado"] for p in prods)
            suma_duraciones = sum(p["_suma_duraciones"] for p in prods)
            g["totales_grupo"] = {
                "total_veces_preparado": total_veces,
                "tiempo_promedio_segundos": (
                    round(suma_duraciones / total_veces, 2) if total_veces else 0.0
                ),
                "tiempo_minimo_segundos": round(min(mins), 2) if mins else None,
                "tiempo_maximo_segundos": round(max(maxs), 2) if maxs else None,
            }

        tv_all = sum(p["veces_preparado"] for p in filas_producto)
        suma_duraciones_all = sum(p["_suma_duraciones"] for p in filas_producto)
        mins_all = [p["_min_duracion"] for p in filas_producto]
        maxs_all = [p["_max_duracion"] for p in filas_producto]
        totales_generales = {
            "total_veces_preparado": tv_all,
            "tiempo_promedio_segundos": (
                round(suma_duraciones_all / tv_all, 2) if tv_all else 0.0
            ),
            "tiempo_minimo_segundos": round(min(mins_all), 2) if mins_all else None,
            "tiempo_maximo_segundos": round(max(maxs_all), 2) if maxs_all else None,
        }

        bloque_grupos = sorted(
            por_grupo.values(),
            key=lambda x: (x["grupo_descripcion"] or "", x["grupo_id"]),
        )
        # No exponer campos internos de cálculo en el payload público.
        for g in bloque_grupos:
            for p in g["productos"]:
                p.pop("_suma_duraciones", None)
                p.pop("_min_duracion", None)
                p.pop("_max_duracion", None)

        logger.info(
            "Informe KDS tiempos: ordenes=%s productos_distintos=%s grupos=%s",
            resumen_ordenes["total_ordenes"],
            len(filas_producto),
            len(bloque_grupos),
        )

        return {
            "filtros": {
                "fecha_inicial": fecha_ini.isoformat(),
                "fecha_final": fecha_fin.isoformat(),
                "kds_secciones": list(params.kds_secciones),
                "estados_orden": params.estados_orden,
                "estado_documento_default_completada": params.estados_orden is None,
                "producto_ids": params.producto_ids,
            },
            "resumen_ordenes": resumen_ordenes,
            "por_grupo": bloque_grupos,
            "totales_generales": totales_generales,
        }

    @staticmethod
    def _fmt_segundos(val: Optional[float], decimales: int = 2) -> str:
        if val is None:
            return "—"
        minutos = val / 60
        return f"{formato_colombiano(minutos, decimales)} min"

    @staticmethod
    def _fmt_secciones_kds(seccion_ids: Sequence[int]) -> str:
        if not seccion_ids:
            return "—"

        descripciones = dict(
            PosKdsSeccion.objects.filter(id__in=seccion_ids).values_list(
                "id", "descripcion"
            )
        )
        nombres = [descripciones.get(sid, str(sid)) for sid in seccion_ids]
        return ", ".join(nombres)

    @classmethod
    def _contexto_pdf_desde_datos(
        cls, params: InformeKdsParams, data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Adapta el JSON del informe a cadenas legibles para la plantilla PDF."""
        fecha_desde, fecha_hasta = validar_rango_fechas(
            params.fecha_inicial, params.fecha_final
        )
        filtros = data["filtros"]
        secciones_txt = cls._fmt_secciones_kds(filtros.get("kds_secciones") or [])
        estados = filtros.get("estados_orden")
        estados_nombre = {
            int(value): str(label)
            for value, label in KdsEstadoItemsDocumentoChoices.choices
        }
        if estados:
            estados_txt = ", ".join(estados_nombre.get(x, str(x)) for x in estados)
        else:
            estados_txt = "— (solo órdenes completadas)"
        prod_ids = filtros.get("producto_ids")
        if prod_ids:
            from ewoa.inventory.models.productos import Producto

            nombres_prod = dict(
                Producto.objects.filter(id__in=prod_ids).values_list(
                    "id", "descripcion"
                )
            )
            productos_txt = ", ".join(
                nombres_prod.get(pid, str(pid)) for pid in prod_ids
            )
        else:
            productos_txt = "Todos los productos disponibles"

        ro = data["resumen_ordenes"]
        resumen_pdf = {
            "total_ordenes": formato_colombiano(ro["total_ordenes"], 0),
            "tiempo_promedio": cls._fmt_segundos(ro["tiempo_promedio_segundos"]),
            "tiempo_minimo": cls._fmt_segundos(ro["tiempo_minimo_segundos"]),
            "tiempo_maximo": cls._fmt_segundos(ro["tiempo_maximo_segundos"]),
        }

        tg = data["totales_generales"]
        totales_pdf = {
            "total_veces": formato_colombiano(tg["total_veces_preparado"], 0),
            "promedio": cls._fmt_segundos(tg["tiempo_promedio_segundos"]),
            "minimo": cls._fmt_segundos(tg["tiempo_minimo_segundos"]),
            "maximo": cls._fmt_segundos(tg["tiempo_maximo_segundos"]),
        }

        grupos_pdf: List[Dict[str, Any]] = []
        for g in data["por_grupo"]:
            prods_pdf = []
            for p in g["productos"]:
                prods_pdf.append(
                    {
                        "descripcion": p["descripcion"],
                        "veces": formato_colombiano(p["veces_preparado"], 0),
                        "promedio": cls._fmt_segundos(p["tiempo_promedio_segundos"]),
                        "minimo": cls._fmt_segundos(p["tiempo_minimo_segundos"]),
                        "maximo": cls._fmt_segundos(p["tiempo_maximo_segundos"]),
                        "destacado_min": p.get("destacado_min"),
                        "destacado_max": p.get("destacado_max"),
                    }
                )
            tgr = g["totales_grupo"]
            grupos_pdf.append(
                {
                    "grupo_descripcion": g.get("grupo_descripcion") or "—",
                    "productos": prods_pdf,
                    "totales": {
                        "veces": formato_colombiano(tgr["total_veces_preparado"], 0),
                        "promedio": cls._fmt_segundos(tgr["tiempo_promedio_segundos"]),
                        "minimo": cls._fmt_segundos(tgr["tiempo_minimo_segundos"]),
                        "maximo": cls._fmt_segundos(tgr["tiempo_maximo_segundos"]),
                    },
                }
            )

        return {
            "fecha_desde": fecha_desde,
            "fecha_hasta": fecha_hasta,
            "filtros_pdf": {
                "kds_secciones": secciones_txt,
                "estados_orden": estados_txt,
                "productos": productos_txt,
            },
            "resumen_pdf": resumen_pdf,
            "grupos_pdf": grupos_pdf,
            "totales_pdf": totales_pdf,
        }

    @classmethod
    def exportar_pdf(cls, request, params: InformeKdsParams) -> FileResponse:
        """
        Genera el PDF del informe KDS (misma lógica de datos que ``generar_informe``).
        """
        data = cls.generar_informe(params)
        pdf_ctx = cls._contexto_pdf_desde_datos(params, data)

        context = {
            "empresa": DocumentoImpresionService.get_datos_empresa(request),
            "logo_base64": DocumentoImpresionService.get_logo(request),
            "fecha_generacion": timezone.localtime(timezone.now()),
            **pdf_ctx,
        }

        html_content = render_to_string(
            "pdf_templates/informe_kds_tiempos.html", context
        )
        pdf_bytes = HTML(string=html_content).write_pdf()
        if not pdf_bytes:
            raise ValueError(_("El PDF generado está vacío."))

        nombre = (
            f"informe_kds_tiempos_{pdf_ctx['fecha_desde']:%Y%m%d}_"
            f"{pdf_ctx['fecha_hasta']:%Y%m%d}.pdf"
        )
        logger.info("PDF informe KDS tiempos generado: %s", nombre)

        response = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{nombre}"'
        return response
