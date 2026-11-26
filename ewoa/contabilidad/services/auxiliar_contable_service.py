"""Servicio del informe auxiliar contable (PDF / datos)."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from decimal import Decimal
from io import BytesIO
from typing import Any

from django.db.models import Case, DecimalField, F, Q, Sum, Value, When
from django.db.models.functions import Coalesce
from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils import timezone
from weasyprint import HTML

from ewoa.common.errors.errores_centro_costo import CentroCostoNotFoundError
from ewoa.common.errors.errores_tercero import TerceroNotFoundError
from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.models.tercero import Tercero
from ewoa.contabilidad.errors.errores_contabilidad import PlanDeCuentasNoEncontradaError
from ewoa.contabilidad.errors.errores_informe_auxiliar_contable import (
    AuxiliarContableDatoRequeridoError,
    AuxiliarContablePeriodoRangoInvalidoError,
    AuxiliarContablePermissionError,
    AuxiliarContablePresentacionInvalidaError,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_item import (
    DebitoCreditoChoices,
    DocumentoCtItem,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas, TipoCuentaChoices
from ewoa.contabilidad.models.saldo_contable import SaldoContable
from ewoa.contabilidad.utils.puc_cuenta import (
    expandir_cuentas_detalle,
    filtro_q_cuentas_contables,
)
from ewoa.inventory.mensajes_informes import MENSAJE_INFORME_SIN_DATOS
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.utils.formatters import formato_nit_colombiano
from ewoa.utils.request_parsers import parse_str_param

logger = logging.getLogger(__name__)

_FECHA_FILTRO_RE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")
_DC_FIELD = DecimalField(max_digits=20, decimal_places=2)
_ZERO = Value(Decimal("0"), output_field=_DC_FIELD)

SaldoInicialCache = dict[tuple[int, int | None, int | None], Decimal]


class PresentacionAuxiliar:
    """Códigos del parámetro ``presentacion`` (query string)."""

    CUENTA = "C"
    TERCERO = "N"
    CENTRO_COSTO = "CC"
    TERCERO_CENTRO_COSTO = "NC"
    CENTRO_COSTO_TERCERO = "CN"

    TODAS = frozenset(
        {
            CUENTA,
            TERCERO,
            CENTRO_COSTO,
            TERCERO_CENTRO_COSTO,
            CENTRO_COSTO_TERCERO,
        }
    )

    ETIQUETAS = {
        CUENTA: "Cuenta contable",
        TERCERO: "NIT",
        CENTRO_COSTO: "Centro de costo",
        TERCERO_CENTRO_COSTO: "NIT + centro de costo",
        CENTRO_COSTO_TERCERO: "Centro de costo + NIT",
    }


class TipoSubgrupoAuxiliar:
    """Tipo de subgrupo en la estructura JSON / PDF / Excel."""

    TERCERO = "nit"
    CENTRO_COSTO = "centro"


PRESENTACIONES_VALIDAS = PresentacionAuxiliar.TODAS
PRESENTACION_LABELS = PresentacionAuxiliar.ETIQUETAS


@dataclass(frozen=True)
class AuxiliarContableParams:
    fecha_inicial: str
    fecha_final: str
    presentacion: str
    cuenta_contable_ids: tuple[int, ...]
    tercero_ids: tuple[int, ...]
    centro_costo_ids: tuple[int, ...]


class AuxiliarContableService:
    """Consulta y generación del auxiliar contable."""

    @classmethod
    def _validate_permissions(cls, user) -> None:
        if not user or not user.is_authenticated:
            raise AuxiliarContablePermissionError()
        if not user.has_perm("contabilidad.view_documentoct"):
            raise AuxiliarContablePermissionError()

    @classmethod
    def _parse_int_list(cls, query_params, field: str) -> list[int]:
        if hasattr(query_params, "getlist"):
            raw_values = list(query_params.getlist(field))
            raw_values.extend(query_params.getlist(f"{field}[]"))
        else:
            raw_values = [query_params.get(field, "")]
        result: list[int] = []
        for raw in raw_values:
            if raw is None:
                continue
            for part in str(raw).split(","):
                part = part.strip()
                if not part:
                    continue
                try:
                    result.append(int(part))
                except (TypeError, ValueError):
                    continue
        return list(dict.fromkeys(result))

    @classmethod
    def _parse_fecha_filtro(cls, query_params, field: str) -> str:
        raw = query_params.get(field)
        if raw in (None, ""):
            label = field.replace("_", " ")
            raise AuxiliarContableDatoRequeridoError(
                field=field,
                message=f"Debe indicar {label}.",
                solution=f"Envíe {field} en formato AAAA-MM-DD.",
            )

        coincidencia = _FECHA_FILTRO_RE.match(str(raw).strip())
        if not coincidencia:
            raise AuxiliarContableDatoRequeridoError(
                field=field,
                message=f"El campo {field.replace('_', ' ')} no tiene un formato de fecha válido.",
                solution=f"Envíe {field} en formato AAAA-MM-DD.",
            )

        anio = int(coincidencia.group(1))
        mes = int(coincidencia.group(2))
        dia = int(coincidencia.group(3))
        if not (2000 <= anio <= 2999):
            raise AuxiliarContableDatoRequeridoError(
                field=field,
                message=f"El campo {field.replace('_', ' ')} no es válido.",
                solution=f"Envíe {field} en formato AAAA-MM-DD.",
            )
        if not (1 <= mes <= 13):
            raise AuxiliarContableDatoRequeridoError(
                field=field,
                message=f"El campo {field.replace('_', ' ')} no es válido.",
                solution=f"Envíe {field} en formato AAAA-MM-DD.",
            )
        if not (1 <= dia <= 31):
            raise AuxiliarContableDatoRequeridoError(
                field=field,
                message=f"El campo {field.replace('_', ' ')} no es válido.",
                solution=f"Envíe {field} en formato AAAA-MM-DD.",
            )
        return DocumentoCt.construir_fecha_texto(anio, mes, dia)

    @classmethod
    def parse_params(cls, query_params) -> AuxiliarContableParams:
        fecha_inicial = cls._parse_fecha_filtro(query_params, "fecha_inicial")
        fecha_final = cls._parse_fecha_filtro(query_params, "fecha_final")

        presentacion = (
            (parse_str_param(query_params, "presentacion") or "").strip().upper()
        )
        if presentacion not in PRESENTACIONES_VALIDAS:
            raise AuxiliarContablePresentacionInvalidaError()

        if fecha_inicial > fecha_final:
            raise AuxiliarContablePeriodoRangoInvalidoError()

        return AuxiliarContableParams(
            fecha_inicial=fecha_inicial,
            fecha_final=fecha_final,
            presentacion=presentacion,
            cuenta_contable_ids=tuple(
                cls._parse_int_list(query_params, "cuenta_contable")
            ),
            tercero_ids=tuple(cls._parse_int_list(query_params, "tercero")),
            centro_costo_ids=tuple(cls._parse_int_list(query_params, "centro_costo")),
        )

    @classmethod
    def _validar_ids_bulk(
        cls,
        model,
        ids: tuple[int, ...],
        error_class,
    ) -> None:
        if not ids:
            return
        unicos = set(ids)
        if model.objects.filter(pk__in=unicos).count() != len(unicos):
            raise error_class()

    @classmethod
    def _validar_reglas_negocio(cls, params: AuxiliarContableParams) -> None:
        if params.cuenta_contable_ids:
            cuenta_ids = set(params.cuenta_contable_ids)
            if PlanDeCuentas.objects.filter(pk__in=cuenta_ids).count() != len(
                cuenta_ids
            ):
                raise PlanDeCuentasNoEncontradaError()

        cls._validar_ids_bulk(Tercero, params.tercero_ids, TerceroNotFoundError)
        cls._validar_ids_bulk(
            CentroDeCosto, params.centro_costo_ids, CentroCostoNotFoundError
        )

    @classmethod
    def _resolver_cuentas_movimiento(
        cls, cuenta_ids: tuple[int, ...]
    ) -> list[PlanDeCuentas]:
        """Expande cuentas mayor por prefijo PUC hasta cuentas detalle."""
        return expandir_cuentas_detalle(cuenta_ids)

    @classmethod
    def _ids_cuentas_filtro(cls, params: AuxiliarContableParams) -> list[int]:
        if not params.cuenta_contable_ids:
            return []
        return [
            c.id for c in cls._resolver_cuentas_movimiento(params.cuenta_contable_ids)
        ]

    @classmethod
    def _resolver_cuentas_informe(
        cls,
        params: AuxiliarContableParams,
        saldos: SaldoInicialCache,
        por_cuenta: dict[int, list[DocumentoCtItem]],
    ) -> list[PlanDeCuentas]:
        if params.cuenta_contable_ids:
            detalle_ids = set(cls._ids_cuentas_filtro(params))
            cuenta_ids = set()
            cuenta_ids.update(cid for cid in por_cuenta if cid in detalle_ids)
            cuenta_ids.update(
                cuenta_id
                for (cuenta_id, _, _) in saldos.keys()
                if cuenta_id in detalle_ids
            )
        else:
            cuenta_ids = set(por_cuenta.keys())
            cuenta_ids.update(cuenta_id for cuenta_id, _, _ in saldos.keys())

        if not cuenta_ids:
            return []

        return list(
            PlanDeCuentas.objects.filter(pk__in=cuenta_ids).order_by("cuenta_contable")
        )

    @staticmethod
    def _primer_dia_mes(fecha_texto: str) -> str:
        return f"{fecha_texto[0:4]}-{fecha_texto[5:7]}-01"

    @staticmethod
    def _periodo_desde_fecha(fecha_texto: str) -> tuple[int, int]:
        return int(fecha_texto[0:4]), int(fecha_texto[5:7])

    @staticmethod
    def _fmt_fecha(fecha_texto: str) -> str:
        if not fecha_texto or len(fecha_texto) < 10:
            return fecha_texto or ""
        return f"{fecha_texto[8:10]}/{fecha_texto[5:7]}/{fecha_texto[0:4]}"

    @classmethod
    def _base_items_qs(cls, params: AuxiliarContableParams):
        qs = DocumentoCtItem.objects.filter(documento__anulado=False)
        if params.cuenta_contable_ids:
            qs = qs.filter(filtro_q_cuentas_contables(params.cuenta_contable_ids))
        if params.tercero_ids:
            qs = qs.filter(tercero_id__in=params.tercero_ids)
        if params.centro_costo_ids:
            qs = qs.filter(centro_costo_id__in=params.centro_costo_ids)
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
                "debitos": fila["debitos"] or Decimal("0"),
                "creditos": fila["creditos"] or Decimal("0"),
            }
        return resultado

    @classmethod
    def _filtro_saldos(cls, params: AuxiliarContableParams) -> Q:
        anio, mes = cls._periodo_desde_fecha(params.fecha_inicial)
        filtro = Q(anio=anio, mes=mes)
        if params.cuenta_contable_ids:
            filtro &= Q(cuenta_contable_id__in=cls._ids_cuentas_filtro(params))
        if params.tercero_ids:
            filtro &= Q(tercero_id__in=params.tercero_ids)
        if params.centro_costo_ids:
            filtro &= Q(centro_costo_id__in=params.centro_costo_ids)
        return filtro

    @classmethod
    def _cargar_saldos_iniciales(
        cls, params: AuxiliarContableParams
    ) -> SaldoInicialCache:
        cache: SaldoInicialCache = {}
        filas = (
            SaldoContable.objects.filter(cls._filtro_saldos(params))
            .values("cuenta_contable_id", "tercero_id", "centro_costo_id")
            .annotate(total=Sum("saldo_anterior"))
        )
        apertura_keys: set[tuple[int, int | None, int | None]] = set()
        for fila in filas:
            key = (
                fila["cuenta_contable_id"],
                fila["tercero_id"],
                fila["centro_costo_id"],
            )
            cache[key] = fila["total"] if fila["total"] is not None else Decimal("0")
            apertura_keys.add(key)

        base_qs = cls._base_items_qs(params)
        primer_dia = cls._primer_dia_mes(params.fecha_inicial)

        intra_mes = cls._agrupar_dc(
            base_qs.filter(
                documento__fecha_texto__gte=primer_dia,
                documento__fecha_texto__lt=params.fecha_inicial,
            ),
            "cuenta_contable_id",
            "tercero_id",
            "centro_costo_id",
        )
        for key, valores in intra_mes.items():
            if key in apertura_keys:
                cache[key] = (
                    cache.get(key, Decimal("0"))
                    + valores["debitos"]
                    - valores["creditos"]
                )

        antes_total = cls._agrupar_dc(
            base_qs.filter(documento__fecha_texto__lt=params.fecha_inicial),
            "cuenta_contable_id",
            "tercero_id",
            "centro_costo_id",
        )
        for key, valores in antes_total.items():
            if key not in apertura_keys:
                cache[key] = valores["debitos"] - valores["creditos"]

        return cache

    @staticmethod
    def _aplica_filtro_tercero(
        params: AuxiliarContableParams, tercero_id: int | None
    ) -> bool:
        if not params.tercero_ids:
            return True
        return tercero_id in params.tercero_ids

    @staticmethod
    def _aplica_filtro_centro(
        params: AuxiliarContableParams, centro_id: int | None
    ) -> bool:
        if not params.centro_costo_ids:
            return True
        return centro_id in params.centro_costo_ids

    @classmethod
    def _saldo_anterior(
        cls,
        saldos: SaldoInicialCache,
        *,
        cuenta_id: int,
        params: AuxiliarContableParams,
        tercero_id: int | None = None,
        centro_costo_id: int | None = None,
        tercero_null: bool = False,
        centro_null: bool = False,
    ) -> Decimal:
        total = Decimal("0")
        for (cid, tid, ccid), valor in saldos.items():
            if cid != cuenta_id:
                continue
            if tercero_null:
                if tid is not None:
                    continue
            elif tercero_id is not None:
                if tid != tercero_id:
                    continue
            if centro_null:
                if ccid is not None:
                    continue
            elif centro_costo_id is not None:
                if ccid != centro_costo_id:
                    continue
            total += valor
        return total

    @classmethod
    def _terceros_cuenta_desde_saldos(
        cls,
        saldos: SaldoInicialCache,
        cuenta_id: int,
        params: AuxiliarContableParams,
    ) -> set[int | None]:
        terceros: set[int | None] = set()
        for (cid, tid, _), valor in saldos.items():
            if cid != cuenta_id or valor == 0:
                continue
            if cls._aplica_filtro_tercero(params, tid):
                terceros.add(tid)
        return terceros

    @classmethod
    def _centros_cuenta_desde_saldos(
        cls,
        saldos: SaldoInicialCache,
        cuenta_id: int,
        params: AuxiliarContableParams,
    ) -> set[int | None]:
        centros: set[int | None] = set()
        for (cid, _, ccid), valor in saldos.items():
            if cid != cuenta_id or valor == 0:
                continue
            if cls._aplica_filtro_centro(params, ccid):
                centros.add(ccid)
        return centros

    @classmethod
    def _pares_tercero_centro_desde_saldos(
        cls,
        saldos: SaldoInicialCache,
        cuenta_id: int,
        params: AuxiliarContableParams,
        *,
        tercero_id: int | None = None,
    ) -> set[tuple[int | None, int | None]]:
        pares: set[tuple[int | None, int | None]] = set()
        for (cid, tid, ccid), valor in saldos.items():
            if cid != cuenta_id or valor == 0:
                continue
            if tercero_id is not None and tid != tercero_id:
                continue
            if not cls._aplica_filtro_tercero(params, tid):
                continue
            if not cls._aplica_filtro_centro(params, ccid):
                continue
            pares.add((tid, ccid))
        return pares

    @classmethod
    def _terceros_map(cls, tercero_ids: set[int | None]) -> dict[int, Tercero]:
        ids = [tid for tid in tercero_ids if tid is not None]
        if not ids:
            return {}
        return {t.id: t for t in Tercero.objects.filter(id__in=ids)}

    @classmethod
    def _centros_map(cls, centro_ids: set[int | None]) -> dict[int, CentroDeCosto]:
        ids = [cid for cid in centro_ids if cid is not None]
        if not ids:
            return {}
        return {c.id: c for c in CentroDeCosto.objects.filter(id__in=ids)}

    @classmethod
    def _sum_saldo_anterior(
        cls,
        *,
        cuenta_id: int,
        params: AuxiliarContableParams,
        saldos: SaldoInicialCache,
        tercero_id: int | None = None,
        centro_costo_id: int | None = None,
        tercero_null: bool = False,
        centro_null: bool = False,
    ) -> Decimal:
        return cls._saldo_anterior(
            saldos,
            cuenta_id=cuenta_id,
            params=params,
            tercero_id=tercero_id,
            centro_costo_id=centro_costo_id,
            tercero_null=tercero_null,
            centro_null=centro_null,
        )

    @classmethod
    def _query_movimientos(cls, params: AuxiliarContableParams):
        qs = (
            cls._base_items_qs(params)
            .filter(
                documento__fecha_texto__gte=params.fecha_inicial,
                documento__fecha_texto__lte=params.fecha_final,
            )
            .select_related(
                "documento",
                "documento__tipo_comprobante",
                "cuenta_contable",
                "tercero",
                "centro_costo",
            )
            .order_by(
                "cuenta_contable__cuenta_contable",
                "documento__fecha_texto",
                "documento_id",
                "numero_item",
            )
        )
        return qs

    @staticmethod
    def _item_debito_credito(item: DocumentoCtItem) -> tuple[Decimal, Decimal]:
        if item.es_debito():
            return item.valor_movimiento, Decimal("0")
        return Decimal("0"), item.valor_movimiento

    @staticmethod
    def _movimiento_row(item: DocumentoCtItem, saldo_final: Decimal) -> dict[str, Any]:
        debitos, creditos = AuxiliarContableService._item_debito_credito(item)
        doc = item.documento
        tipo = doc.tipo_comprobante
        observacion = (item.observaciones or doc.observaciones or "").strip()
        return {
            "fecha": doc.fecha_texto,
            "tipo_documento": getattr(tipo, "codigo", ""),
            "numero": f"{doc.prefijo}-{doc.numero_documento}",
            "observacion": observacion,
            "debitos": debitos,
            "creditos": creditos,
            "saldo_final": saldo_final,
        }

    @staticmethod
    def _tercero_etiqueta(tercero: Tercero | None) -> tuple[str, str]:
        if tercero is None:
            return "", "Sin tercero"
        nit = formato_nit_colombiano(tercero.identificacion)
        return nit, tercero.descripcion

    @staticmethod
    def _centro_etiqueta(centro) -> str:
        if centro is None:
            return "Sin centro de costo"
        return centro.descripcion

    @classmethod
    def _aplicar_movimientos(
        cls,
        items: list[DocumentoCtItem],
        saldo_inicial: Decimal,
    ) -> tuple[list[dict[str, Any]], Decimal]:
        saldo = saldo_inicial
        filas: list[dict[str, Any]] = []
        for item in items:
            debitos, creditos = cls._item_debito_credito(item)
            saldo += debitos - creditos
            filas.append(cls._movimiento_row(item, saldo))
        return filas, saldo

    @staticmethod
    def _totales_bloque(
        filas: list[dict[str, Any]], saldo_inicial: Decimal
    ) -> dict[str, Decimal]:
        debitos = sum((f.get("debitos") or Decimal("0")) for f in filas)
        creditos = sum((f.get("creditos") or Decimal("0")) for f in filas)
        saldo_final = filas[-1]["saldo_final"] if filas else saldo_inicial
        return {
            "debitos": debitos,
            "creditos": creditos,
            "saldo_final": saldo_final,
        }

    @classmethod
    def _build_cuenta_c(
        cls,
        cuenta: PlanDeCuentas,
        items: list[DocumentoCtItem],
        params: AuxiliarContableParams,
        saldos: SaldoInicialCache,
    ) -> dict[str, Any]:
        saldo_inicial = cls._sum_saldo_anterior(
            cuenta_id=cuenta.pk, params=params, saldos=saldos
        )
        filas, _ = cls._aplicar_movimientos(items, saldo_inicial)
        return {
            "codigo": cuenta.cuenta_contable,
            "descripcion": cuenta.descripcion,
            "saldo_inicial": saldo_inicial,
            "movimientos": filas,
            "subgrupos": [],
            "totales": cls._totales_bloque(filas, saldo_inicial),
        }

    @classmethod
    def _build_cuenta_n(
        cls,
        cuenta: PlanDeCuentas,
        items: list[DocumentoCtItem],
        params: AuxiliarContableParams,
        saldos: SaldoInicialCache,
    ) -> dict[str, Any]:
        saldo_inicial_cuenta = cls._sum_saldo_anterior(
            cuenta_id=cuenta.pk, params=params, saldos=saldos
        )
        grupos: dict[int | None, list[DocumentoCtItem]] = {}
        for item in items:
            grupos.setdefault(item.tercero_id, []).append(item)

        tercero_ids = set(grupos.keys()) | cls._terceros_cuenta_desde_saldos(
            saldos, cuenta.pk, params
        )
        terceros_map = cls._terceros_map(tercero_ids)

        subgrupos = []
        for tercero_id in sorted(tercero_ids, key=lambda tid: (tid is None, tid or 0)):
            grupo_items = grupos.get(tercero_id, [])
            tercero = (
                grupo_items[0].tercero if grupo_items else terceros_map.get(tercero_id)
            )
            nit, descripcion = cls._tercero_etiqueta(tercero)
            saldo_ini = cls._sum_saldo_anterior(
                cuenta_id=cuenta.pk,
                params=params,
                saldos=saldos,
                tercero_id=tercero_id,
                tercero_null=tercero_id is None,
            )
            filas, _ = cls._aplicar_movimientos(grupo_items, saldo_ini)
            subgrupos.append(
                {
                    "tipo": TipoSubgrupoAuxiliar.TERCERO,
                    "nit": nit,
                    "descripcion": descripcion,
                    "saldo_inicial": saldo_ini,
                    "movimientos": filas,
                    "subgrupos": [],
                }
            )

        return {
            "codigo": cuenta.cuenta_contable,
            "descripcion": cuenta.descripcion,
            "saldo_inicial": saldo_inicial_cuenta,
            "movimientos": [],
            "subgrupos": subgrupos,
        }

    @classmethod
    def _build_cuenta_cc(
        cls,
        cuenta: PlanDeCuentas,
        items: list[DocumentoCtItem],
        params: AuxiliarContableParams,
        saldos: SaldoInicialCache,
    ) -> dict[str, Any]:
        saldo_inicial_cuenta = cls._sum_saldo_anterior(
            cuenta_id=cuenta.pk, params=params, saldos=saldos
        )
        grupos: dict[int | None, list[DocumentoCtItem]] = {}
        for item in items:
            grupos.setdefault(item.centro_costo_id, []).append(item)

        centro_ids = set(grupos.keys()) | cls._centros_cuenta_desde_saldos(
            saldos, cuenta.pk, params
        )
        centros_map = cls._centros_map(centro_ids)

        subgrupos = []
        for centro_id in sorted(centro_ids, key=lambda cid: (cid is None, cid or 0)):
            grupo_items = grupos.get(centro_id, [])
            centro = (
                grupo_items[0].centro_costo
                if grupo_items
                else centros_map.get(centro_id)
            )
            descripcion = cls._centro_etiqueta(centro)
            saldo_ini = cls._sum_saldo_anterior(
                cuenta_id=cuenta.pk,
                params=params,
                saldos=saldos,
                centro_costo_id=centro_id,
                centro_null=centro_id is None,
            )
            filas, _ = cls._aplicar_movimientos(grupo_items, saldo_ini)
            subgrupos.append(
                {
                    "tipo": TipoSubgrupoAuxiliar.CENTRO_COSTO,
                    "descripcion": descripcion,
                    "saldo_inicial": saldo_ini,
                    "movimientos": filas,
                    "subgrupos": [],
                }
            )

        return {
            "codigo": cuenta.cuenta_contable,
            "descripcion": cuenta.descripcion,
            "saldo_inicial": saldo_inicial_cuenta,
            "movimientos": [],
            "subgrupos": subgrupos,
        }

    @classmethod
    def _build_cuenta_tercero_centro_costo(
        cls,
        cuenta: PlanDeCuentas,
        items: list[DocumentoCtItem],
        params: AuxiliarContableParams,
        saldos: SaldoInicialCache,
    ) -> dict[str, Any]:
        saldo_inicial_cuenta = cls._sum_saldo_anterior(
            cuenta_id=cuenta.pk, params=params, saldos=saldos
        )
        por_nit: dict[int | None, list[DocumentoCtItem]] = {}
        for item in items:
            por_nit.setdefault(item.tercero_id, []).append(item)

        tercero_ids = set(por_nit.keys()) | cls._terceros_cuenta_desde_saldos(
            saldos, cuenta.pk, params
        )
        terceros_map = cls._terceros_map(tercero_ids)

        subgrupos_nit = []
        for tercero_id in sorted(tercero_ids, key=lambda tid: (tid is None, tid or 0)):
            items_nit = por_nit.get(tercero_id, [])
            tercero = (
                items_nit[0].tercero if items_nit else terceros_map.get(tercero_id)
            )
            nit, descripcion = cls._tercero_etiqueta(tercero)
            saldo_ini_nit = cls._sum_saldo_anterior(
                cuenta_id=cuenta.pk,
                params=params,
                saldos=saldos,
                tercero_id=tercero_id,
                tercero_null=tercero_id is None,
            )
            por_centro: dict[int | None, list[DocumentoCtItem]] = {}
            for item in items_nit:
                por_centro.setdefault(item.centro_costo_id, []).append(item)

            centro_ids = set(por_centro.keys()) | {
                ccid
                for _, ccid in cls._pares_tercero_centro_desde_saldos(
                    saldos, cuenta.pk, params, tercero_id=tercero_id
                )
            }
            centros_map = cls._centros_map(centro_ids)

            subgrupos_centro = []
            for centro_id in sorted(
                centro_ids, key=lambda cid: (cid is None, cid or 0)
            ):
                items_centro = por_centro.get(centro_id, [])
                centro = (
                    items_centro[0].centro_costo
                    if items_centro
                    else centros_map.get(centro_id)
                )
                saldo_ini = cls._sum_saldo_anterior(
                    cuenta_id=cuenta.pk,
                    params=params,
                    saldos=saldos,
                    tercero_id=tercero_id,
                    tercero_null=tercero_id is None,
                    centro_costo_id=centro_id,
                    centro_null=centro_id is None,
                )
                filas, _ = cls._aplicar_movimientos(items_centro, saldo_ini)
                subgrupos_centro.append(
                    {
                        "tipo": TipoSubgrupoAuxiliar.CENTRO_COSTO,
                        "descripcion": cls._centro_etiqueta(centro),
                        "saldo_inicial": saldo_ini,
                        "movimientos": filas,
                        "subgrupos": [],
                    }
                )

            subgrupos_nit.append(
                {
                    "tipo": TipoSubgrupoAuxiliar.TERCERO,
                    "nit": nit,
                    "descripcion": descripcion,
                    "saldo_inicial": saldo_ini_nit,
                    "movimientos": [],
                    "subgrupos": subgrupos_centro,
                }
            )

        return {
            "codigo": cuenta.cuenta_contable,
            "descripcion": cuenta.descripcion,
            "saldo_inicial": saldo_inicial_cuenta,
            "movimientos": [],
            "subgrupos": subgrupos_nit,
        }

    @classmethod
    def _build_cuenta_centro_costo_tercero(
        cls,
        cuenta: PlanDeCuentas,
        items: list[DocumentoCtItem],
        params: AuxiliarContableParams,
        saldos: SaldoInicialCache,
    ) -> dict[str, Any]:
        saldo_inicial_cuenta = cls._sum_saldo_anterior(
            cuenta_id=cuenta.pk, params=params, saldos=saldos
        )
        por_centro: dict[int | None, list[DocumentoCtItem]] = {}
        for item in items:
            por_centro.setdefault(item.centro_costo_id, []).append(item)

        centro_ids = set(por_centro.keys()) | cls._centros_cuenta_desde_saldos(
            saldos, cuenta.pk, params
        )
        centros_map = cls._centros_map(centro_ids)

        subgrupos_centro = []
        for centro_id in sorted(centro_ids, key=lambda cid: (cid is None, cid or 0)):
            items_centro = por_centro.get(centro_id, [])
            centro = (
                items_centro[0].centro_costo
                if items_centro
                else centros_map.get(centro_id)
            )
            saldo_ini_centro = cls._sum_saldo_anterior(
                cuenta_id=cuenta.pk,
                params=params,
                saldos=saldos,
                centro_costo_id=centro_id,
                centro_null=centro_id is None,
            )
            por_nit: dict[int | None, list[DocumentoCtItem]] = {}
            for item in items_centro:
                por_nit.setdefault(item.tercero_id, []).append(item)

            tercero_ids = set(por_nit.keys()) | {
                tid
                for tid, ccid in cls._pares_tercero_centro_desde_saldos(
                    saldos, cuenta.pk, params
                )
                if ccid == centro_id
            }
            terceros_map = cls._terceros_map(tercero_ids)

            subgrupos_nit = []
            for tercero_id in sorted(
                tercero_ids, key=lambda tid: (tid is None, tid or 0)
            ):
                items_nit = por_nit.get(tercero_id, [])
                tercero = (
                    items_nit[0].tercero if items_nit else terceros_map.get(tercero_id)
                )
                nit, descripcion = cls._tercero_etiqueta(tercero)
                saldo_ini = cls._sum_saldo_anterior(
                    cuenta_id=cuenta.pk,
                    params=params,
                    saldos=saldos,
                    tercero_id=tercero_id,
                    tercero_null=tercero_id is None,
                    centro_costo_id=centro_id,
                    centro_null=centro_id is None,
                )
                filas, _ = cls._aplicar_movimientos(items_nit, saldo_ini)
                subgrupos_nit.append(
                    {
                        "tipo": TipoSubgrupoAuxiliar.TERCERO,
                        "nit": nit,
                        "descripcion": descripcion,
                        "saldo_inicial": saldo_ini,
                        "movimientos": filas,
                        "subgrupos": [],
                    }
                )

            subgrupos_centro.append(
                {
                    "tipo": TipoSubgrupoAuxiliar.CENTRO_COSTO,
                    "descripcion": cls._centro_etiqueta(centro),
                    "saldo_inicial": saldo_ini_centro,
                    "movimientos": [],
                    "subgrupos": subgrupos_nit,
                }
            )

        return {
            "codigo": cuenta.cuenta_contable,
            "descripcion": cuenta.descripcion,
            "saldo_inicial": saldo_inicial_cuenta,
            "movimientos": [],
            "subgrupos": subgrupos_centro,
        }

    @classmethod
    def _build_cuenta(
        cls,
        cuenta: PlanDeCuentas,
        items: list[DocumentoCtItem],
        params: AuxiliarContableParams,
        saldos: SaldoInicialCache,
    ) -> dict[str, Any]:
        builders = {
            PresentacionAuxiliar.CUENTA: cls._build_cuenta_c,
            PresentacionAuxiliar.TERCERO: cls._build_cuenta_n,
            PresentacionAuxiliar.CENTRO_COSTO: cls._build_cuenta_cc,
            PresentacionAuxiliar.TERCERO_CENTRO_COSTO: cls._build_cuenta_tercero_centro_costo,
            PresentacionAuxiliar.CENTRO_COSTO_TERCERO: cls._build_cuenta_centro_costo_tercero,
        }
        return builders[params.presentacion](cuenta, items, params, saldos)

    @classmethod
    def calcular_datos(cls, params: AuxiliarContableParams) -> dict[str, Any]:
        saldos = cls._cargar_saldos_iniciales(params)
        por_cuenta: dict[int, list[DocumentoCtItem]] = {}
        for item in cls._query_movimientos(params).iterator():
            por_cuenta.setdefault(item.cuenta_contable_id, []).append(item)

        cuentas = cls._resolver_cuentas_informe(params, saldos, por_cuenta)

        bloques = [
            cls._build_cuenta(cuenta, por_cuenta.get(cuenta.pk, []), params, saldos)
            for cuenta in cuentas
        ]

        return {
            "fecha_inicial": params.fecha_inicial,
            "fecha_final": params.fecha_final,
            "presentacion": params.presentacion,
            "cuentas": bloques,
            "sin_datos": len(bloques) == 0,
        }

    @classmethod
    def build_report_context(cls, request) -> dict[str, Any]:
        cls._validate_permissions(request.user)
        params = cls.parse_params(request.query_params)
        cls._validar_reglas_negocio(params)
        datos = cls.calcular_datos(params)
        empresa = DocumentoImpresionService.get_datos_empresa(request) or {}
        logo_base64 = DocumentoImpresionService.get_logo(request)

        return {
            **datos,
            "empresa": empresa,
            "logo_base64": logo_base64,
            "titulo_informe": "Auxiliar contable",
            "fecha_generacion": timezone.now(),
            "filtros": {
                "fecha_desde": cls._fmt_fecha(params.fecha_inicial),
                "fecha_hasta": cls._fmt_fecha(params.fecha_final),
                "presentacion": PRESENTACION_LABELS[params.presentacion],
                "presentacion_codigo": params.presentacion,
            },
            "mensaje_sin_datos": MENSAJE_INFORME_SIN_DATOS,
        }

    @classmethod
    def consultar(cls, request) -> dict[str, Any]:
        ctx = cls.build_report_context(request)
        return {
            "fecha_inicial": ctx["fecha_inicial"],
            "fecha_final": ctx["fecha_final"],
            "presentacion": ctx["presentacion"],
            "cuentas": ctx["cuentas"],
            "sin_datos": ctx["sin_datos"],
        }

    @classmethod
    def generar_pdf(cls, request) -> FileResponse:
        ctx = cls.build_report_context(request)
        try:
            html_string = render_to_string("pdf_templates/auxiliar_contable.html", ctx)
            pdf_bytes = HTML(
                string=html_string,
                base_url=request.build_absolute_uri("/"),
            ).write_pdf()
        except Exception as exc:  # noqa: BLE001
            logger.exception("Error generando PDF auxiliar contable: %s", exc)
            raise

        fi = ctx["fecha_inicial"]
        ff = ctx["fecha_final"]
        fname = (
            f"auxiliar_contable_{fi.replace('-', '')}_"
            f"{ff.replace('-', '')}_{ctx['presentacion']}.pdf"
        )
        resp = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        resp["Content-Disposition"] = f'inline; filename="{fname}"'
        return resp

    @classmethod
    def build_bundle(cls, request) -> dict[str, Any]:
        ctx = cls.build_report_context(request)
        fi = ctx["fecha_inicial"]
        ff = ctx["fecha_final"]
        filename_pdf = (
            f"auxiliar_contable_{fi.replace('-', '')}_"
            f"{ff.replace('-', '')}_{ctx['presentacion']}.pdf"
        )
        return {"ctx": ctx, "filename_pdf": filename_pdf}
