"""Estado que ve Nefer. Los valores salen de los GET del wizard."""

from __future__ import annotations

from typing import Any

from ewoa.common.models.vendedor import Vendedores
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.services.parametrizacion_agente.catalogo import (
    CATALOGO,
    SLOTS_OBLIGATORIOS,
    SLOTS_OPCIONALES,
)
from ewoa.core.services.parametrizacion_inicial_service import (
    ParametrizacionInicialService,
)
from ewoa.core.views.configuracion_general import (  # pylint: disable=protected-access
    _company_db_alias_for_request,
)
from ewoa.inventory.models.forma_pago import FormaDePago
from ewoa.inventory.models.tasa_impuestos import DianTarifaInc
from ewoa.pos.constants import CONFIG_USA_PROCESO_DIARIO

# El alias de BD lo resuelve el mismo helper que el wizard.
_alias_empresa = _company_db_alias_for_request  # pylint: disable=protected-access


_SLOTS_CONOCIDOS = frozenset(SLOTS_OBLIGATORIOS + SLOTS_OPCIONALES)


def slots_vacios() -> dict[str, Any]:
    return {
        "confirmados": {},
        "omitidos": {},
        "propuesta_pendiente": None,
        "en_revision": None,
    }


def leer_slots(raw: Any) -> dict[str, Any]:
    base = slots_vacios()
    if not isinstance(raw, dict):
        return base
    confirmados = raw.get("confirmados")
    omitidos = raw.get("omitidos")
    if isinstance(confirmados, dict):
        base["confirmados"] = {
            str(clave): bool(valor) for clave, valor in confirmados.items()
        }
    if isinstance(omitidos, dict):
        base["omitidos"] = {
            str(clave): bool(valor) for clave, valor in omitidos.items()
        }
    propuesta = raw.get("propuesta_pendiente")
    if isinstance(propuesta, dict) and isinstance(propuesta.get("actions"), list):
        base["propuesta_pendiente"] = propuesta
    revision = raw.get("en_revision")
    if isinstance(revision, str) and revision in _SLOTS_CONOCIDOS:
        base["en_revision"] = revision
    return base


def hidratar(user, request) -> dict[str, Any]:
    """Lee el ERP. No escribe."""
    datos = ParametrizacionInicialService.obtener_datos_generales(user)
    iva = ParametrizacionInicialService.obtener_responsable_iva(user, request)
    inc = ParametrizacionInicialService.obtener_responsable_inc(user, request)
    fe = ParametrizacionInicialService.obtener_facturacion_electronica(user, request)
    inventario = ParametrizacionInicialService.obtener_manejo_inventario(
        user, request
    )
    propina = ParametrizacionInicialService.obtener_manejo_propina(user, request)
    bolsa = ParametrizacionInicialService.obtener_manejo_bolsa(user, request)
    domicilio = ParametrizacionInicialService.obtener_manejo_domicilio(user, request)
    proceso = ParametrizacionInicialService.obtener_proceso_diario(user, request)
    alias = _alias_empresa(request)
    proceso_configurado = None
    if alias:
        proceso_configurado = ConfiguracionGeneral.get_bool_or_none(
            CONFIG_USA_PROCESO_DIARIO,
            using_db=alias,
        )
    return {
        "datos_generales": {
            "razon_social": datos.get("razon_social") or "",
            "nit": datos.get("nit") or "",
            "email": datos.get("email") or "",
        },
        "responsable_iva": iva.get("responsable_iva"),
        "responsable_inc": inc.get("responsable_inc"),
        "tarifa_inc_id": inc.get("tarifa_inc_default_id"),
        "facturacion_electronica": fe.get("maneja_facturacion_electronica"),
        "proceso_diario": {
            "configurado": proceso_configurado is not None,
            "usa_proceso_diario": proceso.get("usa_proceso_diario"),
            "tipo_operacion": proceso.get("tipo_operacion"),
        },
        "inventario": inventario.get("maneja_existencias"),
        "propina": propina.get("maneja_propina"),
        "bolsa": bolsa.get("maneja_bolsa"),
        "domicilio": domicilio.get("maneja_domicilio"),
        "vendedores": [
            {
                "nombre": item.nombre,
                "identificacion": item.identificacion or "",
                "email": item.email or "",
            }
            for item in Vendedores.objects.all().order_by("nombre")
        ],
        "formas_pago": [
            {
                "descripcion": item.descripcion,
                "metodo_pago_dian": item.metodo_pago_dian,
            }
            for item in FormaDePago.objects.all().order_by("descripcion")
        ],
        "tarifas_inc": [
            {
                "id": item.id,
                "porcentaje": str(item.porcentaje),
                "descripcion": item.descripcion,
            }
            for item in DianTarifaInc.objects.all().order_by("porcentaje", "id")
        ],
    }


