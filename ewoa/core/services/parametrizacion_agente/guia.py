"""Guía por pasos, prompts IA y respuestas locales del agente."""

from __future__ import annotations

import re
from typing import Any

from ewoa.core.services.parametrizacion_agente.catalogo import (
    SLOTS_OBLIGATORIOS,
    SLOTS_OPCIONALES,
)
from ewoa.inventory.models.forma_pago import ValoresMetodoDePagoDian

_CONTADO = int(ValoresMetodoDePagoDian.CONTADO)
_CREDITO = int(ValoresMetodoDePagoDian.CREDITO)

_FORMAS_PAGO_PRESETS: dict[str, list[dict[str, Any]]] = {
    "efectivo y transferencia": [
        {"descripcion": "Efectivo", "metodo_pago_dian": _CONTADO},
        {"descripcion": "Transferencia", "metodo_pago_dian": _CONTADO},
    ],
}

_FORMA_PALABRAS: tuple[tuple[str, str, int], ...] = (
    ("transfer", "Transferencia", _CONTADO),
    ("datafono", "Datáfono", _CONTADO),
    ("tarjeta", "Tarjeta", _CONTADO),
    ("nequi", "Nequi", _CONTADO),
    ("davipl", "Daviplata", _CONTADO),
    ("efectivo", "Efectivo", _CONTADO),
    ("credito", "Crédito", _CREDITO),
)

PASOS_META: tuple[dict[str, Any], ...] = (
    {
        "id": "datos_generales",
        "titulo": "Datos de tu empresa",
        "titulo_corto": "Datos",
        "descripcion": "Razón social, NIT y correo institucional.",
        "sugerencias": [
            "Sí, están correctos",
            "Quiero cambiar el correo",
            "El NIT está mal",
        ],
        "placeholder": "Confirma o indica qué dato cambiar",
    },
    {
        "id": "responsable_iva",
        "titulo": "Responsable de IVA",
        "titulo_corto": "IVA",
        "descripcion": "Si la empresa declara y factura con IVA.",
        "sugerencias": [
            "Sí, somos responsables de IVA",
            "No, no manejamos IVA",
            "No estoy seguro",
        ],
        "placeholder": "Cuéntame si manejas IVA",
    },
    {
        "id": "responsable_inc",
        "titulo": "Impuesto al consumo",
        "titulo_corto": "INC",
        "descripcion": "Impuesto al consumo en productos aplicables.",
        "sugerencias": [
            "Sí, manejamos impuesto al consumo",
            "No aplica para nosotros",
        ],
        "placeholder": "¿Manejas impuesto al consumo?",
    },
    {
        "id": "facturacion_electronica",
        "titulo": "Facturación electrónica",
        "titulo_corto": "FE",
        "descripcion": "Emisión de facturas electrónicas ante la DIAN.",
        "sugerencias": [
            "Sí, facturamos electrónicamente",
            "Todavía no",
            "Quiero activarla",
        ],
        "placeholder": "¿Usas o quieres facturación electrónica?",
    },
    {
        "id": "caja_diaria",
        "titulo": "Caja diaria",
        "titulo_corto": "Caja",
        "descripcion": (
            "Si abres y cierras caja cada día (proceso diario). "
            "Misma opción que Configuración → General → Proceso diario."
        ),
        "sugerencias": [
            "Sí, manejo caja diaria",
            "No, solo emito facturas",
        ],
        "placeholder": "¿Manejas apertura y cierre de caja cada día?",
    },
    {
        "id": "tipo_operacion",
        "titulo": "Tipo de negocio",
        "titulo_corto": "Negocio",
        "descripcion": (
            "Restaurante, bar o cafetería (mesas y comandas) "
            "o tienda/comercio (venta en caja). "
            "Se guarda en Configuración → General → Proceso diario."
        ),
        "sugerencias": [
            "Sí, es restaurante o bar",
            "No, es tienda o comercio",
            "Venta rápida en caja",
        ],
        "placeholder": "¿Tu negocio es restaurante o tienda?",
    },
    {
        "id": "inventario",
        "titulo": "Inventario",
        "titulo_corto": "Inventario",
        "descripcion": "Control de existencias de productos.",
        "sugerencias": [
            "Sí, controlamos existencias",
            "No manejamos inventario",
        ],
        "placeholder": "¿Controlas existencias?",
    },
    {
        "id": "propina",
        "titulo": "Propina",
        "titulo_corto": "Propina",
        "descripcion": "Manejo de propina en ventas.",
        "sugerencias": ["Sí manejamos propina", "No manejamos propina"],
        "placeholder": "¿Manejas propina?",
    },
    {
        "id": "bolsa",
        "titulo": "Bolsa plástica",
        "titulo_corto": "Bolsa",
        "descripcion": "Cargo por bolsa según normativa.",
        "sugerencias": ["Sí", "No"],
        "placeholder": "¿Cobras bolsa plástica?",
    },
    {
        "id": "domicilio",
        "titulo": "Domicilios",
        "titulo_corto": "Domicilio",
        "descripcion": "Ventas a domicilio.",
        "sugerencias": ["Sí hacemos domicilios", "No hacemos domicilios"],
        "placeholder": "¿Vendes a domicilio?",
    },
    {
        "id": "vendedores",
        "titulo": "Vendedores",
        "titulo_corto": "Vendedores",
        "descripcion": "Personas que registran ventas (opcional).",
        "sugerencias": [
            "Sí, tengo vendedores",
            "Los agrego después",
            "Omitir por ahora",
        ],
        "placeholder": "¿Tienes vendedores?",
    },
    {
        "id": "formas_pago",
        "titulo": "Formas de pago",
        "titulo_corto": "Pagos",
        "descripcion": "Medios de pago en caja (opcional).",
        "sugerencias": [
            "Efectivo y transferencia",
            "Los configuro después",
            "Omitir por ahora",
        ],
        "placeholder": "¿Qué formas de pago usas?",
    },
)

