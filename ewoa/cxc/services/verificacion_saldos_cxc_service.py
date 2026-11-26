"""Verificación y corrección de saldos CxC vía funciones PostgreSQL."""

from __future__ import annotations

import logging
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from django.conf import settings
from django.db import DatabaseError, connections, transaction
from django.db.models import Q
from django.utils import timezone

from ewoa.common.models.periodo import Periodo
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.errors.errores_verificacion_saldos_cxc import (
    VerificacionSaldosCxcErrorInesperadoError,
    VerificacionSaldosCxcPeriodoCerradoError,
    VerificacionSaldosCxcPeriodoNoExisteError,
)
from ewoa.cxc.models.verificacion_saldo_cxc import CxcVerificacionSaldoEjecucion

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

logger = logging.getLogger(__name__)


def _max_detalle_ejecucion_persist() -> int:
    return int(getattr(settings, "CXC_VERIFICACION_SALDOS_MAX_DETALLE_ROWS", 200))


def _documentos_con_diferencias(detalle: List[Dict[str, Any]]) -> int:
    return len(
        {d["documento_id"] for d in detalle if d.get("documento_id") is not None}
    )


def _sql_numeric_a_numero(val: Any) -> float:
    if val is None:
        return 0.0
    if isinstance(val, Decimal):
        return float(val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    return float(Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


class VerificacionSaldosCxcService:
    """Expone verificación (detalle) y recálculo opcional de saldos CxC."""

    @staticmethod
    def _parse_documento_ids(data: Dict[str, Any]) -> Optional[List[int]]:
        raw = data.get("documento_ids")
        if raw is None:
            return None
        if not isinstance(raw, list):
            raise CxcCatalogoError(
                code="CXC_VER_SAL_010",
                message="documento_ids debe ser una lista de enteros u omitirse.",
                solution="Envíe una lista numérica o no incluya el campo.",
                field="documento_ids",
            )
        out: List[int] = []
        for x in raw:
            try:
                out.append(int(x))
            except (TypeError, ValueError) as exc:
                raise CxcCatalogoError(
                    code="CXC_VER_SAL_011",
                    message="documento_ids contiene valores no numéricos.",
                    solution="Revise los identificadores enviados.",
                    field="documento_ids",
                ) from exc
        return out

    @staticmethod
    def _parse_modo_corregir(data: Dict[str, Any]) -> bool:
        """
        ``bool(request.data)`` no sirve: en multipart, ``"false"`` es True en Python.
        Acepta bool JSON, 0/1, y cadenas 'true'/'false' (case-insensitive).
        """
        raw = data.get("modo_corregir", None)
        if raw is None:
            return False
        if isinstance(raw, bool):
            return raw
        if type(raw) in (int, float):
            if raw in (0, 0.0):
                return False
            if raw in (1, 1.0):
                return True
            raise CxcCatalogoError(
                code="CXC_VER_SAL_012",
                message="modo_corregir debe ser verdadero o falso (0/1, o true/false).",
                solution="Use JSON boolean o los valores 0/1 (sin comillas).",
                field="modo_corregir",
            )
        s = str(raw).strip().lower()
        if s in ("true", "1", "yes", "y", "si", "sí", "on"):
            return True
        if s in ("false", "0", "no", "n", "off", ""):
            return False
        raise CxcCatalogoError(
            code="CXC_VER_SAL_012",
            message="modo_corregir no pudo interpretarse como booleano.",
            solution="Envíe true/false en JSON, o 0/1, o las cadenas 'true'/'false'.",
            field="modo_corregir",
        )

    @staticmethod
    def _parse_meses_siguientes(data: Dict[str, Any]) -> bool:
        """Si True, procesa el período indicado y los posteriores que existan en ttp_periodo."""
        raw = data.get("meses_siguientes", None)
        if raw is None:
            return False
        if isinstance(raw, bool):
            return raw
        if type(raw) in (int, float):
            if raw in (0, 0.0):
                return False
            if raw in (1, 1.0):
                return True
            raise CxcCatalogoError(
                code="CXC_VER_SAL_014",
                message="meses_siguientes debe ser verdadero o falso (0/1, o true/false).",
                solution="Use JSON boolean o los valores 0/1 (sin comillas).",
                field="meses_siguientes",
            )
        s = str(raw).strip().lower()
        if s in ("true", "1", "yes", "y", "si", "sí", "on"):
            return True
        if s in ("false", "0", "no", "n", "off", ""):
            return False
        raise CxcCatalogoError(
            code="CXC_VER_SAL_014",
            message="meses_siguientes no pudo interpretarse como booleano.",
            solution="Envíe true/false en JSON, o 0/1, o las cadenas 'true'/'false'.",
            field="meses_siguientes",
        )

    @staticmethod
    def _periodos_a_procesar(
        db_alias: str,
        anio: int,
        mes: int,
        *,
        meses_siguientes: bool,
    ) -> List[tuple[int, int]]:
        """
        Períodos a verificar en orden cronológico.
        Con meses_siguientes solo incluye filas existentes en ttp_periodo (omite huecos).
        """
        if not meses_siguientes:
            return [(anio, mes)]
        filas = (
            Periodo.objects.using(db_alias)
            .filter(Q(anio__gt=anio) | Q(anio=anio, mes__gte=mes))
            .order_by("anio", "mes")
            .values_list("anio", "mes")
        )
        return [(int(a), int(m)) for a, m in filas]

    @classmethod
    def _procesar_periodo_en_cursor(
        cls,
        cursor,
        *,
        anio: int,
        mes: int,
        doc_ids: Optional[List[int]],
        modo_corregir: bool,
        user_id: Optional[int],
        empresa_id: Optional[int],
    ) -> tuple[List[Dict[str, Any]], int, int]:
        """Ejecuta detalle + recálculo SQL para un (año, mes)."""
        try:
            cursor.execute(
                """
                SELECT * FROM fn_verificar_saldos_cxc_detalle(
                    %s::INTEGER,
                    %s::INTEGER,
                    %s::BIGINT[]
                )
                """,
                [anio, mes, doc_ids],
            )
            filas_detalle: List[Dict[str, Any]] = []
            for row in cursor.fetchall():
                filas_detalle.append(
                    {
                        "periodo_anio": anio,
                        "periodo_mes": mes,
                        "tipo_linea": row[0],
                        "documento_id": row[1],
                        "clase_documento": row[2],
                        "prefijo": row[3] or "",
                        "numero_documento": row[4],
                        "saldo_registrado": _sql_numeric_a_numero(row[5]),
                        "saldo_calculado": _sql_numeric_a_numero(row[6]),
                        "diferencia": _sql_numeric_a_numero(row[7]),
                        "anio_periodo": row[8],
                        "mes_periodo": row[9],
                    }
                )

            cursor.execute(
                """
                SELECT * FROM fn_verificar_recalcular_saldos_cxc(
                    %s::INTEGER,
                    %s::INTEGER,
                    %s::BIGINT[],
                    %s::BOOLEAN,
                    %s::BIGINT
                )
                """,
                [anio, mes, doc_ids, modo_corregir, user_id],
            )
            res = cursor.fetchone()
            revisados = int(res[0] or 0) if res else 0
            corregidos = int(res[1] or 0) if res else 0
            return filas_detalle, revisados, corregidos
        except DatabaseError as exc:
            cls._raise_mapped_db_error(
                exc,
                empresa_id=empresa_id,
                anio=anio,
                mes=mes,
            )
            raise AssertionError("unreachable")  # pragma: no cover

    @classmethod
    def ejecutar(cls, user: AbstractUser, data: Dict[str, Any]) -> Dict[str, Any]:
        anio = data.get("anio")
        mes = data.get("mes")
        if anio is None or mes is None:
            raise CxcCatalogoError(
                code="CXC_VER_SAL_004",
                message="Los campos anio y mes son obligatorios.",
                solution="Indique el período contable a revisar.",
                field="anio",
            )

        try:
            anio_i = int(anio)
            mes_i = int(mes)
        except (TypeError, ValueError) as exc:
            raise CxcCatalogoError(
                code="CXC_VER_SAL_005",
                message="anio y mes deben ser numéricos enteros.",
                solution="Corrija el cuerpo de la petición.",
                field="anio",
            ) from exc

        if mes_i < 1 or mes_i > 12:
            raise CxcCatalogoError(
                code="CXC_VER_SAL_006",
                message="mes debe estar entre 1 y 12.",
                solution="Indique un mes calendario válido.",
                field="mes",
            )

        anio_max = timezone.localdate().year + 1
        if anio_i < 1900 or anio_i > anio_max:
            raise CxcCatalogoError(
                code="CXC_VER_SAL_013",
                message=f"año debe estar entre 1900 y {anio_max}.",
                solution="Indique un año calendario válido para el período.",
                field="anio",
            )

        modo_corregir = cls._parse_modo_corregir(data)
        meses_siguientes = cls._parse_meses_siguientes(data)
        doc_ids = cls._parse_documento_ids(data)

        empresa = getattr(user, "empresa", None)
        if not empresa:
            raise CxcCatalogoError(
                code="CXC_VER_SAL_007",
                message="Usuario sin empresa asignada.",
                solution="Asocie una empresa al usuario.",
                field="empresa",
            )

        db_alias = get_company_db_name(empresa.id)
        if not db_alias or db_alias not in connections:
            raise CxcCatalogoError(
                code="CXC_VER_SAL_008",
                message="Base de datos de la empresa no disponible.",
                solution="Verifique la configuración multiempresa.",
                field="empresa",
            )

        detalle: List[Dict[str, Any]] = []
        revisados = 0
        corregidos = 0
        periodos_resultado: List[Dict[str, Any]] = []
        empresa_id = getattr(empresa, "id", None)
        user_id = getattr(user, "id", None)

        periodos = cls._periodos_a_procesar(
            db_alias,
            anio_i,
            mes_i,
            meses_siguientes=meses_siguientes,
        )

        with transaction.atomic(using=db_alias):
            with connections[db_alias].cursor() as cursor:
                for per_anio, per_mes in periodos:
                    filas, rev_p, cor_p = cls._procesar_periodo_en_cursor(
                        cursor,
                        anio=per_anio,
                        mes=per_mes,
                        doc_ids=doc_ids,
                        modo_corregir=modo_corregir,
                        user_id=user_id,
                        empresa_id=empresa_id,
                    )
                    detalle.extend(filas)
                    revisados += rev_p
                    corregidos += cor_p
                    periodos_resultado.append(
                        {
                            "anio": per_anio,
                            "mes": per_mes,
                            "documentos_revisados": rev_p,
                            "documentos_corregidos": cor_p,
                            "documentos_con_diferencias": _documentos_con_diferencias(
                                filas
                            ),
                            "detalle": filas,
                        }
                    )

            # Misma transacción que el SQL: si falla la auditoría, se revierten verificación/corrección.
            detalle_persist: List[Dict[str, Any]] = list(detalle)
            detalle_trunc = False
            detalle_cant: Optional[int] = None
            max_detalle = _max_detalle_ejecucion_persist()
            n = len(detalle_persist)
            if n > max_detalle:
                detalle_trunc = True
                detalle_cant = n
                detalle_persist = detalle_persist[:max_detalle]

            ejecucion = CxcVerificacionSaldoEjecucion.objects.using(db_alias).create(
                usuario_id=getattr(user, "id", None),
                anio=anio_i,
                mes=mes_i,
                modo_corregir=modo_corregir,
                documentos_revisados=revisados,
                documentos_corregidos=corregidos,
                filtros_documento_ids=doc_ids,
                detalle=detalle_persist,
                detalle_registros_truncados=detalle_trunc,
                detalle_cantidad_total=detalle_cant,
            )

        docs_con_diff = _documentos_con_diferencias(detalle)

        return {
            "message": (
                "Saldos CxC corregidos"
                if modo_corregir
                else "Verificación de saldos CxC completada"
            ),
            "data": {
                "ejecucion_id": ejecucion.id,
                "anio": anio_i,
                "mes": mes_i,
                "meses_siguientes": meses_siguientes,
                "modo_corregir": modo_corregir,
                "documentos_revisados": revisados,
                "documentos_corregidos": corregidos,
                "documentos_con_diferencias": docs_con_diff,
                "periodos": periodos_resultado,
            },
        }

    @staticmethod
    def _raise_mapped_db_error(
        exc: DatabaseError,
        *,
        empresa_id: Optional[int],
        anio: int,
        mes: int,
    ) -> None:
        error_msg = str(exc).lower()
        if "no existe" in error_msg or "does not exist" in error_msg:
            if "período" in error_msg or "periodo" in error_msg:
                raise VerificacionSaldosCxcPeriodoNoExisteError(
                    anio=anio, mes=mes
                ) from exc
            if "function" in error_msg:
                solucion = (
                    f"Ejecute: python manage.py instalar_triggers_empresa {empresa_id}"
                    if empresa_id
                    else "Ejecute instalar_triggers_empresa con el ID de la empresa."
                )
                raise VerificacionSaldosCxcErrorInesperadoError(
                    mensaje=str(exc),
                    solucion=solucion,
                ) from exc
        if "cerrado" in error_msg or "closed" in error_msg:
            raise VerificacionSaldosCxcPeriodoCerradoError(anio=anio, mes=mes) from exc
        raise VerificacionSaldosCxcErrorInesperadoError(mensaje=str(exc)) from exc
