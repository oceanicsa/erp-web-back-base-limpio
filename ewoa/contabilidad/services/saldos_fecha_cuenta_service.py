"""Informe saldos por fecha y cuenta contable.

Consulta saldos anteriores, débitos, créditos y saldo final en un rango de fechas
para cuentas del PUC (mayor o detalle). Tres presentaciones:

- **CU**: totales por cuenta.
- **CU-TI**: desglose por tipo de comprobante.
- **CU-DO**: desglose por documento contable.

Expone JSON, PDF y Excel vía ``formato`` en query params.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from decimal import Decimal
from io import BytesIO
from typing import Any

from django.db.models import Case, DecimalField, F, Sum, Value, When
from django.db.models.functions import Coalesce
from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils import timezone
from weasyprint import HTML

from ewoa.common.errors.errores_tercero import TerceroNotFoundError
from ewoa.common.models.tercero import Tercero
from ewoa.contabilidad.errors.errores_contabilidad import PlanDeCuentasNoEncontradaError
from ewoa.contabilidad.errors.errores_informe_saldos_fecha import (
    SaldosFechaDatoRequeridoError,
    SaldosFechaDatosInvalidosError,
    SaldosFechaPermissionError,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_item import (
    DebitoCreditoChoices,
    DocumentoCtItem,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas, TipoCuentaChoices
from ewoa.contabilidad.models.saldo_contable import SaldoContable
from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante
from ewoa.contabilidad.services.saldos_fecha_constants import (
    TITULO_INFORME_SALDOS_FECHA,
    FormatoSaldosFecha,
    PresentacionSaldosFecha,
)
from ewoa.contabilidad.utils.movimiento_contable import filtro_q_movimientos_vigentes
from ewoa.contabilidad.utils.puc_cuenta import expandir_cuentas_detalle
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)

_FECHA_RE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")
_DC_FIELD = DecimalField(max_digits=20, decimal_places=6)
_ZERO = Value(Decimal("0"), output_field=_DC_FIELD)


@dataclass(frozen=True)
class SaldosFechaParams:
    """Parámetros normalizados del informe saldos por fecha."""

    fecha_inicial: str
    fecha_final: str
    cuenta_contable_ids: tuple[int, ...]
    tercero_ids: tuple[int, ...]
    presentacion: str


def _dec(val: Any) -> Decimal:
    """Convierte un valor a ``Decimal``; nulos se tratan como cero."""
    if val is None:
        return Decimal("0")
    if isinstance(val, Decimal):
        return val
    return Decimal(str(val))


def _saldo_final(
    saldo_anterior: Decimal, debitos: Decimal, creditos: Decimal
) -> Decimal:
    """Saldo al cierre: anterior + débitos − créditos."""
    return saldo_anterior + debitos - creditos


def _cuenta_sin_saldo_ni_movimiento(
    saldo_anterior: Decimal,
    debitos: Decimal,
    creditos: Decimal,
) -> bool:
    """True si la cuenta no aporta nada al informe (todo en cero)."""
    return saldo_anterior == 0 and debitos == 0 and creditos == 0


def _fmt_fecha_display(fecha_texto: str) -> str:
    """Convierte ``YYYY-MM-DD`` a ``DD/MM/YYYY`` para encabezados del informe."""
    if not fecha_texto or len(fecha_texto) < 10:
        return fecha_texto or ""
    return f"{fecha_texto[8:10]}/{fecha_texto[5:7]}/{fecha_texto[0:4]}"


class SaldosFechaCuentaService:
    """Servicio del informe saldos por fecha (JSON, PDF y Excel)."""

    @staticmethod
    def _validate_permission(user) -> None:
        """Exige usuario autenticado con permiso ``contabilidad.view_documentoct``."""
        if not user or not user.is_authenticated:
            raise SaldosFechaPermissionError()
        if not user.has_perm("contabilidad.view_documentoct"):
            raise SaldosFechaPermissionError()

    @classmethod
    def parse_formato(cls, qp) -> str:
        """Parsea ``formato`` (json, pdf o excel) desde query params."""
        return cls._parse_formato(qp)

    @classmethod
    def _parse_formato(cls, qp) -> str:
        formato = (qp.get("formato") or FormatoSaldosFecha.DEFAULT).strip().lower()
        if formato not in FormatoSaldosFecha.VALIDOS:
            raise SaldosFechaDatosInvalidosError(
                "El formato debe ser json, pdf o excel.",
                field="formato",
            )
        return formato

    @staticmethod
    def _parse_int_list(qp, field: str, *, required: bool = False) -> tuple[int, ...]:
        if hasattr(qp, "getlist"):
            raw_values = list(qp.getlist(field))
            raw_values.extend(qp.getlist(f"{field}[]"))
        else:
            raw_single = qp.get(field)
            raw_values = [raw_single] if raw_single not in (None, "") else []

        if required and not raw_values:
            raise SaldosFechaDatoRequeridoError(field)

        parsed: list[int] = []
        for raw_value in raw_values:
            for chunk in str(raw_value).split(","):
                chunk = chunk.strip()
                if not chunk:
                    continue
                try:
                    parsed.append(int(chunk))
                except (TypeError, ValueError) as exc:
                    raise SaldosFechaDatosInvalidosError(
                        f"El campo {field} contiene valores no válidos.",
                        field=field,
                    ) from exc
        if required and not parsed:
            raise SaldosFechaDatoRequeridoError(field)
        return tuple(parsed)

    @staticmethod
    def _parse_fecha(valor: str, campo: str) -> str:
        if valor in (None, ""):
            raise SaldosFechaDatoRequeridoError(campo)
        coincidencia = _FECHA_RE.match(str(valor).strip())
        if not coincidencia:
            raise SaldosFechaDatosInvalidosError(
                f"El campo {campo} no tiene un formato de fecha válido (YYYY-MM-DD).",
                field=campo,
            )
        anio = int(coincidencia.group(1))
        mes = int(coincidencia.group(2))
        dia = int(coincidencia.group(3))
        if not (2000 <= anio <= 2999):
            raise SaldosFechaDatosInvalidosError(
                f"El campo {campo} no es una fecha válida.",
                field=campo,
            )
        if mes == 13:
            if not (1 <= dia <= 31):
                raise SaldosFechaDatosInvalidosError(
                    f"El campo {campo} no es una fecha válida.",
                    field=campo,
                )
        elif 1 <= mes <= 12:
            if dia > calendar.monthrange(anio, mes)[1]:
                raise SaldosFechaDatosInvalidosError(
                    f"El campo {campo} no es una fecha válida.",
                    field=campo,
                )
        else:
            raise SaldosFechaDatosInvalidosError(
                f"El campo {campo} no es una fecha válida.",
                field=campo,
            )
        return DocumentoCt.construir_fecha_texto(anio, mes, dia)

    @classmethod
    def _parse_params(cls, qp) -> SaldosFechaParams:
        fecha_inicial = cls._parse_fecha(qp.get("fecha_inicial"), "fecha_inicial")
        fecha_final = cls._parse_fecha(qp.get("fecha_final"), "fecha_final")
        if fecha_inicial > fecha_final:
            raise SaldosFechaDatosInvalidosError(
                "La fecha inicial no puede ser posterior a la fecha final.",
                field="fecha_inicial",
            )

        cuenta_ids = cls._parse_int_list(qp, "cuenta_contable", required=False)
        tercero_ids = cls._parse_int_list(qp, "tercero", required=False)

        presentacion = (qp.get("presentacion") or "").strip().upper()
        if not presentacion:
            raise SaldosFechaDatoRequeridoError("presentacion")
        if presentacion not in PresentacionSaldosFecha.VALIDAS:
            raise SaldosFechaDatosInvalidosError(
                "La presentación debe ser CU, CU-TI o CU-DO.",
                field="presentacion",
            )

        return SaldosFechaParams(
            fecha_inicial=fecha_inicial,
            fecha_final=fecha_final,
            cuenta_contable_ids=cuenta_ids,
            tercero_ids=tercero_ids,
            presentacion=presentacion,
        )

    @classmethod
    def _validar_cuentas_seleccionadas(cls, cuenta_ids: tuple[int, ...]) -> None:
        if not cuenta_ids:
            return
        seleccionadas = set(cuenta_ids)
        existentes = set(
            PlanDeCuentas.objects.filter(pk__in=seleccionadas).values_list(
                "pk", flat=True
            )
        )
        if existentes != seleccionadas:
            raise PlanDeCuentasNoEncontradaError()

    @classmethod
    def _resolver_cuentas(cls, params: SaldosFechaParams) -> list[PlanDeCuentas]:
        """Expande cuentas seleccionadas o todas las que tienen saldo/movimiento en el rango."""
        if params.cuenta_contable_ids:
            cls._validar_cuentas_seleccionadas(params.cuenta_contable_ids)
            return expandir_cuentas_detalle(params.cuenta_contable_ids)

        cuenta_ids: set[int] = set()
        base_qs = DocumentoCtItem.objects.filter(filtro_q_movimientos_vigentes())
        if params.tercero_ids:
            base_qs = base_qs.filter(tercero_id__in=params.tercero_ids)
        cuenta_ids.update(
            base_qs.filter(documento__fecha_texto__lte=params.fecha_final)
            .values_list("cuenta_contable_id", flat=True)
            .distinct()
        )

        anio, mes = cls._periodo_desde_fecha(params.fecha_inicial)
        saldo_qs = SaldoContable.objects.filter(anio=anio, mes=mes)
        if params.tercero_ids:
            saldo_qs = saldo_qs.filter(tercero_id__in=params.tercero_ids)
        cuenta_ids.update(
            saldo_qs.values_list("cuenta_contable_id", flat=True).distinct()
        )

        return list(
            PlanDeCuentas.objects.filter(
                pk__in=cuenta_ids,
                tipo_cuenta=TipoCuentaChoices.DETALLE,
            ).order_by("cuenta_contable")
        )

    @classmethod
    def _validar_reglas_negocio(cls, params: SaldosFechaParams) -> list[PlanDeCuentas]:
        """Valida terceros y resuelve las cuentas detalle del informe."""
        if params.tercero_ids:
            terceros = set(
                Tercero.objects.filter(pk__in=params.tercero_ids).values_list(
                    "pk", flat=True
                )
            )
            if terceros != set(params.tercero_ids):
                raise TerceroNotFoundError()

        return cls._resolver_cuentas(params)

    @classmethod
    def _base_items_qs(cls, cuentas: list[PlanDeCuentas], params: SaldosFechaParams):
        cuenta_ids = [c.id for c in cuentas]
        qs = DocumentoCtItem.objects.filter(
            filtro_q_movimientos_vigentes(),
            cuenta_contable_id__in=cuenta_ids,
        ).select_related(
            "documento",
            "documento__tipo_comprobante",
            "cuenta_contable",
            "tercero",
        )
        if params.tercero_ids:
            qs = qs.filter(tercero_id__in=params.tercero_ids)
        return qs

    @classmethod
    def _agrupar_dc(cls, qs, *group_fields: str) -> dict[tuple, dict[str, Decimal]]:
        filas = qs.values(*group_fields).annotate(
            debitos=Coalesce(
                Sum(
                    Case(
                        When(
                            debito_credito=DebitoCreditoChoices.DEBITO,
                            then=F("valor_movimiento"),
                        ),
                        default=_ZERO,
                        output_field=_DC_FIELD,
                    )
                ),
                Decimal("0"),
            ),
            creditos=Coalesce(
                Sum(
                    Case(
                        When(
                            debito_credito=DebitoCreditoChoices.CREDITO,
                            then=F("valor_movimiento"),
                        ),
                        default=_ZERO,
                        output_field=_DC_FIELD,
                    )
                ),
                Decimal("0"),
            ),
        )
        resultado: dict[tuple, dict[str, Decimal]] = {}
        for fila in filas:
            clave = tuple(fila[g] for g in group_fields)
            resultado[clave] = {
                "debitos": _dec(fila["debitos"]),
                "creditos": _dec(fila["creditos"]),
            }
        return resultado

    @staticmethod
    def _primer_dia_mes(fecha_texto: str) -> str:
        return f"{fecha_texto[0:4]}-{fecha_texto[5:7]}-01"

    @classmethod
    def _periodo_desde_fecha(cls, fecha_texto: str) -> tuple[int, int]:
        return int(fecha_texto[0:4]), int(fecha_texto[5:7])

    @classmethod
    def _cargar_apertura_saldo_contable(
        cls,
        cuentas: list[PlanDeCuentas],
        params: SaldosFechaParams,
    ) -> dict[int, Decimal]:
        anio, mes = cls._periodo_desde_fecha(params.fecha_inicial)
        cuenta_ids = [c.id for c in cuentas]
        filtro = SaldoContable.objects.filter(
            anio=anio,
            mes=mes,
            cuenta_contable_id__in=cuenta_ids,
        )
        if params.tercero_ids:
            filtro = filtro.filter(tercero_id__in=params.tercero_ids)
        filas = filtro.values("cuenta_contable_id").annotate(
            total=Coalesce(Sum("saldo_anterior"), Decimal("0"))
        )
        return {fila["cuenta_contable_id"]: _dec(fila["total"]) for fila in filas}

    @classmethod
    def _mapa_saldo_anterior(
        cls,
        cuentas: list[PlanDeCuentas],
        params: SaldosFechaParams,
        qs,
    ) -> dict[int, Decimal]:
        """Saldo anterior por cuenta a la fecha inicial (``SaldoContable`` + movimientos)."""
        apertura = cls._cargar_apertura_saldo_contable(cuentas, params)
        primer_dia = cls._primer_dia_mes(params.fecha_inicial)
        intra_mes = cls._agrupar_dc(
            qs.filter(
                documento__fecha_texto__gte=primer_dia,
                documento__fecha_texto__lt=params.fecha_inicial,
            ),
            "cuenta_contable_id",
        )
        antes_total = cls._agrupar_dc(
            qs.filter(documento__fecha_texto__lt=params.fecha_inicial),
            "cuenta_contable_id",
        )
        resultado: dict[int, Decimal] = {}
        for cuenta in cuentas:
            cid = cuenta.id
            if cid in apertura:
                intra = intra_mes.get(
                    (cid,), {"debitos": Decimal("0"), "creditos": Decimal("0")}
                )
                resultado[cid] = apertura[cid] + intra["debitos"] - intra["creditos"]
            else:
                vals = antes_total.get(
                    (cid,), {"debitos": Decimal("0"), "creditos": Decimal("0")}
                )
                resultado[cid] = vals["debitos"] - vals["creditos"]
        return resultado

    @staticmethod
    def _informe_tiene_datos(cuerpo: dict[str, Any], presentacion: str) -> bool:
        """Indica si hay importes distintos de cero según la presentación."""
        if presentacion == PresentacionSaldosFecha.CUENTA:
            filas = cuerpo.get("filas") or []
            return any(
                f.get("saldo_anterior") or f.get("debitos") or f.get("creditos")
                for f in filas
            )
        grupos = cuerpo.get("grupos") or []
        for grupo in grupos:
            if grupo.get("saldo_anterior"):
                return True
            if presentacion == PresentacionSaldosFecha.CUENTA_TIPO:
                if grupo.get("total_debitos") or grupo.get("total_creditos"):
                    return True
                for tipo in grupo.get("tipos") or []:
                    if tipo.get("debitos") or tipo.get("creditos"):
                        return True
            else:
                if grupo.get("total_debitos") or grupo.get("total_creditos"):
                    return True
                for doc in grupo.get("documentos") or []:
                    if doc.get("debitos") or doc.get("creditos"):
                        return True
        return False

    @classmethod
    def _build_cu(cls, cuentas, params, qs) -> dict[str, Any]:
        periodo = qs.filter(
            documento__fecha_texto__gte=params.fecha_inicial,
            documento__fecha_texto__lte=params.fecha_final,
        )
        mapa_saldo_ant = cls._mapa_saldo_anterior(cuentas, params, qs)
        mapa_periodo = cls._agrupar_dc(periodo, "cuenta_contable_id")

        filas = []
        totales = {
            "saldo_anterior": Decimal("0"),
            "debitos": Decimal("0"),
            "creditos": Decimal("0"),
            "saldo_final": Decimal("0"),
        }
        for cuenta in cuentas:
            per = mapa_periodo.get(
                (cuenta.id,), {"debitos": Decimal("0"), "creditos": Decimal("0")}
            )
            saldo_ant = mapa_saldo_ant.get(cuenta.id, Decimal("0"))
            deb = per["debitos"]
            cred = per["creditos"]
            if _cuenta_sin_saldo_ni_movimiento(saldo_ant, deb, cred):
                continue
            saldo_fin = _saldo_final(saldo_ant, deb, cred)
            filas.append(
                {
                    "cuenta_contable": cuenta.cuenta_contable,
                    "descripcion_cuenta": cuenta.descripcion,
                    "saldo_anterior": float(saldo_ant),
                    "debitos": float(deb),
                    "creditos": float(cred),
                    "saldo_final": float(saldo_fin),
                }
            )
            totales["saldo_anterior"] += saldo_ant
            totales["debitos"] += deb
            totales["creditos"] += cred
            totales["saldo_final"] += saldo_fin

        return {
            "presentacion": PresentacionSaldosFecha.CUENTA,
            "filas": filas,
            "totales": {k: float(v) for k, v in totales.items()},
        }

    @classmethod
    def _build_cu_ti(cls, cuentas, params, qs) -> dict[str, Any]:
        periodo = qs.filter(
            documento__fecha_texto__gte=params.fecha_inicial,
            documento__fecha_texto__lte=params.fecha_final,
        )
        mapa_saldo_ant = cls._mapa_saldo_anterior(cuentas, params, qs)
        mapa_periodo = cls._agrupar_dc(
            periodo, "cuenta_contable_id", "documento__tipo_comprobante_id"
        )

        tipo_ids = {clave[1] for clave in mapa_periodo if clave[1] is not None}
        tipos_cache = {t.id: t for t in TipoComprobante.objects.filter(id__in=tipo_ids)}
        grupos = []
        totales_gen = {"debitos": Decimal("0"), "creditos": Decimal("0")}

        for cuenta in cuentas:
            saldo_ant = mapa_saldo_ant.get(cuenta.id, Decimal("0"))
            tipos = []
            total_deb = Decimal("0")
            total_cred = Decimal("0")
            for clave, valores in sorted(
                mapa_periodo.items(),
                key=lambda x: (x[0][0], x[0][1] or 0),
            ):
                cuenta_id, tipo_id = clave
                if cuenta_id != cuenta.id:
                    continue
                tipo = tipos_cache.get(tipo_id) if tipo_id else None
                codigo = tipo.codigo if tipo else ""
                descripcion = tipo.descripcion if tipo else ""
                tipos.append(
                    {
                        "tipo_codigo": codigo,
                        "tipo_descripcion": descripcion,
                        "debitos": float(valores["debitos"]),
                        "creditos": float(valores["creditos"]),
                    }
                )
                total_deb += valores["debitos"]
                total_cred += valores["creditos"]

            tipos.sort(
                key=lambda t: (t["tipo_descripcion"] or "", t["tipo_codigo"] or "")
            )
            if _cuenta_sin_saldo_ni_movimiento(saldo_ant, total_deb, total_cred):
                continue
            saldo_fin = _saldo_final(saldo_ant, total_deb, total_cred)
            grupos.append(
                {
                    "cuenta_contable": cuenta.cuenta_contable,
                    "descripcion_cuenta": cuenta.descripcion,
                    "saldo_anterior": float(saldo_ant),
                    "tipos": tipos,
                    "total_debitos": float(total_deb),
                    "total_creditos": float(total_cred),
                    "saldo_final": float(saldo_fin),
                }
            )
            totales_gen["debitos"] += total_deb
            totales_gen["creditos"] += total_cred

        return {
            "presentacion": PresentacionSaldosFecha.CUENTA_TIPO,
            "grupos": grupos,
            "totales": {k: float(v) for k, v in totales_gen.items()},
        }

    @classmethod
    def _build_cu_do(cls, cuentas, params, qs) -> dict[str, Any]:
        periodo = qs.filter(
            documento__fecha_texto__gte=params.fecha_inicial,
            documento__fecha_texto__lte=params.fecha_final,
        )
        mapa_saldo_ant = cls._mapa_saldo_anterior(cuentas, params, qs)
        mapa_periodo = cls._agrupar_dc(periodo, "cuenta_contable_id", "documento_id")

        doc_ids = {clave[1] for clave in mapa_periodo if clave[1] is not None}
        docs_cache = {
            d.id: d
            for d in DocumentoCt.objects.filter(id__in=doc_ids).select_related(
                "tipo_comprobante"
            )
        }
        tercero_por_doc: dict[int, Tercero | None] = {}
        for item in periodo.filter(documento_id__in=doc_ids).select_related("tercero"):
            if item.documento_id not in tercero_por_doc and item.tercero_id:
                tercero_por_doc[item.documento_id] = item.tercero
        for doc_id, doc in docs_cache.items():
            if doc_id not in tercero_por_doc and doc.tercero_id:
                tercero_por_doc[doc_id] = doc.tercero
        grupos = []
        totales_gen = {"debitos": Decimal("0"), "creditos": Decimal("0")}

        for cuenta in cuentas:
            saldo_ant = mapa_saldo_ant.get(cuenta.id, Decimal("0"))
            documentos = []
            total_deb = Decimal("0")
            total_cred = Decimal("0")

            claves_cuenta = [
                (cid, did)
                for (cid, did), vals in mapa_periodo.items()
                if cid == cuenta.id
            ]
            claves_cuenta.sort(key=lambda c: c[1])

            for _, doc_id in claves_cuenta:
                valores = mapa_periodo[(cuenta.id, doc_id)]
                doc = docs_cache.get(doc_id)
                if not doc:
                    continue
                tercero = tercero_por_doc.get(doc_id)
                tipo = doc.tipo_comprobante
                documentos.append(
                    {
                        "fecha": doc.fecha_texto,
                        "fecha_display": _fmt_fecha_display(doc.fecha_texto),
                        "tipo_codigo": tipo.codigo if tipo else "",
                        "tipo_descripcion": tipo.descripcion if tipo else "",
                        "prefijo": doc.prefijo,
                        "numero": str(doc.numero_documento),
                        "tercero_descripcion": (
                            (tercero.descripcion or "").strip() if tercero else ""
                        ),
                        "observacion": (doc.observaciones or "").strip(),
                        "debitos": float(valores["debitos"]),
                        "creditos": float(valores["creditos"]),
                    }
                )
                total_deb += valores["debitos"]
                total_cred += valores["creditos"]

            documentos.sort(
                key=lambda d: (
                    d["fecha"] or "",
                    d["tipo_descripcion"] or "",
                    d["prefijo"] or "",
                    d["numero"] or "",
                )
            )
            if _cuenta_sin_saldo_ni_movimiento(saldo_ant, total_deb, total_cred):
                continue
            saldo_fin = _saldo_final(saldo_ant, total_deb, total_cred)
            grupos.append(
                {
                    "cuenta_contable": cuenta.cuenta_contable,
                    "descripcion_cuenta": cuenta.descripcion,
                    "saldo_anterior": float(saldo_ant),
                    "documentos": documentos,
                    "total_debitos": float(total_deb),
                    "total_creditos": float(total_cred),
                    "saldo_final": float(saldo_fin),
                }
            )
            totales_gen["debitos"] += total_deb
            totales_gen["creditos"] += total_cred

        return {
            "presentacion": PresentacionSaldosFecha.CUENTA_DOCUMENTO,
            "grupos": grupos,
            "totales": {k: float(v) for k, v in totales_gen.items()},
        }

    @classmethod
    def _generar_datos(cls, params: SaldosFechaParams) -> dict[str, Any]:
        cuentas = cls._validar_reglas_negocio(params)
        qs = cls._base_items_qs(cuentas, params)
        if params.presentacion == PresentacionSaldosFecha.CUENTA:
            cuerpo = cls._build_cu(cuentas, params, qs)
        elif params.presentacion == PresentacionSaldosFecha.CUENTA_TIPO:
            cuerpo = cls._build_cu_ti(cuentas, params, qs)
        else:
            cuerpo = cls._build_cu_do(cuentas, params, qs)
        cuerpo["sin_datos"] = not cls._informe_tiene_datos(cuerpo, params.presentacion)
        return cuerpo

    @classmethod
    def _etiqueta_presentacion(cls, codigo: str) -> str:
        return PresentacionSaldosFecha.ETIQUETAS.get(codigo, codigo)

    @classmethod
    def _build_filtros_filas(
        cls, params: SaldosFechaParams
    ) -> list[tuple[str, str, str, str]]:
        if params.cuenta_contable_ids:
            total_cuentas = len(params.cuenta_contable_ids)
            cuentas_txt = (
                f"{total_cuentas} cuenta"
                if total_cuentas == 1
                else f"{total_cuentas} cuentas"
            )
        else:
            cuentas_txt = "Todas"
        if params.tercero_ids:
            terceros_sel = Tercero.objects.filter(pk__in=params.tercero_ids).order_by(
                "descripcion"
            )
            total_terceros = terceros_sel.count()
            if total_terceros <= 3:
                terceros_txt = ", ".join(t.descripcion for t in terceros_sel)
            else:
                terceros_txt = f"{total_terceros} terceros"
        else:
            terceros_txt = "Todos"
        return [
            (
                "Fecha inicial",
                _fmt_fecha_display(params.fecha_inicial),
                "Fecha final",
                _fmt_fecha_display(params.fecha_final),
            ),
            (
                "Cuentas contables",
                cuentas_txt,
                "Terceros",
                terceros_txt,
            ),
            (
                "Presentación",
                cls._etiqueta_presentacion(params.presentacion),
                "",
                "",
            ),
        ]

    @classmethod
    def _build_report_context(
        cls, request, params: SaldosFechaParams
    ) -> dict[str, Any]:
        datos = cls._generar_datos(params)
        logo_ctx = DocumentoImpresionService.get_logo_context(request)
        return {
            "empresa": DocumentoImpresionService.get_datos_empresa(request),
            **logo_ctx,
            "fecha_generacion": timezone.localtime(timezone.now()),
            "titulo_informe": TITULO_INFORME_SALDOS_FECHA,
            "subtitulo_informe": (
                f"{_fmt_fecha_display(params.fecha_inicial)} al "
                f"{_fmt_fecha_display(params.fecha_final)}"
            ),
            "filtros_filas": cls._build_filtros_filas(params),
            "params": params,
            **datos,
        }

    @classmethod
    def _filename(cls, params: SaldosFechaParams, ext: str) -> str:
        fi = params.fecha_inicial.replace("-", "")
        ff = params.fecha_final.replace("-", "")
        return f"saldos_fecha_{params.presentacion}_{fi}_{ff}.{ext}"

    @classmethod
    def consultar(cls, user, query_params) -> dict[str, Any]:
        """Genera la respuesta JSON del informe."""
        cls._validate_permission(user)
        params = cls._parse_params(query_params)
        datos = cls._generar_datos(params)
        return {
            "message": "Saldos por fecha",
            "data": {
                "fecha_inicial": params.fecha_inicial,
                "fecha_final": params.fecha_final,
                "cuenta_contable": list(params.cuenta_contable_ids),
                "presentacion": params.presentacion,
                **datos,
            },
        }

    @classmethod
    def build_excel_bundle(cls, request) -> dict[str, Any]:
        """Contexto y nombre de archivo para exportación Excel."""
        cls._validate_permission(request.user)
        params = cls._parse_params(request.query_params)
        ctx = cls._build_report_context(request, params)
        return {"ctx": ctx, "filename": cls._filename(params, "xlsx")}

    @classmethod
    def build_pdf_bundle(cls, request) -> dict[str, Any]:
        """Contexto y nombre de archivo para exportación PDF."""
        cls._validate_permission(request.user)
        params = cls._parse_params(request.query_params)
        ctx = cls._build_report_context(request, params)
        return {"ctx": ctx, "filename_pdf": cls._filename(params, "pdf")}

    @classmethod
    def generar_pdf(cls, request) -> FileResponse:
        """Renderiza la plantilla PDF y devuelve ``FileResponse`` inline."""
        bundle = cls.build_pdf_bundle(request)
        html_string = render_to_string(
            "pdf_templates/saldos_fecha_cuenta.html",
            bundle["ctx"],
        )
        pdf_bytes = HTML(
            string=html_string,
            base_url=(
                request.build_absolute_uri("/")
                if request and hasattr(request, "build_absolute_uri")
                else None
            ),
        ).write_pdf()
        response = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{bundle["filename_pdf"]}"'
        return response