_META_POR_ID = {item["id"]: item for item in PASOS_META}

_SI = re.compile(
    r"^(s[ií]|si+|correcto|correctos|ok|dale|listo|de acuerdo|"
    r"est[aá]n bien|as[ií] es|confirmo)$",
    re.IGNORECASE,
)
_SI_CERRADO = re.compile(
    r"^(s[ií]|si+|ok|dale|listo|de acuerdo|confirmo|"
    r"s[ií],?\s*continuar|"
    r"s[ií],?\s*est[aá]n correctos)$",
    re.IGNORECASE,
)
_NO = re.compile(
    r"^(no|nop|negativo|incorrecto|mal|no est[aá]n bien)$",
    re.IGNORECASE,
)

_FRAGMENTOS_SI = (
    "estan correctos",
    "están correctos",
    "esta correcto",
    "está correcto",
    "todo correcto",
    "si estan",
    "sí están",
    "de acuerdo",
    "confirmo",
    "continuar",
)
_FRAGMENTOS_NO = (
    "no manej",
    "no somos",
    "no aplica",
    "no usamos",
    "no factur",
    "todavia no",
    "todavía no",
    "incorrecto",
    "esta mal",
    "está mal",
    "el nit",
    "quiero cambiar",
)


def construir_progreso(estado: dict[str, Any]) -> dict[str, Any]:
    pasos: list[dict[str, Any]] = []
    completados = 0
    paso_actual_id: str | None = None
    for orden, meta in enumerate(PASOS_META, start=1):
        slot = estado.get(meta["id"]) or {}
        if not slot:
            if paso_actual_id is None:
                est = "actual"
                paso_actual_id = meta["id"]
            else:
                est = "pendiente"
        elif slot.get("confirmado") or slot.get("omitido"):
            est = "completado"
            completados += 1
        elif slot.get("pendiente_confirmacion"):
            est = "pendiente_confirmacion"
            if paso_actual_id is None:
                paso_actual_id = meta["id"]
        elif slot.get("faltante"):
            if paso_actual_id is None:
                est = "actual"
                paso_actual_id = meta["id"]
            else:
                est = "pendiente"
        else:
            est = "completado"
            completados += 1
        pasos.append(
            {
                "id": meta["id"],
                "orden": orden,
                "titulo": meta["titulo"],
                "titulo_corto": meta["titulo_corto"],
                "descripcion": meta["descripcion"],
                "estado": est,
                "sugerencias": list(meta["sugerencias"]),
                "placeholder": meta["placeholder"],
            }
        )
    total = len(pasos)
    porcentaje = int(round(completados / total * 100)) if total else 0
    paso_actual = next((p for p in pasos if p["id"] == paso_actual_id), None)
    return {
        "pasos": pasos,
        "paso_actual_id": paso_actual_id,
        "paso_actual": paso_actual,
        "completados": completados,
        "total": total,
        "porcentaje": porcentaje,
    }


