"""Servicio de consulta de movimientos contables (JSON, Excel y PDF)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db.models import Q, QuerySet
from django.utils import timezone

from ewoa.common.errors.errores_centro_costo import CentroCostoNotFoundError
from ewoa.common.errors.errores_tercero import TerceroNotFoundError
from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.models.tercero import Tercero
from ewoa.contabilidad.errors.errores_contabilidad import PlanDeCuentasNoEncontradaError
from ewoa.contabilidad.errors.errores_informe_movimiento_consulta import (
    MovimientoConsultaDatoRequeridoError,
    MovimientoConsultaDatosInvalidosError,
    MovimientoConsultaPermissionError,
)
from ewoa.contabilidad.errors.errores_tipo_comprobante import (
    TipoComprobanteNoEncontradoError,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_item import DocumentoCtItem
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante
from ewoa.contabilidad.utils.puc_cuenta import filtro_q_cuentas_contables
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)

_FORMATOS_VALIDOS = frozenset({"json", "excel", "pdf"})

_CONDICIONALES_VALIDOS = frozenset({"*", "=", ">=", "<=", "<>", "entre"})
_FECHA_FILTRO_RE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")


@dataclass(frozen=True)
class MovimientoConsultaParams:
    fecha_inicial: str
    fecha_final: str
    tipo_documento_ids: tuple[int, ...]
    cuenta_contable_ids: tuple[int, ...]
    tercero_ids: tuple[int, ...]
    centro_costo_ids: tuple[int, ...]
    prefijos: tuple[str, ...]
    numero_documento: int | None
    condicional: str
    valor_minimo: Decimal | None
    valor_maximo: Decimal | None


class MovimientoConsultaService:
    """Consulta de movimientos contables por rango de fechas y filtros opcionales."""

    @staticmethod
    def _validate_permission(user) -> None:
        if not user or not user.is_authenticated:
            raise MovimientoConsultaPermissionError()
        if not user.has_perm("contabilidad.view_documentoct"):
            raise MovimientoConsultaPermissionError()

    @staticmethod
    def _parse_int_list(qp, field: str) -> tuple[int, ...]:
        if hasattr(qp, "getlist"):
            raw_values = qp.getlist(field)
        else:
            raw_single = qp.get(field)
            raw_values = [raw_single] if raw_single not in (None, "") else []

        parsed: list[int] = []
        for raw_value in raw_values:
            for chunk in str(raw_value).split(","):
                chunk = chunk.strip()
                if not chunk:
                    continue
                try:
                    parsed.append(int(chunk))
                except (TypeError, ValueError) as exc:
                    raise MovimientoConsultaDatosInvalidosError(
                        f"El campo {field} contiene valores no válidos.",
                        field=field,
                    ) from exc
        return tuple(parsed)

    @staticmethod
    def _parse_str_list(qp, field: str) -> tuple[str, ...]:
        if hasattr(qp, "getlist"):
            raw_values = qp.getlist(field)
        else:
            raw_single = qp.get(field)
            raw_values = [raw_single] if raw_single not in (None, "") else []

        parsed: list[str] = []
        for raw_value in raw_values:
            for chunk in str(raw_value).split(","):
                chunk = chunk.strip()
                if chunk:
                    parsed.append(chunk)
        return tuple(parsed)

    @staticmethod
    def _parse_optional_decimal(qp, field: str) -> Decimal | None:
        raw = qp.get(field)
        if raw in (None, ""):
            return None
        try:
            return Decimal(str(raw).strip())
        except (InvalidOperation, ValueError) as exc:
            raise MovimientoConsultaDatosInvalidosError(
                f"El campo {field} debe ser numérico.",
                field=field,
            ) from exc

    @classmethod
    def _parse_fecha_filtro(cls, qp, field: str) -> str:
        raw = qp.get(field)
        if raw in (None, ""):
            raise MovimientoConsultaDatoRequeridoError(field)

        coincidencia = _FECHA_FILTRO_RE.match(str(raw).strip())
        if not coincidencia:
            raise MovimientoConsultaDatosInvalidosError(
                f"El campo {field.replace('_', ' ')} no tiene un formato de fecha válido.",
                field=field,
            )

        anio = int(coincidencia.group(1))
        mes = int(coincidencia.group(2))
        dia = int(coincidencia.group(3))
        if not (2000 <= anio <= 2999):
            raise MovimientoConsultaDatosInvalidosError(
                f"El campo {field.replace('_', ' ')} no es válido.",
                field=field,
            )
        if not (1 <= mes <= 13):
            raise MovimientoConsultaDatosInvalidosError(
                f"El campo {field.replace('_', ' ')} no es válido.",
                field=field,
            )
        if not (1 <= dia <= 31):
            raise MovimientoConsultaDatosInvalidosError(
                f"El campo {field.replace('_', ' ')} no es válido.",
                field=field,
            )
        return DocumentoCt.construir_fecha_texto(anio, mes, dia)

    @classmethod
    def _parse_params(cls, qp) -> MovimientoConsultaParams:
        fecha_inicial = cls._parse_fecha_filtro(qp, "fecha_inicial")
        fecha_final = cls._parse_fecha_filtro(qp, "fecha_final")

        if fecha_inicial > fecha_final:
            raise MovimientoConsultaDatosInvalidosError(
                "La fecha inicial no puede ser posterior a la fecha final.",
                field="fecha_inicial",
            )

        numero_raw = (qp.get("numero_documento") or "").strip()
        numero_documento: int | None = None
        if numero_raw:
            try:
                numero_documento = int(numero_raw)
            except (TypeError, ValueError) as exc:
                raise MovimientoConsultaDatosInvalidosError(
                    "El campo numero_documento debe ser numérico.",
                    field="numero_documento",
                ) from exc

        condicional = (qp.get("condicion_valor[condicional]") or "*").strip()
        if condicional not in _CONDICIONALES_VALIDOS:
            raise MovimientoConsultaDatosInvalidosError(
                "El condicional de valor no es válido.",
                field="condicion_valor.condicional",
            )

        valor_minimo = cls._parse_optional_decimal(qp, "condicion_valor[valor_minimo]")
        valor_maximo = cls._parse_optional_decimal(qp, "condicion_valor[valor_maximo]")

        if condicional != "*" and valor_minimo is None and condicional != "entre":
            raise MovimientoConsultaDatosInvalidosError(
                "Debe indicar valor_minimo para el condicional de valor.",
                field="condicion_valor.valor_minimo",
            )
        if condicional == "entre" and (valor_minimo is None or valor_maximo is None):
            raise MovimientoConsultaDatosInvalidosError(
                "Para el condicional 'entre' debe indicar valor_minimo y valor_maximo.",
                field="condicion_valor",
            )
        if (
            condicional == "entre"
            and valor_minimo is not None
            and valor_maximo is not None
            and valor_minimo > valor_maximo
        ):
            raise MovimientoConsultaDatosInvalidosError(
                "valor_minimo no puede ser mayor que valor_maximo.",
                field="condicion_valor.valor_minimo",
            )

        return MovimientoConsultaParams(
            fecha_inicial=fecha_inicial,
            fecha_final=fecha_final,
            tipo_documento_ids=cls._parse_int_list(qp, "tipo_documento"),
            cuenta_contable_ids=cls._parse_int_list(qp, "cuenta_contable"),
            tercero_ids=cls._parse_int_list(qp, "tercero"),
            centro_costo_ids=cls._parse_int_list(qp, "centro_costo"),
            prefijos=cls._parse_str_list(qp, "prefijos"),
            numero_documento=numero_documento,
            condicional=condicional,
            valor_minimo=valor_minimo,
            valor_maximo=valor_maximo,
        )

    @staticmethod
    def _validar_fk_ids(
        model,
        ids: tuple[int, ...],
        error_factory,
    ) -> None:
        if not ids:
            return
        existentes = set(model.objects.filter(pk__in=ids).values_list("pk", flat=True))
        if existentes != set(ids):
            raise error_factory()

    @classmethod
    def _validar_reglas_negocio(cls, params: MovimientoConsultaParams) -> None:
        cls._validar_fk_ids(
            PlanDeCuentas,
            params.cuenta_contable_ids,
            PlanDeCuentasNoEncontradaError,
        )
        cls._validar_fk_ids(Tercero, params.tercero_ids, TerceroNotFoundError)
        cls._validar_fk_ids(
            CentroDeCosto,
            params.centro_costo_ids,
            CentroCostoNotFoundError,
        )
        cls._validar_fk_ids(
            TipoComprobante,
            params.tipo_documento_ids,
            TipoComprobanteNoEncontradoError,
        )

    @staticmethod
    def _filtro_rango_fechas(params: MovimientoConsultaParams) -> Q:
        return Q(
            documento__fecha_texto__gte=params.fecha_inicial,
            documento__fecha_texto__lte=params.fecha_final,
        )

    @staticmethod
    def _filtro_condicion_valor(params: MovimientoConsultaParams) -> Q:
        cond = params.condicional
        if cond == "*":
            return Q()
        if cond == "=":
            return Q(valor_movimiento=params.valor_minimo)
        if cond == ">=":
            return Q(valor_movimiento__gte=params.valor_minimo)
        if cond == "<=":
            return Q(valor_movimiento__lte=params.valor_minimo)
        if cond == "<>":
            return ~Q(valor_movimiento=params.valor_minimo)
        return Q(
            valor_movimiento__gte=params.valor_minimo,
            valor_movimiento__lte=params.valor_maximo,
        )

    @classmethod
    def _query_movimientos(cls, params: MovimientoConsultaParams) -> QuerySet:
        qs = (
            DocumentoCtItem.objects.select_related(
                "documento",
                "documento__tipo_comprobante",
                "cuenta_contable",
                "tercero",
                "centro_costo",
            )
            .filter(cls._filtro_rango_fechas(params))
            .filter(documento__anulado=False)
            .filter(cls._filtro_condicion_valor(params))
        )

        if params.tipo_documento_ids:
            qs = qs.filter(documento__tipo_comprobante_id__in=params.tipo_documento_ids)
        if params.cuenta_contable_ids:
            qs = qs.filter(filtro_q_cuentas_contables(params.cuenta_contable_ids))
        if params.tercero_ids:
            qs = qs.filter(tercero_id__in=params.tercero_ids)
        if params.centro_costo_ids:
            qs = qs.filter(centro_costo_id__in=params.centro_costo_ids)
        if params.prefijos:
            qs = qs.filter(documento__prefijo__in=params.prefijos)
        if params.numero_documento is not None:
            qs = qs.filter(documento__numero_documento=params.numero_documento)

        return qs.order_by(
            "documento__anio",
            "documento__mes",
            "documento__dia",
            "documento__prefijo",
            "documento__numero_documento",
            "numero_item",
        )

    @staticmethod
    def _nit_valor(tercero: Tercero | None) -> int | None:
        if tercero is None:
            return None
        raw = str(tercero.identificacion or "").strip()
        if not raw:
            return None
        digits = "".join(ch for ch in raw if ch.isdigit())
        if not digits:
            return None
        try:
            return int(digits)
        except ValueError:
            return None

    @classmethod
    def _serializar_item(cls, item: DocumentoCtItem) -> dict[str, Any]:
        doc = item.documento
        tipo = doc.tipo_comprobante
        cuenta = item.cuenta_contable
        tercero = item.tercero
        centro = item.centro_costo
        observacion = (item.observaciones or "").strip() or (
            doc.observaciones or ""
        ).strip()

        return {
            "anio": doc.anio,
            "mes": doc.mes,
            "dia": doc.dia,
            "prefijo": doc.prefijo,
            "numero_documento": str(doc.numero_documento),
            "item": item.numero_item,
            "debito_credito": item.debito_credito,
            "valor": float(item.valor_movimiento),
            "observacion": observacion,
            "tipo_documento": tipo.codigo if tipo else "",
            "tipo_documento_desc": tipo.descripcion if tipo else "",
            "centro_costo": centro.descripcion if centro else "",
            "cuenta": cuenta.cuenta_contable if cuenta else "",
            "cuenta_desc": cuenta.descripcion if cuenta else "",
            "nit": cls._nit_valor(tercero),
            "nit_descripcion": (tercero.descripcion or "").strip() if tercero else "",
        }

    @classmethod
    def parse_formato(cls, qp) -> str:
        return cls._parse_formato(qp)

    @classmethod
    def _parse_formato(cls, qp) -> str:
        formato = (qp.get("formato") or "json").strip().lower()
        if formato not in _FORMATOS_VALIDOS:
            raise MovimientoConsultaDatosInvalidosError(
                "El formato debe ser json, excel o pdf.",
                field="formato",
            )
        return formato

    @staticmethod
    def _fmt_fecha_fila(row: dict[str, Any]) -> str:
        dia = str(row.get("dia") or "").zfill(2)
        mes = str(row.get("mes") or "").zfill(2)
        anio = row.get("anio") or ""
        return f"{dia}/{mes}/{anio}"

    @classmethod
    def _preparar_filas_pdf(cls, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        filas: list[dict[str, Any]] = []
        for row in rows:
            prefijo = str(row.get("prefijo") or "").strip()
            numero = str(row.get("numero_documento") or "").strip()
            documento = f"{cls._fmt_fecha_fila(row)} {prefijo}-{numero}".strip()
            es_debito = str(row.get("debito_credito") or "").upper() == "D"
            es_credito = str(row.get("debito_credito") or "").upper() == "C"
            valor = row.get("valor")
            cuenta = str(row.get("cuenta") or "").strip()
            cuenta_desc = str(row.get("cuenta_desc") or "").strip()
            cuenta_texto = (
                f"{cuenta} — {cuenta_desc}"
                if cuenta and cuenta_desc
                else cuenta or cuenta_desc or "—"
            )
            nit = row.get("nit")
            nit_desc = str(row.get("nit_descripcion") or "").strip()
            tercero = f"{nit} {nit_desc}".strip() if nit is not None else nit_desc
            filas.append(
                {
                    "documento_completo": documento,
                    "tipo_documento": row.get("tipo_documento") or "—",
                    "debito": valor if es_debito else None,
                    "credito": valor if es_credito else None,
                    "cuenta_texto": cuenta_texto,
                    "centro_costo": row.get("centro_costo") or "",
                    "tercero": tercero or "—",
                }
            )
        return filas

    @staticmethod
    def _fmt_fecha(fecha_texto: str) -> str:
        if not fecha_texto or len(fecha_texto) < 10:
            return fecha_texto or ""
        return f"{fecha_texto[8:10]}/{fecha_texto[5:7]}/{fecha_texto[0:4]}"

    @classmethod
    def _txt_lista_ids(
        cls,
        model,
        ids: tuple[int, ...],
        *,
        code_attr: str | None = None,
        desc_attr: str,
    ) -> str:
        if not ids:
            return "Todos"
        objetos = list(model.objects.filter(pk__in=ids))
        if not objetos:
            return "—"
        partes: list[str] = []
        for obj in objetos:
            desc = str(getattr(obj, desc_attr, "") or "").strip()
            if code_attr:
                codigo = str(getattr(obj, code_attr, "") or "").strip()
                partes.append(f"{codigo} — {desc}" if desc else codigo)
            else:
                partes.append(desc or str(obj.pk))
        return ", ".join(partes)

    @classmethod
    def _txt_terceros(cls, ids: tuple[int, ...]) -> str:
        if not ids:
            return "Todos"
        objetos = list(Tercero.objects.filter(pk__in=ids))
        if not objetos:
            return "—"
        partes = []
        for t in objetos:
            nit = str(t.identificacion or "").strip()
            desc = str(t.descripcion or "").strip()
            partes.append(f"{nit} {desc}".strip())
        return ", ".join(partes)

    @classmethod
    def _txt_condicion_valor(cls, params: MovimientoConsultaParams) -> str:
        if params.condicional == "*":
            return "Todos los valores"
        if params.condicional == "entre":
            return f"Entre {params.valor_minimo} y {params.valor_maximo}"
        return f"{params.condicional} {params.valor_minimo}"

    @classmethod
    def _build_filtros_filas(
        cls, params: MovimientoConsultaParams
    ) -> list[tuple[str, str, str, str]]:
        prefijos_txt = ", ".join(params.prefijos) if params.prefijos else "Todos"
        numero_txt = (
            str(params.numero_documento)
            if params.numero_documento is not None
            else "Todos"
        )
        return [
            (
                "Fecha inicial",
                cls._fmt_fecha(params.fecha_inicial),
                "Fecha final",
                cls._fmt_fecha(params.fecha_final),
            ),
            (
                "Tipos de documento",
                cls._txt_lista_ids(
                    TipoComprobante,
                    params.tipo_documento_ids,
                    code_attr="codigo",
                    desc_attr="descripcion",
                ),
                "Cuentas contables",
                cls._txt_lista_ids(
                    PlanDeCuentas,
                    params.cuenta_contable_ids,
                    code_attr="cuenta_contable",
                    desc_attr="descripcion",
                ),
            ),
            (
                "Terceros",
                cls._txt_terceros(params.tercero_ids),
                "Centros de costo",
                cls._txt_lista_ids(
                    CentroDeCosto,
                    params.centro_costo_ids,
                    desc_attr="descripcion",
                ),
            ),
            ("Prefijos", prefijos_txt, "Número documento", numero_txt),
            ("Condición valor", cls._txt_condicion_valor(params), "", ""),
        ]

    @classmethod
    def _build_report_context(
        cls,
        request,
        params: MovimientoConsultaParams,
        rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        total_debitos = sum(
            Decimal(str(r["valor"])) for r in rows if r.get("debito_credito") == "D"
        )
        total_creditos = sum(
            Decimal(str(r["valor"])) for r in rows if r.get("debito_credito") == "C"
        )
        return {
            "empresa": DocumentoImpresionService.get_datos_empresa(request),
            "fecha_generacion": timezone.localtime(timezone.now()),
            "titulo_informe": "Consulta de movimientos contables",
            "subtitulo_informe": (
                f"{cls._fmt_fecha(params.fecha_inicial)} "
                f"al {cls._fmt_fecha(params.fecha_final)}"
            ),
            "filtros_filas": cls._build_filtros_filas(params),
            "rows": rows,
            "sin_datos": len(rows) == 0,
            "totales": {
                "debitos": float(total_debitos),
                "creditos": float(total_creditos),
                "registros": len(rows),
            },
            "params": params,
        }

    @classmethod
    def _filename_reporte(cls, params: MovimientoConsultaParams, ext: str) -> str:
        return (
            f"movimiento_consulta_"
            f"{params.fecha_inicial.replace('-', '')}_"
            f"{params.fecha_final.replace('-', '')}.{ext}"
        )

    @classmethod
    def _obtener_filas(
        cls, user, query_params
    ) -> tuple[MovimientoConsultaParams, list[dict[str, Any]]]:
        cls._validate_permission(user)
        params = cls._parse_params(query_params)
        cls._validar_reglas_negocio(params)
        rows = [cls._serializar_item(item) for item in cls._query_movimientos(params)]
        return params, rows

    @classmethod
    def build_pdf_bundle(cls, request) -> dict[str, Any]:
        params, rows = cls._obtener_filas(request.user, request.query_params)
        ctx = cls._build_report_context(request, params, rows)
        ctx["filas_pdf"] = cls._preparar_filas_pdf(rows)
        return {
            "ctx": ctx,
            "filename_pdf": cls._filename_reporte(params, "pdf"),
        }

    @classmethod
    def build_excel_bundle(cls, request) -> dict[str, Any]:
        params, rows = cls._obtener_filas(request.user, request.query_params)
        ctx = cls._build_report_context(request, params, rows)
        return {
            "ctx": ctx,
            "filename": cls._filename_reporte(params, "xlsx"),
        }

    @classmethod
    def consultar(cls, user, query_params) -> dict[str, Any]:
        _, rows = cls._obtener_filas(user, query_params)
        return {"message": "Movimiento contable", "data": rows}
