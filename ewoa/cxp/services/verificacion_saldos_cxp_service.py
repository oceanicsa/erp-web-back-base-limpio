"""Verificación/corrección de saldos CxP vía función PostgreSQL."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.db import DatabaseError, connections, transaction
from django.utils import timezone

from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.inventory.models.bodega import Bodega


def _sql_numeric_a_numero(val: Any) -> float:
    if val is None:
        return 0.0
    if isinstance(val, Decimal):
        return float(val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    return float(Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


class VerificacionSaldosCxpService:
    """Ejecuta la verificación/corrección de saldos CxP."""

    @staticmethod
    def _parse_bool(raw: Any, *, field: str) -> bool:
        if isinstance(raw, bool):
            return raw
        if type(raw) in (int, float) and raw in (0, 1, 0.0, 1.0):
            return bool(raw)
        if isinstance(raw, str):
            s = raw.strip().lower()
            if s in ("true", "1", "si", "sí", "yes", "on"):
                return True
            if s in ("false", "0", "no", "off"):
                return False
        raise CxpError(
            code="CXP_VER_005",
            message="La opción de corrección no tiene un formato válido.",
            solution="Envía corregir_saldos como true o false.",
            field=field,
        )

    @classmethod
    def _parse_payload(cls, data: dict[str, Any]) -> dict[str, Any]:
        anio = data.get("anio")
        mes = data.get("mes")
        corregir_raw = data.get("corregir_saldos")

        if anio is None:
            raise CxpError(
                code="CXP_VER_001",
                message="Debes indicar el año a verificar.",
                solution="Selecciona el año del período contable.",
                field="anio",
            )
        if mes is None:
            raise CxpError(
                code="CXP_VER_002",
                message="Debes indicar el mes a verificar.",
                solution="Selecciona el mes del período contable.",
                field="mes",
            )
        if corregir_raw is None:
            raise CxpError(
                code="CXP_VER_003",
                message="Debes indicar si deseas corregir los saldos.",
                solution="Envía corregir_saldos en true o false.",
                field="corregir_saldos",
            )

        try:
            anio_i = int(anio)
            mes_i = int(mes)
        except (TypeError, ValueError) as exc:
            raise CxpError(
                code="CXP_VER_004",
                message="El año y el mes deben ser valores numéricos.",
                solution="Corrige los datos e inténtalo nuevamente.",
                field="anio",
            ) from exc

        anio_max = timezone.localdate().year + 1
        if anio_i < 1900 or anio_i > anio_max:
            raise CxpError(
                code="CXP_VER_006",
                message=f"El año debe estar entre 1900 y {anio_max}.",
                solution="Selecciona un año válido.",
                field="anio",
            )
        if mes_i < 1 or mes_i > 12:
            raise CxpError(
                code="CXP_VER_007",
                message="El mes debe estar entre 1 y 12.",
                solution="Selecciona un mes válido.",
                field="mes",
            )

        bodega = data.get("bodega")
        bodega_id: int | None = None
        if bodega not in (None, ""):
            try:
                bodega_id = int(bodega)
            except (TypeError, ValueError) as exc:
                raise CxpError(
                    code="CXP_VER_008",
                    message="La bodega enviada no tiene un formato válido.",
                    solution="Selecciona una bodega válida o no envíes ese filtro.",
                    field="bodega",
                ) from exc

        return {
            "anio": anio_i,
            "mes": mes_i,
            "bodega": bodega_id,
            "corregir_saldos": cls._parse_bool(corregir_raw, field="corregir_saldos"),
            "identificador": str(
                data.get("identificador") or data.get("Identificador") or ""
            ),
        }

    @staticmethod
    def _resolver_db_alias(user) -> str:
        empresa = getattr(user, "empresa", None)
        if not empresa:
            raise CxpError(
                code="CXP_VER_009",
                message="No se encontró la empresa del usuario.",
                solution="Verifique la empresa asociada al usuario e intente nuevamente.",
                field="empresa",
            )
        db_alias = get_company_db_name(empresa.id)
        if not db_alias or db_alias not in connections:
            raise CxpError(
                code="CXP_VER_010",
                message="No se pudo resolver la base de datos de la empresa.",
                solution="Revise la configuración multiempresa e intente nuevamente.",
                field="empresa",
            )
        return db_alias

    @staticmethod
    def _raise_mapped_db_error(exc: DatabaseError) -> None:
        error_msg = str(exc).lower()
        if ("no existe" in error_msg or "does not exist" in error_msg) and (
            "periodo" in error_msg or "período" in error_msg
        ):
            raise CxpError(
                code="CXP_VER_011",
                message="El período indicado no existe.",
                solution="Cree el período antes de ejecutar la verificación de saldos.",
                field="periodo",
                status_code=400,
            ) from exc
        if "cerrado" in error_msg or "closed" in error_msg:
            raise CxpError(
                code="CXP_VER_012",
                message="El período indicado está cerrado.",
                solution="Abra el período antes de ejecutar la verificación de saldos.",
                field="periodo",
                status_code=400,
            ) from exc
        raise CxpError(
            code="CXP_VER_500",
            message="No fue posible ejecutar la verificación de saldos.",
            solution=(
                "Verifica que estén instaladas las funciones SQL de CxP "
                "(instalar_trigger_saldos_cxp e instalar_trigger_verificar_saldos_cxp)."
            ),
            field="saldos",
            status_code=500,
        ) from exc

    @classmethod
    def ejecutar(
        cls,
        *,
        data: dict[str, Any],
        user=None,
    ) -> dict[str, Any]:
        payload = cls._parse_payload(data)
        rows: list[dict[str, Any]] = []
        db_alias = cls._resolver_db_alias(user)
        user_id = getattr(user, "id", None)

        if (
            payload["bodega"] is not None
            and not Bodega.objects.using(db_alias)
            .filter(pk=payload["bodega"], activo=True)
            .exists()
        ):
            raise CxpError(
                code="CXP_VER_013",
                message="La bodega indicada no existe o está inactiva.",
                solution="Seleccione una bodega activa o omita el filtro de bodega.",
                field="bodega",
                status_code=400,
            )

        try:
            with transaction.atomic(using=db_alias):
                with connections[db_alias].cursor() as cursor:
                    cursor.execute(
                        """
                        SELECT * FROM fn_verificar_recalcular_saldos_cxp(
                            %s::INTEGER,
                            %s::INTEGER,
                            %s::BIGINT,
                            %s::BOOLEAN,
                            %s::TEXT,
                            %s::BIGINT
                        )
                        """,
                        [
                            payload["anio"],
                            payload["mes"],
                            payload["bodega"],
                            payload["corregir_saldos"],
                            payload["identificador"],
                            user_id,
                        ],
                    )
                    for row in cursor.fetchall():
                        rows.append(
                            {
                                "anio": int(row[0]),
                                "mes": int(row[1]),
                                "bodega": int(row[2]) if row[2] is not None else None,
                                "bodega_desc": row[3] or "",
                                "obligacion": int(row[4]),
                                "obligacion_prefijo": row[5] or "",
                                "obligacion_numero": (
                                    int(row[6]) if row[6] is not None else None
                                ),
                                "saldo_sistema": _sql_numeric_a_numero(row[7]),
                                "saldo_calculado": _sql_numeric_a_numero(row[8]),
                                "saldo_ajuste": _sql_numeric_a_numero(row[9]),
                            }
                        )
        except DatabaseError as exc:
            cls._raise_mapped_db_error(exc)

        return {
            "message": "Verificación realizada",
            "data": rows,
        }