def prompt_sistema(estado: dict[str, Any], progreso: dict[str, Any]) -> str:
    paso = progreso.get("paso_actual") or {}
    titulo = paso.get("titulo") or "Parametrización"
    orden = paso.get("orden") or 1
    total = progreso.get("total") or len(PASOS_META)
    descripcion = paso.get("descripcion") or ""
    lineas = [
        "Rol: asistente que ayuda a configurar la empresa en el ERP.",
        "Audiencia: dueño o administrador sin conocimiento técnico.",
        "Idioma: español claro, cercano y breve, como una persona.",
        f"Enfoque del turno: paso {orden} de {total} — {titulo}.",
        f"Objetivo del paso: {descripcion}",
        "Reglas:",
        "- Haz UNA pregunta concreta por mensaje (máximo 2 párrafos cortos).",
        "- Empieza con el avance: «Paso X de Y — [título]».",
        "- No listes todo lo ya guardado ni uses JSON ni códigos.",
        "- Prohibido decir: parametrización, slot, confirmados, payload.",
        "- Si propones un cambio, dilo en una frase y pide que lo revise.",
        "- Si no entiende, explica con un ejemplo de la vida diaria.",
        "- Cuando quede claro, resume en una frase qué vas a dejar listo.",
    ]
    pendientes = [
        meta["titulo"]
        for meta in PASOS_META
        if (estado.get(meta["id"]) or {}).get("faltante")
    ]
    if pendientes:
        restantes = ", ".join(pendientes[:4])
        if len(pendientes) > 4:
            restantes = f"{restantes}, …"
        lineas.append(f"Temas aún por cerrar en la conversación: {restantes}.")
    return "\n".join(lineas)


def humanizar_mensaje_asistente(texto: str, progreso: dict[str, Any]) -> str:
    """Solo el cuerpo del mensaje; el paso actual va en la barra del chat."""
    del progreso
    return limpiar_cuerpo_mensaje_asistente(texto)


def limpiar_cuerpo_mensaje_asistente(texto: str) -> str:
    cuerpo = (texto or "").strip()
    if not cuerpo:
        return cuerpo
    if cuerpo.startswith("Paso "):
        primera, _, resto = cuerpo.partition("\n\n")
        if " · " in primera and re.match(r"Paso \d+ de \d+ · ", primera):
            cuerpo = resto.strip()
    marcador = "\n\nPuedes responder, por ejemplo:"
    if marcador in cuerpo:
        cuerpo = cuerpo.split(marcador, 1)[0].strip()
    return cuerpo


def es_confirmacion_usuario(mensaje: str) -> bool:
    """Cierre explícito de propuesta pendiente (p. ej. «Sí, continuar»)."""
    limpio = (mensaje or "").strip()
    if not limpio or _es_negacion(limpio):
        return False
    return bool(_SI_CERRADO.match(limpio))


def es_rechazo_propuesta_pendiente(mensaje: str) -> bool:
    """Rechazo o corrección mientras hay propuesta pendiente."""
    limpio = (mensaje or "").strip()
    if not limpio or es_confirmacion_usuario(limpio):
        return False
    if _es_negacion(limpio) or _pide_cambio_dato(limpio):
        return True
    norm = _normalizar(limpio)
    if norm.startswith(("si ", "sí ")) and len(norm) > 20:
        return True
    return False