def fusionar_estado(
    snapshot: dict[str, Any], slots: dict[str, Any]
) -> dict[str, Any]:
    confirmados = slots.get("confirmados") or {}
    omitidos = slots.get("omitidos") or {}
    pendiente = _slots_en_propuesta(slots.get("propuesta_pendiente"))
    estado = {}
    for nombre in SLOTS_OBLIGATORIOS + SLOTS_OPCIONALES:
        valor = _valor_slot(nombre, snapshot)
        confirmado = bool(confirmados.get(nombre)) or _ya_aplicado(nombre, valor)
        if nombre == "datos_generales":
            confirmado = bool(confirmados.get(nombre))
        if nombre == "tipo_operacion":
            confirmado = bool(confirmados.get(nombre))
            caja_info = estado.get("caja_diaria") or {}
            if _tipo_operacion_no_aplica(caja_info, snapshot):
                confirmado = True
                valor = "no_aplica"
        omitido = bool(omitidos.get(nombre))
        if nombre == slots.get("en_revision"):
            confirmado = False
            omitido = False
        faltante = not confirmado and not omitido
        estado[nombre] = {
            "valor_aplicado": valor,
            "confirmado": confirmado,
            "omitido": omitido,
            "faltante": faltante,
            "pendiente_confirmacion": nombre in pendiente,
        }
    return estado


def completo(estado: dict[str, Any]) -> bool:
    return all(not estado[nombre]["faltante"] for nombre in estado)


def resumen_desde_estado(estado: dict[str, Any]) -> dict[str, Any]:
    def valor(nombre: str) -> Any:
        return estado[nombre]["valor_aplicado"]

    vendedores = valor("vendedores") or []
    formas = valor("formas_pago") or []
    return {
        "datos_generales": valor("datos_generales"),
        "responsable_iva": valor("responsable_iva"),
        "responsable_inc": valor("responsable_inc"),
        "facturacion_electronica": valor("facturacion_electronica"),
        "proceso_diario": _proceso_diario_resumen(estado),
        "inventario": valor("inventario"),
        "propina": valor("propina"),
        "bolsa": valor("bolsa"),
        "domicilio": valor("domicilio"),
        "vendedores": [item.get("nombre") for item in vendedores],
        "formas_pago": [item.get("descripcion") for item in formas],
    }


def texto_bienvenida(snapshot: dict[str, Any]) -> str:
    datos = snapshot.get("datos_generales") or {}
    razon = (datos.get("razon_social") or "").strip()
    nit = (datos.get("nit") or "").strip()
    email = (datos.get("email") or "").strip()
    if razon or nit or email:
        return (
            f"Tengo registrada tu empresa como {razon or 'sin razón social'}, "
            f"NIT {nit or 'sin NIT'} y el correo institucional como "
            f"{email or 'sin correo'}. ¿Estos datos están correctos?"
        )
    return (
        "Hola. Cuéntame cómo funciona tu negocio y te iré preguntando "
        "lo que falta para dejar la empresa configurada."
    )


def _valor_slot(nombre: str, snapshot: dict[str, Any]) -> Any:
    if nombre == "inventario":
        return snapshot.get("inventario")
    if nombre == "caja_diaria":
        proceso = snapshot.get("proceso_diario") or {}
        if proceso.get("configurado"):
            return proceso.get("usa_proceso_diario")
        return None
    if nombre == "tipo_operacion":
        proceso = snapshot.get("proceso_diario") or {}
        if proceso.get("usa_proceso_diario") is False:
            return "no_aplica"
        tipo = proceso.get("tipo_operacion")
        if tipo in ("restaurante", "retail"):
            return tipo
        return None
    return snapshot.get(nombre)


def _proceso_diario_resumen(estado: dict[str, Any]) -> dict[str, Any]:
    caja = estado.get("caja_diaria") or {}
    tipo = estado.get("tipo_operacion") or {}
    usa = caja.get("valor_aplicado")
    tipo_txt = tipo.get("valor_aplicado")
    if tipo_txt == "no_aplica":
        tipo_txt = None
    return {
        "configurado": bool(caja.get("confirmado")),
        "usa_proceso_diario": usa if isinstance(usa, bool) else None,
        "tipo_operacion": tipo_txt,
    }


def _tipo_operacion_no_aplica(
    caja_info: dict[str, Any], snapshot: dict[str, Any]
) -> bool:
    """Caja confirmada y sin proceso diario: el tipo de negocio no aplica."""
    if not caja_info.get("confirmado"):
        return False
    usa = caja_info.get("valor_aplicado")
    if not isinstance(usa, bool):
        proceso = snapshot.get("proceso_diario") or {}
        usa = proceso.get("usa_proceso_diario")
    return usa is False


def _ya_aplicado(nombre: str, valor: Any) -> bool:
    if nombre in SLOTS_OPCIONALES or nombre == "datos_generales":
        return False
    if nombre == "tipo_operacion":
        return False
    if nombre == "caja_diaria":
        return isinstance(valor, bool)
    return valor is not None


def _slots_en_propuesta(propuesta: Any) -> set[str]:
    if not isinstance(propuesta, dict):
        return set()
    slots = set()
    for accion in propuesta.get("actions") or []:
        spec = CATALOGO.get(accion.get("action"))
        if spec:
            slots.add(spec["slot"])
    return slots
