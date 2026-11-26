"""
Cuentas PUC faltantes al importar saldos contables.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Set, Union

from django.contrib.auth.models import AbstractUser
from django.db import transaction

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_importar_saldos_contabilidad import (
    ImportarSaldosContabilidadError,
)
from ewoa.contabilidad.models.plan_de_cuentas import (
    NaturalezaChoices,
    PlanDeCuentas,
    TipoCuentaChoices,
)
from ewoa.contabilidad.services.plan_de_cuentas_service import PlanDeCuentasService
from ewoa.importer.validacion_importacion import normalizar_identificacion_excel

_CLASES_VALIDAS = frozenset("123456789")
_MIN_LONGITUD_CUENTA_MOVIMIENTO = 6
ERROR_CUENTA_NO_EXISTE = "no_existe"


def _codigo_cuenta_padre(cuenta_contable: str) -> str | None:
    if len(cuenta_contable) == 1:
        return None
    if len(cuenta_contable) == 2:
        return cuenta_contable[:1]
    return cuenta_contable[:-2]


def naturaleza_desde_codigo_cuenta(cuenta_contable: str) -> str:
    clase = (cuenta_contable or "")[0]
    if clase in "2349":
        return NaturalezaChoices.CREDITO
    return NaturalezaChoices.DEBITO


def codigos_ancestros_mayores(cuenta_contable: str) -> List[str]:
    ancestros: List[str] = []
    codigo = cuenta_contable
    while True:
        padre = _codigo_cuenta_padre(codigo)
        if padre is None:
            break
        ancestros.append(padre)
        codigo = padre
    ancestros.reverse()
    return ancestros


def validar_codigo_cuenta_importacion_saldos(
    cuenta_contable: str,
) -> str | None:
    # pylint: disable=too-many-return-statements
    codigo = str(cuenta_contable or "").strip()
    if not codigo:
        return "La cuenta contable es obligatoria."
    if not codigo.isdigit():
        return "La cuenta contable solo puede tener números."
    if codigo[0] not in _CLASES_VALIDAS:
        return "La cuenta contable debe iniciar con un dígito entre 1 y 9."
    longitud = len(codigo)
    if longitud == 1:
        return (
            "La cuenta debe ser de tipo detalle/movimiento (mínimo 6 dígitos) "
            "para importar saldos."
        )
    if longitud < 2 or longitud % 2 != 0:
        return (
            "El número de la cuenta no tiene un formato válido. "
            "Use niveles de 2 en 2 (ejemplo: 110505, 11050501)."
        )
    if longitud < _MIN_LONGITUD_CUENTA_MOVIMIENTO:
        return (
            "La cuenta debe ser de tipo detalle/movimiento (mínimo 6 dígitos) "
            "para importar saldos."
        )
    return None


@dataclass
class CuentaPendienteImportacionSaldos:
    """
    Cuenta aún no persistida; solo para validar filas antes de crear el PUC.
    """

    cuenta_contable: str
    requiere_nit: bool
    requiere_centro_costo: bool
    activo: bool = True
    tipo_cuenta: str = TipoCuentaChoices.DETALLE

    @property
    def es_tipo_detalle(self) -> bool:
        return self.tipo_cuenta == TipoCuentaChoices.DETALLE


@dataclass
class CuentaFaltanteSugerencia:
    cuenta_contable: str
    sugerir_requiere_nit: bool
    sugerir_requiere_centro_costo: bool

    def como_dict(self) -> Dict[str, Any]:
        return {
            "cuenta_contable": self.cuenta_contable,
            "sugerir_requiere_nit": self.sugerir_requiere_nit,
            "sugerir_requiere_centro_costo": self.sugerir_requiere_centro_costo,
        }


def mapa_cuentas_pendientes_desde_definiciones(
    definiciones: List[Dict[str, Any]],
) -> Dict[str, CuentaPendienteImportacionSaldos]:
    pendientes: Dict[str, CuentaPendienteImportacionSaldos] = {}
    for item in definiciones:
        codigo = str(item.get("cuenta_contable", "")).strip()
        if not codigo:
            continue
        pendientes[codigo] = CuentaPendienteImportacionSaldos(
            cuenta_contable=codigo,
            requiere_nit=bool(item.get("requiere_nit")),
            requiere_centro_costo=bool(item.get("requiere_centro_costo")),
        )
    return pendientes


def _fila_tiene_nit(inst: Any) -> bool:
    return bool(
        normalizar_identificacion_excel(getattr(inst, "tercero_identificacion", ""))
    )


def _fila_tiene_centro(inst: Any) -> bool:
    texto = str(getattr(inst, "centro_costo_descripcion", "") or "").strip()
    return bool(texto)


def detectar_cuentas_faltantes_en_archivo(
    instances: List[Any],
) -> List[CuentaFaltanteSugerencia]:
    por_cuenta: Dict[str, Dict[str, bool]] = {}
    codigos: Set[str] = set()
    for inst in instances:
        codigo = str(getattr(inst, "cuenta_contable", "") or "").strip()
        if not codigo:
            continue
        codigos.add(codigo)

    existentes = set(
        PlanDeCuentas.objects.filter(cuenta_contable__in=codigos).values_list(
            "cuenta_contable", flat=True
        )
    )

    for inst in instances:
        codigo = str(getattr(inst, "cuenta_contable", "") or "").strip()
        if not codigo or codigo in existentes:
            continue
        if validar_codigo_cuenta_importacion_saldos(codigo):
            continue
        bucket = por_cuenta.setdefault(
            codigo,
            {"nit": False, "centro": False},
        )
        if _fila_tiene_nit(inst):
            bucket["nit"] = True
        if _fila_tiene_centro(inst):
            bucket["centro"] = True

    return [
        CuentaFaltanteSugerencia(
            cuenta_contable=codigo,
            sugerir_requiere_nit=bucket["nit"],
            sugerir_requiere_centro_costo=bucket["centro"],
        )
        for codigo, bucket in sorted(por_cuenta.items())
    ]


def _descripcion_cuenta_mayor(codigo: str) -> str:
    return f"Cuenta mayor {codigo}"


def _crear_cuenta_mayor_si_falta(
    codigo: str,
    user: AbstractUser,
) -> None:
    if PlanDeCuentas.objects.filter(cuenta_contable=codigo).exists():
        return
    PlanDeCuentasService.adicionar(
        user=user,
        payload={
            "cuenta_contable": codigo,
            "descripcion": _descripcion_cuenta_mayor(codigo),
            "tipo_cuenta": TipoCuentaChoices.MAYOR,
            "naturaleza": naturaleza_desde_codigo_cuenta(codigo),
            "requiere_nit": False,
            "requiere_centro_costo": False,
        },
        validar_permiso=True,
    )


def _mensaje_error_creacion_puc(exc: Union[Exception, BaseException]) -> str:
    if isinstance(exc, ImportarSaldosContabilidadError):
        detail = exc.detail
        if isinstance(detail, dict):
            return str(detail.get("message", ""))
        return str(detail)
    if isinstance(exc, ContabilidadError):
        detail = exc.detail
        if isinstance(detail, dict):
            errors = detail.get("errors")
            if isinstance(errors, list) and errors:
                first = errors[0]
                if isinstance(first, dict) and first.get("message"):
                    return str(first["message"])
            if detail.get("message"):
                return str(detail["message"])
        return str(detail)
    return str(exc)


def _crear_item_definicion_importacion(
    item: Dict[str, Any],
    *,
    user: AbstractUser,
) -> None:
    codigo = str(item.get("cuenta_contable", "")).strip()
    descripcion = str(item.get("descripcion", "")).strip()
    msg_codigo = validar_codigo_cuenta_importacion_saldos(codigo)
    if msg_codigo:
        raise ImportarSaldosContabilidadError(
            code="IMPSAL_016",
            message=msg_codigo,
            solution="Corrija la cuenta en el formulario de creación.",
            field="cuenta_contable",
        )
    if not descripcion:
        raise ImportarSaldosContabilidadError(
            code="IMPSAL_017",
            message=f"La descripción es obligatoria para la cuenta {codigo}.",
            solution="Indique la descripción de la cuenta contable.",
            field="descripcion",
        )

    requiere_nit = bool(item.get("requiere_nit"))
    requiere_centro = bool(item.get("requiere_centro_costo"))

    for ancestro in codigos_ancestros_mayores(codigo):
        _crear_cuenta_mayor_si_falta(ancestro, user)

    if PlanDeCuentas.objects.filter(cuenta_contable=codigo).exists():
        return

    PlanDeCuentasService.adicionar(
        user=user,
        payload={
            "cuenta_contable": codigo,
            "descripcion": descripcion,
            "tipo_cuenta": TipoCuentaChoices.DETALLE,
            "naturaleza": naturaleza_desde_codigo_cuenta(codigo),
            "requiere_nit": requiere_nit,
            "requiere_centro_costo": requiere_centro,
        },
        validar_permiso=True,
    )


@transaction.atomic
def crear_cuentas_desde_definiciones_importacion(
    definiciones: List[Dict[str, Any]],
    *,
    user: AbstractUser,
) -> None:
    ordenadas = sorted(
        definiciones,
        key=lambda item: len(str(item.get("cuenta_contable", "")).strip()),
    )
    for item in ordenadas:
        _crear_item_definicion_importacion(item, user=user)


@transaction.atomic
def crear_cuentas_importacion_saldos_con_errores(
    definiciones: List[Dict[str, Any]],
    *,
    user: AbstractUser,
) -> Dict[str, str]:
    """
    Intenta crear las cuentas del formulario. Si alguna falla, revierte todo
    y devuelve un mapa cuenta_contable → mensaje de error.
    """
    errores: Dict[str, str] = {}
    ordenadas = sorted(
        definiciones,
        key=lambda item: len(str(item.get("cuenta_contable", "")).strip()),
    )
    savepoint_raiz = transaction.savepoint()
    try:
        for item in ordenadas:
            codigo = str(item.get("cuenta_contable", "")).strip() or "?"
            savepoint_item = transaction.savepoint()
            try:
                _crear_item_definicion_importacion(item, user=user)
                transaction.savepoint_commit(savepoint_item)
            except Exception as exc:  # pylint: disable=broad-except
                transaction.savepoint_rollback(savepoint_item)
                errores[codigo] = _mensaje_error_creacion_puc(exc)
        if errores:
            transaction.savepoint_rollback(savepoint_raiz)
        else:
            transaction.savepoint_commit(savepoint_raiz)
    except Exception:
        transaction.savepoint_rollback(savepoint_raiz)
        raise
    return errores


def validar_definiciones_cubren_faltantes(
    faltantes: List[CuentaFaltanteSugerencia],
    definiciones: List[Dict[str, Any]],
) -> None:
    esperados: Set[str] = {s.cuenta_contable for s in faltantes}
    recibidos: Set[str] = {
        str(d.get("cuenta_contable", "")).strip() for d in definiciones
    }
    recibidos.discard("")
    if esperados != recibidos:
        faltan = sorted(esperados - recibidos)
        sobran = sorted(recibidos - esperados)
        partes: List[str] = []
        if faltan:
            partes.append(f"faltan definir: {', '.join(faltan)}")
        if sobran:
            partes.append(
                f"sobran cuentas no usadas en el archivo: {', '.join(sobran)}"
            )
        detalle = "; ".join(partes)
        raise ImportarSaldosContabilidadError(
            code="IMPSAL_018",
            message=(
                "Las cuentas a crear no coinciden con las del archivo."
                + (f" {detalle}." if detalle else "")
            ),
            solution="Complete el formulario para todas las cuentas faltantes.",
            field="cuentas_nuevas",
        )