def intentar_respuesta_local(
    mensaje: str,
    estado: dict[str, Any],
    snapshot: dict[str, Any],
) -> dict[str, Any] | None:
    paso_id = _primer_faltante(estado)
    if not paso_id:
        return None
    texto = (mensaje or "").strip()
    if not texto:
        return None
    if paso_id == "datos_generales":
        return _local_datos_generales(texto, snapshot, estado)
    if paso_id == "tipo_operacion":
        return _local_tipo_operacion(texto, estado)
    if paso_id == "vendedores":
        if _es_omitir(texto):
            return _local_omitir("omitir_vendedores", paso_id)
        local_v = _local_vendedores(texto, estado)
        if local_v is not None:
            return local_v
    if paso_id == "formas_pago":
        if _es_omitir(texto):
            return _local_omitir("omitir_formas_pago", paso_id)
        local_fp = _local_formas_pago(texto, estado)
        if local_fp is not None:
            return local_fp
    handler = _LOCAL_BOOL.get(paso_id)
    if handler is not None:
        return handler(texto, snapshot, estado)
    return None


def _local_datos_generales(
    texto: str,
    snapshot: dict[str, Any],
    estado: dict[str, Any],
) -> dict[str, Any] | None:
    if not (estado.get("datos_generales") or {}).get("faltante"):
        return None
    datos = snapshot.get("datos_generales") or {}
    norm = _normalizar(texto)
    if norm == _normalizar("Quiero cambiar el correo"):
        return _respuesta_guia(
            "Claro. Escríbeme el correo institucional correcto."
        )
    if norm == _normalizar("El NIT está mal"):
        return _respuesta_guia(
            "Entendido. Indícame el NIT correcto (sin puntos ni guiones)."
        )
    if _es_afirmacion(texto):
        params = {
            "razon_social": (datos.get("razon_social") or "").strip(),
            "nit": (datos.get("nit") or "").strip(),
            "email": (datos.get("email") or "").strip(),
        }
        if not params["razon_social"] and not params["nit"]:
            return None
        return _propuesta(
            "datos_generales",
            "Perfecto, dejamos esos datos de la empresa tal como están. "
            "Revisa la tarjeta «Sí, continuar» si estás de acuerdo.",
            [{"action": "actualizar_datos_generales", "params": params}],
            params,
        )
    if _es_negacion(texto) and not _pide_cambio_dato(texto):
        return _respuesta_guia(
            "Entendido. Indícame cuál dato corregir: razón social, NIT "
            "o correo institucional, y el valor correcto."
        )
    return None


def _local_formas_pago(
    texto: str,
    estado: dict[str, Any],
) -> dict[str, Any] | None:
    if not (estado.get("formas_pago") or {}).get("faltante"):
        return None
    formas = _interpretar_formas_pago_texto(texto)
    if not formas:
        return None
    nombres = ", ".join(item["descripcion"] for item in formas)
    return _propuesta(
        "formas_pago",
        f"Quedarán estas formas de pago: {nombres}. "
        "Revisa «Sí, continuar».",
        [{"action": "crear_formas_pago", "params": {"formas_pago": formas}}],
        formas,
    )


def _local_vendedores(
    texto: str,
    estado: dict[str, Any],
) -> dict[str, Any] | None:
    if not (estado.get("vendedores") or {}).get("faltante"):
        return None
    norm = _normalizar(texto)
    if norm in (
        "si tengo vendedores",
        "si, tengo vendedores",
        _normalizar("Sí, tengo vendedores"),
    ):
        return _respuesta_guia(
            "Perfecto. Escríbeme los nombres de tus vendedores "
            "(puedes separarlos con comas)."
        )
    nombres = _interpretar_nombres_lista(texto)
    if not nombres:
        return None
    vendedores = [{"nombre": nombre} for nombre in nombres]
    lista = ", ".join(nombres)
    return _propuesta(
        "vendedores",
        f"Registraré a: {lista}. Revisa «Sí, continuar».",
        [{"action": "crear_vendedores", "params": {"vendedores": vendedores}}],
        vendedores,
    )


