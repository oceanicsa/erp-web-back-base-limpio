"""
Base compartida para servicios de recibos POS.
"""

# pylint: disable=not-callable

from __future__ import annotations

from decimal import Decimal
from io import BytesIO
from typing import Any, Iterable, List, Optional, Tuple

from django.core.exceptions import FieldDoesNotExist
from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils import timezone
from weasyprint import HTML

from ewoa.core.utils.exporter_excel_pdf import (
    PARAMETROS_EXCLUIDOS_EXPORT_QUERY,
    queryset_exportar_desde_request,
)
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.pos.utils.coercion import is_blank


class ReciboBaseService:
    PERMISSION_MAP: dict[str, str] = {}
    PERMISSION_ERROR = None
    REQUIRED_FIELD_ERROR = None
    VALOR_INVALIDO_ERROR = None
    RECIBO_MODEL = None

    @classmethod
    def validate_permissions(cls, user: Any, action: str) -> None:
        if not user.is_authenticated:
            raise cls.PERMISSION_ERROR()
        permission = cls.PERMISSION_MAP.get(action)
        if permission and not user.has_perm(permission):
            raise cls.PERMISSION_ERROR()

    @classmethod
    def _parse_valor_entero_positivo(cls, raw: Any, campo: str = "valor") -> Decimal:
        if raw is None or (isinstance(raw, str) and not str(raw).strip()):
            raise cls.REQUIRED_FIELD_ERROR(campo=campo)
        try:
            d = Decimal(str(raw))
        except (ValueError, TypeError, ArithmeticError) as exc:
            raise cls.VALOR_INVALIDO_ERROR() from exc
        if d != d.to_integral_value() or d < 1:
            raise cls.VALOR_INVALIDO_ERROR()
        return Decimal(int(d))

    @classmethod
    def _parse_int_id(cls, raw: Any, campo: str) -> int:
        if is_blank(raw):
            raise cls.REQUIRED_FIELD_ERROR(campo=campo)
        try:
            d = Decimal(str(raw))
        except (TypeError, ValueError, ArithmeticError):
            raise cls.REQUIRED_FIELD_ERROR(campo=campo) from None
        if d != d.to_integral_value():
            raise cls.REQUIRED_FIELD_ERROR(campo=campo)
        try:
            return int(d)
        except (TypeError, ValueError, OverflowError):
            raise cls.REQUIRED_FIELD_ERROR(campo=campo) from None

    @classmethod
    def _numero_solicitado_opcional(cls, data: dict) -> int | None:
        raw = data.get("numero")
        if raw in (None, ""):
            return None
        n = cls._parse_int_id(raw, "numero")
        if n < 1:
            raise cls.REQUIRED_FIELD_ERROR(campo="numero")
        return n

    @classmethod
    def _base_qs(cls):
        return cls.RECIBO_MODEL.objects.select_related(
            "bodega",
            "tercero",
            "vendedor",
            "forma_de_pago",
            "usuario",
        )

    @classmethod
    def _get_for_update(cls, pk: int):
        """Bloquea la fila sin JOINs (evita FOR UPDATE sobre outer joins nullable)
        y luego rehidrata las relaciones."""
        obj = cls.RECIBO_MODEL.objects.select_for_update().get(id=pk)
        return cls._base_qs().get(id=obj.id)

    @classmethod
    def _validate_payload(cls, data: dict, campos: Iterable[str]) -> None:
        for campo in campos:
            if data.get(campo) is None or (
                campo != "valor"
                and isinstance(data.get(campo), str)
                and not str(data[campo]).strip()
            ):
                raise cls.REQUIRED_FIELD_ERROR(campo=campo)

    @classmethod
    def _validate_create_payload(cls, data: dict) -> None:
        cls._validate_payload(
            data,
            ("bodega", "tercero", "vendedor", "forma_de_pago", "valor"),
        )

    @classmethod
    def _validate_update_payload(cls, data: dict) -> None:
        cls._validate_payload(
            data,
            ("tercero", "vendedor", "forma_de_pago", "valor"),
        )

    @staticmethod
    def _nombre_tercero_recibo(recibo: Any) -> str:
        t = getattr(recibo, "tercero", None)
        if not t:
            return "—"
        partes = [
            p
            for p in (
                getattr(t, "nombre_1", None) or "",
                getattr(t, "nombre_2", None) or "",
                getattr(t, "apellido_1", None) or "",
                getattr(t, "apellido_2", None) or "",
            )
            if p
        ]
        return " ".join(partes).strip() or "—"

    @staticmethod
    def _titulo_nombre_visible(nombre: str) -> str:
        """Evita nombres completamente en mayúsculas (datos de tercero / vendedor)."""
        if not nombre or nombre == "—":
            return nombre
        s = nombre.strip()
        if len(s) > 4 and s.isupper():
            return s.title()
        return s

    @staticmethod
    def _usuario_registro_txt(usuario: Any) -> str:
        if not usuario:
            return "—"
        return (
            getattr(usuario, "username_sin_prefijo", None)
            or getattr(usuario, "username", None)
            or "—"
        ) or "—"

    @staticmethod
    def _fecha_hora_registro_txt(recibo: Any) -> str:
        creado = getattr(recibo, "created_at", None)
        if creado is None:
            return "—"
        loc = timezone.localtime(creado)
        return f"{loc.strftime('%d/%m/%Y')} {loc.strftime('%H:%M:%S')}"

    @staticmethod
    def _fmt_filtro_fecha(val: Any) -> str:
        if val in (None, ""):
            return ""
        raw = str(val).strip()
        try:
            from ewoa.utils.date_utils import safe_parse_date

            d = safe_parse_date(raw)
            return d.strftime("%d/%m/%Y")
        except (ValueError, TypeError):
            return raw

    @classmethod
    def _filtros_display_recibos_pos_pdf(cls, request: Any) -> List[Tuple[str, str]]:
        """
        Etiquetas legibles para el bloque de filtros (no nombres técnicos de query).
        Resuelve bodega y terceros a descripción / nombre cuando el filtro es por id.
        """
        qp = getattr(request, "query_params", None) or getattr(request, "GET", {}) or {}
        out: List[Tuple[str, str]] = []
        consumed: set[str] = set()

        def first_val(keys: Tuple[str, ...]) -> Optional[Tuple[str, str]]:
            for k in keys:
                v = qp.get(k)
                if v not in (None, ""):
                    return k, str(v).strip()
            return None

        r_ini = first_val(
            ("fecha_desde", "fecha_inicial", "fecha_gte", "fecha__gte", "fecha_min")
        )
        r_fin = first_val(
            ("fecha_hasta", "fecha_final", "fecha_lte", "fecha__lte", "fecha_max")
        )
        if r_ini or r_fin:
            if r_ini:
                consumed.add(r_ini[0])
            if r_fin:
                consumed.add(r_fin[0])
            a = cls._fmt_filtro_fecha(r_ini[1]) if r_ini else "…"
            b = cls._fmt_filtro_fecha(r_fin[1]) if r_fin else "…"
            if r_ini and r_fin:
                texto = f"{a} — {b}"
            elif r_ini:
                texto = f"Desde {a}"
            else:
                texto = f"Hasta {b}"
            out.append(("Rango de fechas", texto))

        bid = qp.get("bodega")
        if bid not in (None, ""):
            consumed.add("bodega")
            txt = str(bid).strip()
            try:
                from ewoa.inventory.models.bodega import Bodega

                row = (
                    Bodega.objects.filter(pk=int(txt))
                    .values_list("descripcion", "prefijo")
                    .first()
                )
                if row:
                    desc, pref = row
                    txt = (desc or pref or txt).strip()
            except (ValueError, TypeError):
                pass
            out.append(("Bodega", txt))

        num = qp.get("numero")
        if num not in (None, ""):
            consumed.add("numero")
            out.append(("Número recibo", str(num).strip()))

        tid = qp.get("tercero")
        if tid not in (None, ""):
            consumed.add("tercero")
            txt = str(tid).strip()
            try:
                from ewoa.common.models.tercero import Tercero

                t = Tercero.objects.filter(pk=int(txt)).first()
                if t:
                    txt = ReciboBaseService._nombre_tercero_recibo(
                        type("_R", (), {"tercero": t})()
                    )
                    if txt == "—":
                        txt = (t.identificacion or str(tid)).strip()
            except (ValueError, TypeError):
                pass
            out.append(("Tercero", txt))

        vid = qp.get("vendedor")
        if vid not in (None, ""):
            consumed.add("vendedor")
            txt = str(vid).strip()
            try:
                from ewoa.common.models.vendedor import Vendedores

                v = Vendedores.objects.filter(pk=int(txt)).first()
                if v and (v.nombre or "").strip():
                    txt = (v.nombre or "").strip()
            except (ValueError, TypeError):
                pass
            out.append(("Vendedor", txt))

        fpid = qp.get("forma_de_pago")
        if fpid not in (None, ""):
            consumed.add("forma_de_pago")
            txt = str(fpid).strip()
            try:
                from ewoa.inventory.models.forma_pago import FormaDePago

                fp = FormaDePago.objects.filter(pk=int(txt)).first()
                if fp and (fp.descripcion or "").strip():
                    txt = (fp.descripcion or "").strip()
            except (ValueError, TypeError):
                pass
            out.append(("Forma de pago", txt))

        anul = qp.get("anulado")
        if anul not in (None, ""):
            consumed.add("anulado")
            raw = str(anul).strip().lower()
            if raw in ("true", "1", "si", "sí", "yes"):
                out.append(("Anulado", "Sí"))
            elif raw in ("false", "0", "no"):
                out.append(("Anulado", "No"))
            else:
                out.append(("Anulado", str(anul).strip()))

        busq = qp.get("search")
        if busq not in (None, ""):
            consumed.add("search")
            out.append(("Búsqueda", str(busq).strip()))

        for key in qp:
            if key in PARAMETROS_EXCLUIDOS_EXPORT_QUERY or key in consumed:
                continue
            campo_base = key.split("__")[0]
            try:
                cls.RECIBO_MODEL._meta.get_field(campo_base)
            except FieldDoesNotExist:
                continue
            val = qp.get(key)
            if val in (None, ""):
                continue
            etiqueta = key.replace("_", " ").strip()
            if etiqueta:
                etiqueta = etiqueta[0].upper() + etiqueta[1:]
            out.append((etiqueta, str(val).strip()))

        return out

    @classmethod
    def pdf_listado_carta_desde_peticion(
        cls,
        user: Any,
        request: Any,
        *,
        titulo_informe: str,
        filename_slug: str,
    ) -> FileResponse:
        """
        PDF carta (WeasyPrint + ``base_informe``) con el mismo queryset filtrado
        que el exportador genérico (sustituye el PDF ReportLab de ``imprimir`` sin tirilla).
        """
        cls.validate_permissions(user, "read")
        modelo = cls.RECIBO_MODEL
        qs = queryset_exportar_desde_request(request, modelo, order_by="fecha")
        qs = qs.select_related(
            "bodega", "tercero", "vendedor", "forma_de_pago", "usuario"
        ).order_by(
            "fecha",
            "bodega__prefijo",
            "numero",
        )

        rows: List[dict] = []
        for r in qs:
            ter = r.tercero
            ven = r.vendedor
            fp = r.forma_de_pago
            obs = (r.observaciones or "").strip()
            if len(obs) > 400:
                obs = f"{obs[:400]}…"
            raw_bodega = (
                getattr(r.bodega, "descripcion", "")
                or getattr(r.bodega, "prefijo", "")
                or "—"
            )
            rows.append(
                {
                    # Texto de bodega tal cual en BD (sin normalizar mayúsculas/minúsculas).
                    "bodega": raw_bodega if raw_bodega != "—" else "—",
                    "prefijo": getattr(r.bodega, "prefijo", "") or "",
                    "numero": r.numero,
                    "fecha": r.fecha,
                    "tercero_identificacion": (ter.identificacion or "") if ter else "",
                    "tercero_nombre": cls._titulo_nombre_visible(
                        cls._nombre_tercero_recibo(r)
                    ),
                    "vendedor_nombre": cls._titulo_nombre_visible(
                        ((ven.nombre or "").strip() or "—") if ven else "—"
                    ),
                    "forma_pago": cls._titulo_nombre_visible(
                        ((fp.descripcion or "").strip() or "—") if fp else "—"
                    ),
                    "anulado": r.anulado,
                    "valor": r.valor,
                    "observaciones": obs,
                    "usuario_registro_txt": cls._usuario_registro_txt(r.usuario),
                    "fecha_hora_registro_txt": cls._fecha_hora_registro_txt(r),
                }
            )

        filtros_query = cls._filtros_display_recibos_pos_pdf(request)

        qp = getattr(request, "query_params", None) or {}
        numero_raw = qp.get("numero")
        numero_filtro = str(numero_raw).strip() if numero_raw not in (None, "") else ""
        # Un solo recibo filtrado por número → PDF tipo informe (no tabla ancha).
        modo_pdf = (
            "detalle_uno" if numero_filtro and len(rows) == 1 else "listado_rango"
        )
        row_detalle = rows[0] if modo_pdf == "detalle_uno" else None

        # En ficha de un solo recibo no repetir bodega / número (ya van en la tabla KV).
        if modo_pdf == "detalle_uno":
            omitir = frozenset({"Bodega", "Número recibo"})
            filtros_query = [p for p in filtros_query if p[0] not in omitir]

        dummy = type("_ReqUser", (), {"user": user})()
        ctx = {
            "empresa": DocumentoImpresionService.get_datos_empresa(dummy),
            "logo_base64": DocumentoImpresionService.get_logo(dummy),
            "fecha_generacion": timezone.localtime(timezone.now()),
            "titulo_informe": titulo_informe,
            "rows": rows,
            "sin_datos": len(rows) == 0,
            "total_registros": len(rows),
            "filtros_query": filtros_query,
            "modo_pdf": modo_pdf,
            "row_detalle": row_detalle,
        }
        html = render_to_string("pdf_templates/informe_recibos_pos_listado.html", ctx)
        pdf_bytes = HTML(string=html).write_pdf()
        fname = f"{filename_slug}.pdf"
        resp = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        resp["Content-Disposition"] = f'inline; filename="{fname}"'
        return resp
