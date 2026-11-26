"""Normaliza y filtra la respuesta de Nefer. No aplica reglas de negocio."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from ewoa.core.services.parametrizacion_agente.catalogo import CATALOGO
from ewoa.ia.errors.errores_ia import IaContratoMicroservicioError
from ewoa.inventory.models.forma_pago import ValoresMetodoDePagoDian

_METODOS_PAGO = {int(item.value) for item in ValoresMetodoDePagoDian}


def normalizar_respuesta(data: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise IaContratoMicroservicioError(
            motivo="la respuesta de parametrización no es un objeto"
        )
    message = str(data.get("message") or "").strip()
    if not message:
        raise IaContratoMicroservicioError(
            motivo="la respuesta de parametrización requiere message"
        )
    return {
        "message": message,
        "extractions": _normalizar_extracciones(data.get("extractions")),
        "proposed_actions": _normalizar_acciones(data.get("proposed_actions")),
        "requires_confirmation": bool(data.get("requires_confirmation")),
        "listo_para_resumen": bool(data.get("listo_para_resumen")),
        "confirma_pendiente": bool(data.get("confirma_pendiente")),
    }


def filtrar_acciones(
    acciones: list[dict[str, Any]],
    extracciones: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Descarta whitelist inválida y slots con confianza baja."""
    slots_bajos = {
        item["slot"] for item in extracciones if item["confidence"] == "low"
    }
    validas: list[dict[str, Any]] = []
    avisos: list[str] = []
    for accion in acciones:
        spec = CATALOGO.get(accion["action"])
        if spec is None:
            avisos.append("accion_fuera_de_whitelist")
            continue
        if spec["slot"] in slots_bajos:
            avisos.append("confianza_baja")
            continue
        params, error = _params_limpios(spec, accion.get("params") or {})
        if error:
            avisos.append(error)
            continue
        validas.append({"action": accion["action"], "params": params})
    return validas, avisos