def _interpretar_formas_pago_texto(texto: str) -> list[dict[str, Any]]:
    limpio = (texto or "").strip()
    if not limpio:
        return []
    norm = _normalizar(limpio)
    preset = _FORMAS_PAGO_PRESETS.get(norm)
    if preset is not None:
        return [dict(item) for item in preset]
    salida: list[dict[str, Any]] = []
    vistos: set[str] = set()
    for parte in _partir_lista_usuario(limpio):
        forma = _forma_pago_desde_fragmento(parte)
        if forma is None:
            continue
        clave = forma["descripcion"].lower()
        if clave in vistos:
            continue
        vistos.add(clave)
        salida.append(forma)
    return salida


def _forma_pago_desde_fragmento(fragmento: str) -> dict[str, Any] | None:
    norm = _normalizar(fragmento)
    if not norm:
        return None
    for clave, etiqueta, metodo in _FORMA_PALABRAS:
        if clave in norm:
            return {"descripcion": etiqueta, "metodo_pago_dian": metodo}
    texto = fragmento.strip()
    if len(texto) < 2:
        return None
    titulo = texto[0].upper() + texto[1:]
    return {"descripcion": titulo, "metodo_pago_dian": _CONTADO}


def _interpretar_nombres_lista(texto: str) -> list[str]:
    limpio = (texto or "").strip()
    if not limpio or _es_omitir(limpio):
        return []
    norm = _normalizar(limpio)
    if norm.startswith(("si ", "sí ")) and "vendedor" in norm:
        return []
    nombres: list[str] = []
    for parte in _partir_lista_usuario(limpio):
        nombre = parte.strip()
        if len(nombre) < 2:
            continue
        if _es_omitir(nombre):
            continue
        nombres.append(nombre)
    return nombres


def _partir_lista_usuario(texto: str) -> list[str]:
    partes = re.split(
        r"[,;\n]+|\s+\by\b|\s+\be\b",
        texto,
        flags=re.IGNORECASE,
    )
    if len(partes) == 1:
        partes = re.split(r"\s+y\s+", texto, flags=re.IGNORECASE)
    return [p.strip() for p in partes if p.strip()]


def _local_omitir(action: str, paso_id: str) -> dict[str, Any]:
    meta = _META_POR_ID.get(paso_id, {})
    titulo = meta.get("titulo") or paso_id
    return {
        "message": (
            f"De acuerdo, dejamos «{titulo}» para más adelante. "
            "Confirma con «Sí, continuar» si te parece bien."
        ),
        "extractions": [
            {"slot": paso_id, "value": True, "confidence": "high"},
        ],
        "proposed_actions": [{"action": action, "params": {}}],
        "requires_confirmation": True,
        "listo_para_resumen": False,
        "confirma_pendiente": False,
    }


def _local_responsable_iva(
    texto: str,
    snapshot: dict[str, Any],
    estado: dict[str, Any],
) -> dict[str, Any] | None:
    del snapshot
    if not (estado.get("responsable_iva") or {}).get("faltante"):
        return None
    if _es_afirmacion(texto) or _contiene(texto, "iva"):
        if _es_negacion(texto):
            params = {"responsable_iva": False}
            msg = "Quedarás como no responsable de IVA. Revisa «Sí, continuar»."
        else:
            params = {"responsable_iva": True}
            msg = "Quedarás como responsable de IVA. Revisa «Sí, continuar»."
        return _propuesta(
            "responsable_iva",
            msg,
            [{"action": "actualizar_responsable_iva", "params": params}],
            params,
        )
    if _es_negacion(texto):
        params = {"responsable_iva": False}
        return _propuesta(
            "responsable_iva",
            "Entendido, no manejas IVA. Revisa «Sí, continuar».",
            [{"action": "actualizar_responsable_iva", "params": params}],
            params,
        )
    return None


