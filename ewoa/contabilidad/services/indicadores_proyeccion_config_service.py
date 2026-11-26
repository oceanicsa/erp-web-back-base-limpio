"""Configuración de cuentas PUC para proyección de impuestos (tablero indicadores)."""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q

from ewoa.contabilidad.errors.errores_indicadores_contables import (
    IndicadoresDatosInvalidosError,
    IndicadoresPermissionError,
)
from ewoa.contabilidad.models.indicadores_proyeccion_config import (
    IndicadoresProyeccionImpuestoClave,
    IndicadoresProyeccionImpuestoCuenta,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas, TipoCuentaChoices
from ewoa.contabilidad.services.indicadores_contables_constants import (
    PERMISO_CAMBIAR_PROYECCION_CUENTAS,
    PERMISO_VER_INDICADORES,
    PREFIJO_CLASE_COSTOS,
    PREFIJO_CLASE_GASTOS,
    PREFIJO_CLASE_INGRESOS,
    PREFIJO_IVA,
    PREFIJO_IVA_DESCONTABLE,
    PREFIJO_IVA_GENERADO,
    PREFIJO_RETEFUENTE,
)

CACHE_REVISION_KEY = "contabilidad:indicadores:proyeccion_cuentas_rev"

PREFIJOS_POR_CLAVE: dict[str, tuple[str, ...]] = {
    IndicadoresProyeccionImpuestoClave.IVA: (
        *PREFIJO_IVA,
        *PREFIJO_IVA_GENERADO,
        *PREFIJO_IVA_DESCONTABLE,
    ),
    IndicadoresProyeccionImpuestoClave.RETEFUENTE: PREFIJO_RETEFUENTE,
    IndicadoresProyeccionImpuestoClave.RENTA: (
        *PREFIJO_CLASE_INGRESOS,
        *PREFIJO_CLASE_GASTOS,
        *PREFIJO_CLASE_COSTOS,
    ),
}

ETIQUETAS_CLAVE: dict[str, str] = {
    IndicadoresProyeccionImpuestoClave.IVA: "IVA proyectado a pagar",
    IndicadoresProyeccionImpuestoClave.RETEFUENTE: "Retención fuente por pagar",
    IndicadoresProyeccionImpuestoClave.RENTA: "Impuesto de renta proyectado (estimado)",
}


class IndicadoresProyeccionConfigService:
    """Persistencia y resolución de cuentas por impuesto."""

    CLAVES = tuple(PREFIJOS_POR_CLAVE.keys())

    @staticmethod
    def _validar_permiso_lectura(user: AbstractUser | None) -> None:
        if user is None or not getattr(user, "is_authenticated", False):
            raise IndicadoresPermissionError()
        if getattr(user, "is_superuser", False):
            return
        if user.has_perm(PERMISO_VER_INDICADORES):
            return
        raise IndicadoresPermissionError()

    @staticmethod
    def _validar_permiso_escritura(user: AbstractUser | None) -> None:
        if user is None or not getattr(user, "is_authenticated", False):
            raise IndicadoresPermissionError()
        if getattr(user, "is_superuser", False):
            return
        if user.has_perm(PERMISO_CAMBIAR_PROYECCION_CUENTAS):
            return
        raise IndicadoresPermissionError()

    @classmethod
    def revision(cls) -> int:
        return int(cache.get(CACHE_REVISION_KEY, 0) or 0)

    @classmethod
    def bump_revision(cls) -> None:
        cache.set(CACHE_REVISION_KEY, cls.revision() + 1, None)

    @classmethod
    def _q_prefijos(cls, prefijos: tuple[str, ...]) -> Q:
        q = Q()
        for prefijo in prefijos:
            q |= Q(cuenta_contable__startswith=prefijo)
        return q

    @classmethod
    def _cuentas_detalle_por_prefijos(
        cls, prefijos: tuple[str, ...]
    ) -> list[PlanDeCuentas]:
        if not prefijos:
            return []
        return list(
            PlanDeCuentas.objects.filter(
                cls._q_prefijos(prefijos),
                tipo_cuenta=TipoCuentaChoices.DETALLE,
            ).order_by("cuenta_contable")
        )

    @classmethod
    def cuentas_sugeridas_ids(cls, clave: str) -> tuple[int, ...]:
        prefijos = PREFIJOS_POR_CLAVE.get(clave, ())
        return tuple(c.id for c in cls._cuentas_detalle_por_prefijos(prefijos))

    @classmethod
    def cuentas_configuradas_ids(cls, clave: str) -> tuple[int, ...]:
        return tuple(
            IndicadoresProyeccionImpuestoCuenta.objects.filter(clave=clave)
            .order_by("cuenta_contable__cuenta_contable")
            .values_list("cuenta_contable_id", flat=True)
        )

    @classmethod
    def usa_personalizado(cls, clave: str) -> bool:
        return IndicadoresProyeccionImpuestoCuenta.objects.filter(clave=clave).exists()

    @classmethod
    def resolver_cuenta_ids(cls, clave: str) -> tuple[int, ...] | None:
        """None → usar prefijos PUC por defecto; tuple → filtrar por cuentas guardadas."""
        if not cls.usa_personalizado(clave):
            return None
        return cls.cuentas_configuradas_ids(clave)

    @classmethod
    def _serializar_cuenta(cls, cuenta: PlanDeCuentas) -> dict[str, Any]:
        return {
            "id": cuenta.id,
            "codigo": cuenta.cuenta_contable,
            "descripcion": cuenta.descripcion,
            "texto": f"{cuenta.cuenta_contable} - {cuenta.descripcion}",
        }

    @classmethod
    def _item_config(cls, clave: str) -> dict[str, Any]:
        sugeridas = cls._cuentas_detalle_por_prefijos(PREFIJOS_POR_CLAVE[clave])
        seleccionadas = cls.cuentas_configuradas_ids(clave)
        if not seleccionadas:
            seleccionadas = tuple(c.id for c in sugeridas)

        return {
            "clave": clave,
            "label": ETIQUETAS_CLAVE[clave],
            "cuentas_sugeridas": [cls._serializar_cuenta(c) for c in sugeridas],
            "cuenta_ids": list(seleccionadas),
            "usa_personalizado": cls.usa_personalizado(clave),
        }

    @classmethod
    def obtener_config(cls, user: AbstractUser) -> dict[str, Any]:
        cls._validar_permiso_lectura(user)
        items = [cls._item_config(clave) for clave in cls.CLAVES]
        return {
            "message": "Cuentas proyección de impuestos",
            "data": {"items": items},
        }

    @classmethod
    def _validar_clave(cls, clave: str) -> str:
        if clave not in PREFIJOS_POR_CLAVE:
            raise IndicadoresDatosInvalidosError(
                f"La clave de impuesto '{clave}' no es válida.",
                field="clave",
            )
        return clave

    @classmethod
    def _validar_cuenta_ids(cls, cuenta_ids: list[int]) -> list[int]:
        if not isinstance(cuenta_ids, list):
            raise IndicadoresDatosInvalidosError(
                "Debe enviar una lista de IDs de cuentas contables.",
                field="cuenta_ids",
            )
        if not cuenta_ids:
            return []

        unicos = []
        vistos: set[int] = set()
        for raw in cuenta_ids:
            if not isinstance(raw, int) or raw <= 0:
                raise IndicadoresDatosInvalidosError(
                    "Cada cuenta contable debe ser un ID entero positivo.",
                    field="cuenta_ids",
                )
            if raw in vistos:
                continue
            vistos.add(raw)
            unicos.append(raw)

        existentes = set(
            PlanDeCuentas.objects.filter(pk__in=unicos).values_list("pk", flat=True)
        )
        faltantes = [cid for cid in unicos if cid not in existentes]
        if faltantes:
            raise IndicadoresDatosInvalidosError(
                f"Cuentas contables no encontradas: {', '.join(map(str, faltantes))}.",
                field="cuenta_ids",
            )
        return unicos

    @classmethod
    @transaction.atomic
    def guardar_config(
        cls, user: AbstractUser, payload: dict[str, Any]
    ) -> dict[str, Any]:
        cls._validar_permiso_escritura(user)
        clave = cls._validar_clave(str(payload.get("clave", "")).strip())
        cuenta_ids = cls._validar_cuenta_ids(payload.get("cuenta_ids", []))

        IndicadoresProyeccionImpuestoCuenta.objects.filter(clave=clave).delete()

        if cuenta_ids:
            IndicadoresProyeccionImpuestoCuenta.objects.bulk_create(
                [
                    IndicadoresProyeccionImpuestoCuenta(
                        clave=clave,
                        cuenta_contable_id=cid,
                    )
                    for cid in cuenta_ids
                ]
            )

        cls.bump_revision()
        return {
            "message": "Cuentas de proyección de impuestos guardadas",
            "data": cls._item_config(clave),
        }

    @classmethod
    def clasificar_cuentas_iva(
        cls, cuenta_ids: tuple[int, ...]
    ) -> tuple[tuple[int, ...], tuple[int, ...], tuple[int, ...]]:
        generado: list[int] = []
        descontable: list[int] = []
        otros: list[int] = []
        for cuenta in PlanDeCuentas.objects.filter(pk__in=cuenta_ids):
            codigo = cuenta.cuenta_contable or ""
            if any(codigo.startswith(p) for p in PREFIJO_IVA_GENERADO):
                generado.append(cuenta.id)
            elif any(codigo.startswith(p) for p in PREFIJO_IVA_DESCONTABLE):
                descontable.append(cuenta.id)
            elif any(codigo.startswith(p) for p in PREFIJO_IVA):
                otros.append(cuenta.id)
        return tuple(generado), tuple(descontable), tuple(otros)

    @classmethod
    def clasificar_cuentas_renta(
        cls, cuenta_ids: tuple[int, ...]
    ) -> tuple[tuple[int, ...], tuple[int, ...], tuple[int, ...]]:
        ingresos: list[int] = []
        gastos: list[int] = []
        costos: list[int] = []
        for cuenta in PlanDeCuentas.objects.filter(pk__in=cuenta_ids):
            codigo = cuenta.cuenta_contable or ""
            if any(codigo.startswith(p) for p in PREFIJO_CLASE_INGRESOS):
                ingresos.append(cuenta.id)
            elif any(codigo.startswith(p) for p in PREFIJO_CLASE_GASTOS):
                gastos.append(cuenta.id)
            elif any(codigo.startswith(p) for p in PREFIJO_CLASE_COSTOS):
                costos.append(cuenta.id)
        return tuple(ingresos), tuple(gastos), tuple(costos)