def resolver_tarifas_inc(
    acciones: list[dict[str, Any]],
    tarifas: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    """El porcentaje lo propone Nefer; el id lo resuelve el catálogo del tenant."""
    salida: list[dict[str, Any]] = []
    avisos: list[str] = []
    for accion in acciones:
        if accion["action"] != "actualizar_responsable_inc":
            salida.append(accion)
            continue
        resuelta, aviso = _resolver_inc(accion, tarifas)
        if aviso:
            avisos.append(aviso)
        if resuelta is not None:
            salida.append(resuelta)
    return salida, avisos


def acciones_iguales(
    izquierda: list[dict[str, Any]], derecha: list[dict[str, Any]]
) -> bool:
    return _firma(izquierda) == _firma(derecha)


def _normalizar_extracciones(raw: Any) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise IaContratoMicroservicioError(motivo="extractions debe ser una lista")
    salida = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        slot = str(item.get("slot") or "").strip()
        confidence = str(item.get("confidence") or "").strip().lower()
        if not slot or confidence not in {"high", "low"}:
            continue
        salida.append(
            {
                "slot": slot,
                "value": item.get("value"),
                "confidence": confidence,
            }
        )
    return salida


def _normalizar_acciones(raw: Any) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise IaContratoMicroservicioError(
            motivo="proposed_actions debe ser una lista"
        )
    salida = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        nombre = str(item.get("action") or "").strip()
        params = item.get("params") if isinstance(item.get("params"), dict) else {}
        if nombre:
            salida.append({"action": nombre, "params": params})
    return salida


def _params_limpios(
    spec: dict[str, Any], params: dict[str, Any]
) -> tuple[dict[str, Any], str | None]:
    tipos: dict[str, str] = spec["tipos"]
    limpios: dict[str, Any] = {}
    for clave, tipo in tipos.items():
        if clave not in params or params[clave] is None:
            continue
        valor, ok = _coercer(tipo, params[clave])
        if not ok:
            return {}, "parametro_invalido"
        limpios[clave] = valor
    for requerido in spec.get("requeridos") or ():
        if requerido not in limpios:
            return {}, "parametro_requerido"
    if (
        spec.get("action_name") == "actualizar_responsable_inc"
        or spec["slot"] == "responsable_inc"
    ):
        if limpios.get("responsable_inc") is True and not (
            "tarifa_inc_id" in limpios or "porcentaje" in limpios
        ):
            return {}, "inc_sin_tarifa"
    return limpios, None


def _coercer(tipo: str, valor: Any) -> tuple[Any, bool]:
    if tipo == "bool":
        if isinstance(valor, bool):
            return valor, True
        return None, False
    if tipo == "str":
        texto = str(valor).strip()
        return (texto, True) if texto else (None, False)
    if tipo == "int":
        if isinstance(valor, bool):
            return None, False
        try:
            return int(valor), True
        except (TypeError, ValueError):
            return None, False
    if tipo == "numero":
        try:
            return str(Decimal(str(valor))), True
        except (InvalidOperation, ValueError):
            return None, False
    if tipo == "vendedores":
        return _lista_vendedores(valor)
    if tipo == "formas_pago":
        return _lista_formas(valor)
    return None, False


def _lista_vendedores(valor: Any) -> tuple[Any, bool]:
    if not isinstance(valor, list) or not valor:
        return None, False
    salida = []
    for item in valor:
        if not isinstance(item, dict):
            return None, False
        nombre = str(item.get("nombre") or "").strip()
        if not nombre:
            return None, False
        limpio = {"nombre": nombre}
        for campo in ("identificacion", "email", "telefono"):
            texto = str(item.get(campo) or "").strip()
            if texto:
                limpio[campo] = texto
        salida.append(limpio)
    return salida, True


def _lista_formas(valor: Any) -> tuple[Any, bool]:
    if not isinstance(valor, list) or not valor:
        return None, False
    salida = []
    for item in valor:
        if not isinstance(item, dict):
            return None, False
        descripcion = str(item.get("descripcion") or "").strip()
        if not descripcion:
            return None, False
        try:
            metodo = int(item.get("metodo_pago_dian"))
        except (TypeError, ValueError):
            return None, False
        if metodo not in _METODOS_PAGO:
            return None, False
        salida.append(
            {"descripcion": descripcion, "metodo_pago_dian": metodo}
        )
    return salida, True


def _resolver_inc(
    accion: dict[str, Any], tarifas: list[dict[str, Any]]
) -> tuple[dict[str, Any] | None, str | None]:
    params = dict(accion["params"])
    if params.get("responsable_inc") is not True:
        params.pop("tarifa_inc_id", None)
        params.pop("porcentaje", None)
        return {"action": accion["action"], "params": params}, None
    if "tarifa_inc_id" in params:
        try:
            tarifa_id = int(params["tarifa_inc_id"])
        except (TypeError, ValueError):
            return None, "inc_tarifa_invalida"
        ids = {
            int(item["id"])
            for item in tarifas
            if item.get("id") is not None
        }
        if tarifa_id not in ids:
            return None, "inc_tarifa_invalida"
        params["tarifa_inc_id"] = tarifa_id
        params.pop("porcentaje", None)
        return {"action": accion["action"], "params": params}, None
    porcentaje = params.get("porcentaje")
    coincidencias = [
        tarifa
        for tarifa in tarifas
        if _mismo_porcentaje(tarifa.get("porcentaje"), porcentaje)
    ]
    if len(coincidencias) != 1:
        return None, _aviso_tarifas(tarifas)
    params["tarifa_inc_id"] = int(coincidencias[0]["id"])
    params.pop("porcentaje", None)
    return {"action": accion["action"], "params": params}, None


def _mismo_porcentaje(izquierda: Any, derecha: Any) -> bool:
    try:
        return Decimal(str(izquierda)) == Decimal(str(derecha))
    except (InvalidOperation, ValueError, TypeError):
        return False


def _aviso_tarifas(tarifas: list[dict[str, Any]]) -> str:
    if not tarifas:
        return (
            "No hay tarifas de impuesto al consumo cargadas. "
            "No puedo dejar ese porcentaje configurado."
        )
    textos = [
        f"{item.get('descripcion') or 'Tarifa'} ({item.get('porcentaje')}%)"
        for item in tarifas
    ]
    lista = ", ".join(textos)
    return (
        "No encontré una tarifa de impuesto al consumo igual a ese porcentaje. "
        f"Puedes elegir una de estas: {lista}."
    )


def _firma(acciones: list[dict[str, Any]]) -> str:
    partes = []
    for accion in acciones:
        params = accion.get("params") or {}
        pares = ",".join(f"{clave}={params[clave]!r}" for clave in sorted(params))
        partes.append(f"{accion.get('action')}:{pares}")
    return "|".join(sorted(partes))