def _local_responsable_inc(
    texto: str,
    snapshot: dict[str, Any],
    estado: dict[str, Any],
) -> dict[str, Any] | None:
    if not (estado.get("responsable_inc") or {}).get("faltante"):
        return None
    if _es_negacion(texto) or _contiene(texto, "no aplica"):
        params = {"responsable_inc": False}
        return _propuesta(
            "responsable_inc",
            "De acuerdo, sin impuesto al consumo. Revisa «Sí, continuar».",
            [{"action": "actualizar_responsable_inc", "params": params}],
            params,
        )
    if _es_afirmacion(texto) or _contiene(texto, "consumo"):
        tarifa_id = _tarifa_inc_id_para_propuesta(snapshot)
        if not tarifa_id:
            return _respuesta_guia(
                "Para activar el impuesto al consumo necesito el "
                "porcentaje (por ejemplo 8). ¿Cuál usas?"
            )
        params: dict[str, Any] = {
            "responsable_inc": True,
            "tarifa_inc_id": int(tarifa_id),
        }
        return _propuesta(
            "responsable_inc",
            "Configuraremos impuesto al consumo. Revisa «Sí, continuar».",
            [{"action": "actualizar_responsable_inc", "params": params}],
            params,
        )
    return None


def _local_bool_simple(
    paso_id: str,
    action: str,
    param: str,
    texto: str,
    estado: dict[str, Any],
    *,
    afirmacion: bool | None = None,
) -> dict[str, Any] | None:
    if not (estado.get(paso_id) or {}).get("faltante"):
        return None
    valor = afirmacion
    if valor is None:
        if _es_afirmacion(texto):
            valor = True
        elif _es_negacion(texto):
            valor = False
        else:
            return None
    params = {param: valor}
    meta = _META_POR_ID.get(paso_id, {})
    titulo = meta.get("titulo") or paso_id
    if valor:
        mensaje = f"Activaremos {titulo}. Revisa «Sí, continuar»."
    else:
        mensaje = f"Dejaremos {titulo} desactivado. Revisa «Sí, continuar»."
    return _propuesta(
        paso_id,
        mensaje,
        [{"action": action, "params": params}],
        params,
    )


def _local_tipo_operacion(
    texto: str,
    estado: dict[str, Any],
) -> dict[str, Any] | None:
    if not (estado.get("tipo_operacion") or {}).get("faltante"):
        return None
    t = _normalizar(texto)
    restaurante = None
    if any(
        clave in t
        for clave in (
            "restaurante",
            "bar",
            "cafeter",
            "mesa",
            "comanda",
        )
    ):
        restaurante = True
    elif any(
        clave in t
        for clave in (
            "tienda",
            "comercio",
            "retail",
            "venta rapida",
            "no es restaurante",
        )
    ):
        restaurante = False
    elif _es_afirmacion(texto):
        restaurante = True
    elif _es_negacion(texto):
        restaurante = False
    if restaurante is None:
        return None
    params = {"negocio_restaurante": restaurante}
    tipo = "restaurante" if restaurante else "tienda/comercio"
    return _propuesta(
        "tipo_operacion",
        f"Tu negocio quedará como {tipo}. Revisa «Sí, continuar».",
        [{"action": "actualizar_tipo_operacion", "params": params}],
        params,
    )


_LOCAL_BOOL = {
    "responsable_iva": _local_responsable_iva,
    "responsable_inc": _local_responsable_inc,
    "facturacion_electronica": lambda t, s, e: _local_bool_simple(
        "facturacion_electronica",
        "actualizar_facturacion_electronica",
        "maneja_facturacion_electronica",
        t,
        e,
    ),
    "caja_diaria": lambda t, s, e: _local_bool_simple(
        "caja_diaria",
        "actualizar_caja_diaria",
        "maneja_caja_diaria",
        t,
        e,
    ),
    "inventario": lambda t, s, e: _local_bool_simple(
        "inventario",
        "actualizar_manejo_inventario",
        "maneja_existencias",
        t,
        e,
    ),
    "propina": lambda t, s, e: _local_bool_simple(
        "propina",
        "actualizar_manejo_propina",
        "maneja_propina",
        t,
        e,
    ),
    "bolsa": lambda t, s, e: _local_bool_simple(
        "bolsa",
        "actualizar_manejo_bolsa",
        "maneja_bolsa",
        t,
        e,
    ),
    "domicilio": lambda t, s, e: _local_bool_simple(
        "domicilio",
        "actualizar_manejo_domicilio",
        "maneja_domicilio",
        t,
        e,
    ),
}


def _propuesta(
    slot: str,
    message: str,
    actions: list[dict[str, Any]],
    value: Any,
) -> dict[str, Any]:
    return {
        "message": message,
        "extractions": [
            {"slot": slot, "value": value, "confidence": "high"},
        ],
        "proposed_actions": actions,
        "requires_confirmation": True,
        "listo_para_resumen": False,
        "confirma_pendiente": False,
    }


def _es_afirmacion(texto: str) -> bool:
    limpio = (texto or "").strip()
    if not limpio:
        return False
    if _es_negacion(limpio):
        return False
    if _SI.match(limpio):
        return True
    norm = _normalizar(limpio)
    if _es_sugerencia_afirmativa_del_flujo(norm):
        return True
    if any(fragmento in norm for fragmento in _FRAGMENTOS_SI):
        return True
    if norm.startswith(("si ", "sí ")) and len(norm) <= 120:
        return True
    return False


def _es_negacion(texto: str) -> bool:
    limpio = (texto or "").strip()
    if not limpio:
        return False
    if _NO.match(limpio):
        return True
    norm = _normalizar(limpio)
    if _es_sugerencia_negativa_del_flujo(norm):
        return True
    if norm.startswith("no ") or norm.startswith("no,"):
        return True
    return any(fragmento in norm for fragmento in _FRAGMENTOS_NO)


def _pide_cambio_dato(texto: str) -> bool:
    norm = _normalizar(texto)
    return any(
        clave in norm
        for clave in (
            "cambiar",
            "corregir",
            "actualizar",
            "nuevo",
            "mal el",
            "esta mal el",
        )
    )


def _contiene(texto: str, *palabras: str) -> bool:
    norm = _normalizar(texto)
    return all(palabra in norm for palabra in palabras)


def _sugerencias_flujo_normalizadas() -> set[str]:
    return {_normalizar(s) for meta in PASOS_META for s in meta["sugerencias"]}


def _es_sugerencia_neutral_del_flujo(norm: str) -> bool:
    if norm not in _sugerencias_flujo_normalizadas():
        return False
    neutrales = (
        "quiero cambiar",
        "esta mal",
        "omitir por ahora",
        "despues",
        "efectivo y transferencia",
    )
    return any(clave in norm for clave in neutrales)


def _es_sugerencia_negativa_del_flujo(norm: str) -> bool:
    if norm not in _sugerencias_flujo_normalizadas():
        return False
    if _es_sugerencia_neutral_del_flujo(norm):
        return False
    if norm.startswith(("no ", "no,")) or "no aplica" in norm:
        return True
    if norm == "todavia no":
        return True
    return any(fragmento in norm for fragmento in _FRAGMENTOS_NO)


def _es_sugerencia_afirmativa_del_flujo(norm: str) -> bool:
    if norm not in _sugerencias_flujo_normalizadas():
        return False
    if _es_sugerencia_neutral_del_flujo(norm):
        return False
    if _es_sugerencia_negativa_del_flujo(norm):
        return False
    return True


def _respuesta_guia(mensaje: str) -> dict[str, Any]:
    return {
        "message": mensaje,
        "extractions": [],
        "proposed_actions": [],
        "requires_confirmation": False,
        "listo_para_resumen": False,
        "confirma_pendiente": False,
    }


def _tarifa_inc_id_para_propuesta(snapshot: dict[str, Any]) -> int | None:
    guardado = snapshot.get("tarifa_inc_id")
    if guardado is not None:
        return int(guardado)
    tarifas = snapshot.get("tarifas_inc") or []
    preferidos = ("8", "8.00", "8.0", "4", "4.00", "4.0")
    for pct in preferidos:
        for item in tarifas:
            if str(item.get("porcentaje")) == pct and item.get("id") is not None:
                return int(item["id"])
    if len(tarifas) == 1 and tarifas[0].get("id") is not None:
        return int(tarifas[0]["id"])
    return None


def _normalizar(texto: str) -> str:
    t = texto.lower().strip()
    t = t.replace("á", "a").replace("é", "e").replace("í", "i")
    t = t.replace("ó", "o").replace("ú", "u").replace("ü", "u")
    return t


def _es_omitir(texto: str) -> bool:
    t = texto.lower()
    claves = (
        "omitir",
        "después",
        "despues",
        "más tarde",
        "mas tarde",
        "luego",
        "no por ahora",
    )
    return any(clave in t for clave in claves)


_ALIAS_REABRIR_EXTRA: dict[str, tuple[str, ...]] = {
    "datos_generales": ("datos generales", "razon social", "correo"),
    "responsable_iva": ("iva",),
    "responsable_inc": ("inc",),
    "facturacion_electronica": ("facturacion",),
    "formas_pago": ("forma de pago",),
    "vendedores": ("vendedor",),
    "domicilio": ("domicilios",),
}

_INTENTOS_REABRIR = ("cambiar", "corregir", "modificar", "volver")


def detectar_paso_a_reabrir(
    texto: str,
    estado: dict[str, Any],
) -> str | None:
    """Paso ya cerrado que el usuario pide volver a configurar."""
    norm = _normalizar(texto)
    if not norm:
        return None
    actual = _primer_faltante(estado)
    mejor: tuple[int, str] | None = None
    for meta in PASOS_META:
        paso_id = meta["id"]
        if paso_id == actual:
            continue
        slot = estado.get(paso_id) or {}
        if slot.get("faltante"):
            continue
        for alias in _alias_reabrir(meta):
            if not _menciona_alias(norm, alias):
                continue
            exacto = norm == alias
            con_intento = any(clave in norm for clave in _INTENTOS_REABRIR)
            if not exacto and not con_intento:
                continue
            if mejor is None or len(alias) > mejor[0]:
                mejor = (len(alias), paso_id)
    if mejor is None:
        return None
    return mejor[1]


def mensaje_reabrir_paso(paso_id: str) -> str:
    meta = _META_POR_ID.get(paso_id) or {}
    titulo = meta.get("titulo") or paso_id
    pregunta = (meta.get("placeholder") or "").strip()
    if pregunta:
        return f"Volvemos a {titulo}. {pregunta}"
    return f"Volvemos a {titulo}."


def _alias_reabrir(meta: dict[str, Any]) -> tuple[str, ...]:
    base = (
        meta["titulo"],
        meta["titulo_corto"],
        str(meta["id"]).replace("_", " "),
    )
    extra = _ALIAS_REABRIR_EXTRA.get(meta["id"], ())
    vistos: list[str] = []
    for item in (*base, *extra):
        norm = _normalizar(str(item))
        if norm and norm not in vistos:
            vistos.append(norm)
    return tuple(vistos)


def _menciona_alias(norm: str, alias: str) -> bool:
    if norm == alias:
        return True
    patron = rf"(?:^|\s){re.escape(alias)}(?:$|\s)"
    return re.search(patron, norm) is not None


def _primer_faltante(estado: dict[str, Any]) -> str | None:
    for nombre in SLOTS_OBLIGATORIOS + SLOTS_OPCIONALES:
        if (estado.get(nombre) or {}).get("faltante"):
            return nombre
    return None


def texto_bienvenida_con_progreso(
    snapshot: dict[str, Any],
    progreso: dict[str, Any],
) -> str:
    datos = snapshot.get("datos_generales") or {}
    razon = (datos.get("razon_social") or "").strip()
    nit = (datos.get("nit") or "").strip()
    email = (datos.get("email") or "").strip()
    if razon or nit or email:
        cuerpo = (
            f"Tengo registrada tu empresa como {razon or 'sin razón social'}, "
            f"NIT {nit or 'sin NIT'} y correo {email or 'sin correo'}.\n\n"
            "¿Estos datos están correctos? Si algo cambió, dime cuál campo "
            "y el valor nuevo."
        )
    else:
        cuerpo = (
            "Vamos a configurar tu empresa en unos pocos pasos sencillos.\n\n"
            "Para empezar, cuéntame la razón social, el NIT y un correo "
            "institucional de contacto."
        )
    return humanizar_mensaje_asistente(cuerpo, progreso)
