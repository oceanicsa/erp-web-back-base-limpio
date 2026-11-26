"""Agente de parametrización: IA vía informe/analisis, servicios del wizard."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from ewoa.core.services.parametrizacion_agente.catalogo import (
    CATALOGO,
    SLOTS_OBLIGATORIOS,
    SLOTS_OPCIONALES,
)
from ewoa.core.services.parametrizacion_agente.contrato import (
    filtrar_acciones,
    normalizar_respuesta,
    resolver_tarifas_inc,
)
from ewoa.core.services.parametrizacion_agente.dispatcher import (
    HANDLERS,
    despachar,
)
from ewoa.core.services.parametrizacion_agente.estado import (
    fusionar_estado,
    leer_slots,
)
from ewoa.core.services.parametrizacion_agente.guia import (
    PASOS_META,
    _es_afirmacion,
    construir_progreso,
    es_confirmacion_usuario,
    es_rechazo_propuesta_pendiente,
    intentar_respuesta_local,
)
from ewoa.core.services.parametrizacion_agente.orquestador import (
    ParametrizacionAgenteOrquestador,
)
from ewoa.core.services.parametrizacion_inicial_service import (
    ParametrizacionInicialService,
)
from ewoa.inventory.services.forma_pago_services import FormaPagoService

TARIFAS = [{"id": 8, "porcentaje": "8", "descripcion": "INC 8"}]

SNAPSHOT = {
    "datos_generales": {
        "razon_social": "Oceanic",
        "nit": "900",
        "email": "contacto@empresa.com",
    },
    "responsable_iva": None,
    "responsable_inc": False,
    "facturacion_electronica": None,
    "proceso_diario": {
        "configurado": False,
        "usa_proceso_diario": False,
        "tipo_operacion": "retail",
    },
    "inventario": None,
    "propina": None,
    "bolsa": None,
    "domicilio": None,
    "vendedores": [],
    "formas_pago": [],
    "tarifas_inc": TARIFAS,
}


class _Repo:
    def __init__(self, usadas=0):
        self.sesion = SimpleNamespace(
            pk=7,
            estado="en_curso",
            interacciones_usadas=usadas,
            slots={
                "confirmados": {},
                "omitidos": {},
                "propuesta_pendiente": None,
            },
        )
        self.mensajes = []
        self.consumidas = 0

    def obtener_en_curso(self, user):
        del user
        return self.sesion

    def crear(self, user):
        del user
        return self.sesion

    def tiene_mensajes(self, sesion):
        del sesion
        return bool(self.mensajes)

    def agregar_mensaje(self, sesion, rol, contenido, metadata=None):
        del sesion
        self.mensajes.append(
            {
                "id": len(self.mensajes) + 1,
                "rol": rol,
                "contenido": contenido,
                "metadata": metadata or {},
                "created_at": "2026-10-06T00:00:00",
            }
        )

    def listar_mensajes(self, sesion):
        del sesion
        return list(self.mensajes)

    def guardar_slots(self, sesion, slots):
        sesion.slots = slots

    def consumir_interaccion(self, sesion, limite):
        if sesion.interacciones_usadas >= limite:
            return None
        sesion.interacciones_usadas += 1
        self.consumidas += 1
        return sesion.interacciones_usadas

    def reembolsar_interaccion(self, sesion):
        if sesion.interacciones_usadas > 0:
            sesion.interacciones_usadas -= 1
            self.consumidas -= 1

    def tomar_propuesta_pendiente(self, sesion):
        slots = leer_slots(sesion.slots)
        acciones = list((slots.get("propuesta_pendiente") or {}).get("actions") or [])
        slots["propuesta_pendiente"] = None
        sesion.slots = slots
        return acciones

    def obtener_o_crear_en_curso(self, user):
        return self.obtener_en_curso(user)

    def finalizar(self, sesion):
        sesion.estado = "finalizada"

    def slots(self, sesion):
        return leer_slots(sesion.slots)


def _orquestador(repo, cliente):
    return ParametrizacionAgenteOrquestador(repo=repo, cliente=cliente)


def _usuario():
    return SimpleNamespace(empresa_id=15, id=3, pk=3)


def test_es_confirmacion_usuario_solo_cierre_explicito():
    assert es_confirmacion_usuario("Sí, continuar") is True
    assert es_confirmacion_usuario("de acuerdo") is True
    assert es_confirmacion_usuario("no estoy de acuerdo") is False
    assert es_confirmacion_usuario("si cambia el nit a 900123") is False


def test_es_rechazo_propuesta_pendiente():
    assert es_rechazo_propuesta_pendiente("no estoy de acuerdo") is True
    assert es_rechazo_propuesta_pendiente("si cambia el nit a 900123") is True
    assert es_rechazo_propuesta_pendiente("Sí, continuar") is False


def test_resolver_inc_rechaza_tarifa_id_inexistente():
    accion = {
        "action": "actualizar_responsable_inc",
        "params": {"responsable_inc": True, "tarifa_inc_id": 999},
    }
    resueltas, avisos = resolver_tarifas_inc([accion], TARIFAS)
    assert resueltas == []
    assert avisos == ["inc_tarifa_invalida"]


def test_filtrar_descarta_confianza_baja_y_sql():
    acciones = [
        {
            "action": "actualizar_responsable_iva",
            "params": {"responsable_iva": True},
        },
        {"action": "ejecutar_sql", "params": {"sql": "select 1"}},
    ]
    extracciones = [
        {"slot": "responsable_iva", "value": True, "confidence": "low"}
    ]
    validas, avisos = filtrar_acciones(acciones, extracciones)
    assert validas == []
    assert "confianza_baja" in avisos
    assert "accion_fuera_de_whitelist" in avisos


def test_resolver_inc_toma_tarifa_del_catalogo():
    accion = {
        "action": "actualizar_responsable_inc",
        "params": {"responsable_inc": True, "porcentaje": "8"},
    }
    resueltas, avisos = resolver_tarifas_inc([accion], TARIFAS)
    assert avisos == []
    assert resueltas[0]["params"]["tarifa_inc_id"] == 8
    assert "porcentaje" not in resueltas[0]["params"]


def test_resolver_inc_sin_tarifa_no_inventa():
    accion = {
        "action": "actualizar_responsable_inc",
        "params": {"responsable_inc": True, "porcentaje": "4"},
    }
    resueltas, avisos = resolver_tarifas_inc([accion], TARIFAS)
    assert resueltas == []
    assert avisos and "8%" in avisos[0]


def test_fusionar_no_repregunta_lo_ya_aplicado_o_confirmado():
    slots = {
        "confirmados": {
            "responsable_iva": True,
            "inventario": True,
            "formas_pago": True,
        },
        "omitidos": {},
        "propuesta_pendiente": None,
    }
    snapshot = {
        **SNAPSHOT,
        "responsable_iva": True,
        "inventario": True,
        "formas_pago": [{"descripcion": "Efectivo", "metodo_pago_dian": 1}],
    }
    estado = fusionar_estado(snapshot, slots)
    assert estado["responsable_iva"]["faltante"] is False
    assert estado["inventario"]["faltante"] is False
    assert estado["formas_pago"]["faltante"] is False
    assert estado["datos_generales"]["faltante"] is True


def test_dispatcher_iva_usa_el_servicio_del_wizard():
    usuario = _usuario()
    request = SimpleNamespace()
    with patch.object(
        ParametrizacionInicialService,
        "actualizar_responsable_iva",
        return_value={"responsable_iva": True},
    ) as mock:
        despachar(
            usuario,
            request,
            {
                "action": "actualizar_responsable_iva",
                "params": {"responsable_iva": True},
            },
        )
    mock.assert_called_once_with(
        usuario,
        request,
        responsable_iva=True,
        tarifa_iva_id=None,
    )


def test_handlers_cubren_acciones_erp_de_la_whitelist():
    esperadas = {
        nombre for nombre, spec in CATALOGO.items() if not spec.get("sesion")
    }
    assert set(HANDLERS) == esperadas


def test_chip_si_estan_correctos_no_gasta_interaccion_ia():
    repo = _Repo()
    cliente = SimpleNamespace(interpretar=MagicMock())
    orquestador = _orquestador(repo, cliente)
    with (
        patch(
            "ewoa.core.services.parametrizacion_agente.orquestador.hidratar",
            return_value=SNAPSHOT,
        ),
        patch(
            "ewoa.core.services.parametrizacion_agente.orquestador."
            "limite_interacciones",
            return_value=50,
        ),
    ):
        data = orquestador.procesar_mensaje(
            _usuario(),
            SimpleNamespace(),
            "Sí, están correctos",
        )
    cliente.interpretar.assert_not_called()
    assert repo.consumidas == 0
    assert data["puede_confirmar"] is True
    acciones = data["propuesta_pendiente"]["actions"]
    assert acciones[0]["action"] == "actualizar_datos_generales"


def test_si_en_datos_generales_no_gasta_interaccion_ia():
    repo = _Repo()
    cliente = SimpleNamespace(interpretar=MagicMock())
    orquestador = _orquestador(repo, cliente)
    with (
        patch(
            "ewoa.core.services.parametrizacion_agente.orquestador.hidratar",
            return_value=SNAPSHOT,
        ),
        patch(
            "ewoa.core.services.parametrizacion_agente.orquestador."
            "limite_interacciones",
            return_value=50,
        ),
    ):
        data = orquestador.procesar_mensaje(_usuario(), SimpleNamespace(), "si")
    cliente.interpretar.assert_not_called()
    assert repo.consumidas == 0
    assert data["puede_confirmar"] is True
    assert data.get("progreso", {}).get("paso_actual_id") == "datos_generales"


def test_progreso_marca_paso_actual():
    estado = fusionar_estado(SNAPSHOT, {"confirmados": {}, "omitidos": {}})
    progreso = construir_progreso(estado)
    assert progreso["paso_actual_id"] == "datos_generales"
    assert progreso["total"] == 12


def _snapshot_para_chips() -> dict:
    return {
        **SNAPSHOT,
        "responsable_iva": None,
        "responsable_inc": None,
        "tarifa_inc_id": None,
        "facturacion_electronica": None,
        "inventario": None,
        "propina": None,
        "bolsa": None,
        "domicilio": None,
        "proceso_diario": {
            "configurado": False,
            "usa_proceso_diario": None,
            "tipo_operacion": None,
        },
    }


def _estado_en_paso(paso_id: str, snap: dict) -> dict:
    confirmados = {}
    for nombre in SLOTS_OBLIGATORIOS + SLOTS_OPCIONALES:
        if nombre == paso_id:
            break
        confirmados[nombre] = True
    return fusionar_estado(snap, {"confirmados": confirmados, "omitidos": {}})


def _tipo_respuesta_chip(out: dict | None) -> str:
    if out is None:
        return "none"
    acciones = out.get("proposed_actions") or []
    if not acciones:
        return "guia"
    accion = acciones[0].get("action") or ""
    if accion.startswith("omitir"):
        return "omit"
    return "propuesta"


_EXPECTATIVA_CHIP: dict[tuple[str, str], str] = {
    ("datos_generales", "Sí, están correctos"): "propuesta",
    ("datos_generales", "Quiero cambiar el correo"): "guia",
    ("datos_generales", "El NIT está mal"): "guia",
    ("responsable_iva", "Sí, somos responsables de IVA"): "propuesta",
    ("responsable_iva", "No, no manejamos IVA"): "propuesta",
    ("responsable_iva", "No estoy seguro"): "propuesta",
    ("responsable_inc", "Sí, manejamos impuesto al consumo"): "propuesta",
    ("responsable_inc", "No aplica para nosotros"): "propuesta",
    ("facturacion_electronica", "Sí, facturamos electrónicamente"): "propuesta",
    ("facturacion_electronica", "Todavía no"): "propuesta",
    ("facturacion_electronica", "Quiero activarla"): "propuesta",
    ("caja_diaria", "Sí, manejo caja diaria"): "propuesta",
    ("caja_diaria", "No, solo emito facturas"): "propuesta",
    ("tipo_operacion", "Sí, es restaurante o bar"): "propuesta",
    ("tipo_operacion", "No, es tienda o comercio"): "propuesta",
    ("tipo_operacion", "Venta rápida en caja"): "propuesta",
    ("inventario", "Sí, controlamos existencias"): "propuesta",
    ("inventario", "No manejamos inventario"): "propuesta",
    ("propina", "Sí manejamos propina"): "propuesta",
    ("propina", "No manejamos propina"): "propuesta",
    ("bolsa", "Sí"): "propuesta",
    ("bolsa", "No"): "propuesta",
    ("domicilio", "Sí hacemos domicilios"): "propuesta",
    ("domicilio", "No hacemos domicilios"): "propuesta",
    ("vendedores", "Los agrego después"): "omit",
    ("vendedores", "Sí, tengo vendedores"): "guia",
    ("vendedores", "Omitir por ahora"): "omit",
    ("formas_pago", "Efectivo y transferencia"): "propuesta",
    ("formas_pago", "Los configuro después"): "omit",
    ("formas_pago", "Omitir por ahora"): "omit",
}


def _casos_todas_las_sugerencias():
    casos = []
    for meta in PASOS_META:
        paso_id = meta["id"]
        for sugerencia in meta["sugerencias"]:
            clave = (paso_id, sugerencia)
            assert clave in _EXPECTATIVA_CHIP, f"Falta expectativa: {clave}"
            casos.append((paso_id, sugerencia, _EXPECTATIVA_CHIP[clave]))
    return casos


@pytest.mark.parametrize(
    "paso_id,sugerencia,esperado",
    _casos_todas_las_sugerencias(),
)
def test_chip_sugerencia_responde_local_sin_ia(
    paso_id,
    sugerencia,
    esperado,
):
    snap = _snapshot_para_chips()
    estado = _estado_en_paso(paso_id, snap)
    assert (estado.get(paso_id) or {}).get("faltante") is True
    out = intentar_respuesta_local(sugerencia, estado, snap)
    assert _tipo_respuesta_chip(out) == esperado, (
        f"Paso {paso_id}, chip «{sugerencia}»: "
        f"esperaba {esperado}, obtuvo {_tipo_respuesta_chip(out)}"
    )


def test_bool_simple_no_dice_en_si():
    snap = _snapshot_para_chips()
    estado = _estado_en_paso("facturacion_electronica", snap)
    out = intentar_respuesta_local(
        "Sí, facturamos electrónicamente",
        estado,
        snap,
    )
    assert out is not None
    assert "en sí" not in out["message"]
    assert "en no" not in out["message"]
    assert out["message"].startswith("Activaremos Facturación electrónica")
    estado_no = _estado_en_paso("inventario", snap)
    out_no = intentar_respuesta_local(
        "No manejamos inventario",
        estado_no,
        snap,
    )
    assert out_no is not None
    assert out_no["message"].startswith("Dejaremos Inventario desactivado")


def _slots_todos_confirmados(*, omitir_vendedores: bool = False) -> dict:
    slots = {
        "confirmados": {meta["id"]: True for meta in PASOS_META},
        "omitidos": {},
        "propuesta_pendiente": None,
    }
    if omitir_vendedores:
        slots["omitidos"] = {"vendedores": True}
    return slots


def _procesar_sin_ia(repo, mensaje, snapshot=None):
    cliente = SimpleNamespace(interpretar=MagicMock())
    orquestador = _orquestador(repo, cliente)
    with (
        patch(
            "ewoa.core.services.parametrizacion_agente.orquestador.hidratar",
            return_value=snapshot or SNAPSHOT,
        ),
        patch(
            "ewoa.core.services.parametrizacion_agente.orquestador."
            "limite_interacciones",
            return_value=50,
        ),
    ):
        data = orquestador.procesar_mensaje(
            _usuario(),
            SimpleNamespace(),
            mensaje,
        )
    cliente.interpretar.assert_not_called()
    assert repo.consumidas == 0
    return data


@pytest.mark.parametrize(
    "frase",
    ["Cambiar la configuración de vendedores", "VENDEDORES"],
)
def test_reabrir_vendedores_omitidos_no_llama_ia(frase):
    repo = _Repo()
    repo.sesion.slots = _slots_todos_confirmados(omitir_vendedores=True)
    data = _procesar_sin_ia(repo, frase)
    assert data["progreso"]["paso_actual_id"] == "vendedores"
    textos = [
        m["contenido"]
        for m in data["mensajes"]
        if m["rol"] == "assistant"
    ]
    assert any("Volvemos a Vendedores" in texto for texto in textos)
    assert any("¿Tienes vendedores?" in texto for texto in textos)


def test_reabrir_inventario_aplicado_no_llama_ia():
    repo = _Repo()
    repo.sesion.slots = _slots_todos_confirmados()
    snap = {**SNAPSHOT, "inventario": True}
    data = _procesar_sin_ia(repo, "Quiero cambiar Inventario", snap)
    assert data["progreso"]["paso_actual_id"] == "inventario"
    textos = [
        m["contenido"]
        for m in data["mensajes"]
        if m["rol"] == "assistant"
    ]
    assert any("Volvemos a Inventario" in texto for texto in textos)


def test_respuesta_del_paso_actual_no_reabre():
    repo = _Repo()
    repo.sesion.slots = {
        "confirmados": {"datos_generales": True},
        "omitidos": {},
        "propuesta_pendiente": None,
    }
    data = _procesar_sin_ia(repo, "Sí, somos responsables de IVA")
    assert data["progreso"]["paso_actual_id"] == "responsable_iva"
    assert data["puede_confirmar"] is True
    textos = [
        m["contenido"]
        for m in data["mensajes"]
        if m["rol"] == "assistant"
    ]
    assert not any("Volvemos a" in texto for texto in textos)


def test_es_afirmacion_chips_si_con_coma_sin_neutral():
    assert _es_afirmacion("Sí, manejamos impuesto al consumo") is True
    assert _es_afirmacion("Sí, somos responsables de IVA") is True
    assert _es_afirmacion("Quiero cambiar el correo") is False
    assert _es_afirmacion("Los agrego después") is False
    assert _es_afirmacion("Efectivo y transferencia") is False


def test_intentar_local_responsable_inc_sugerencia_exacta():
    snap = {
        **SNAPSHOT,
        "responsable_inc": None,
        "responsable_iva": True,
        "tarifa_inc_id": None,
    }
    estado = fusionar_estado(
        snap,
        {
            "confirmados": {
                "datos_generales": True,
                "responsable_iva": True,
            },
            "omitidos": {},
        },
    )
    assert estado["responsable_inc"]["faltante"] is True
    out = intentar_respuesta_local(
        "Sí, manejamos impuesto al consumo",
        estado,
        snap,
    )
    assert out is not None
    accion = out["proposed_actions"][0]
    assert accion["action"] == "actualizar_responsable_inc"
    assert accion["params"]["responsable_inc"] is True
    assert accion["params"]["tarifa_inc_id"] == 8
    assert out["requires_confirmation"] is True


def test_intentar_local_formas_pago_efectivo_transferencia():
    estado = fusionar_estado(
        SNAPSHOT,
        {
            "confirmados": {nombre: True for nombre in SLOTS_OBLIGATORIOS},
            "omitidos": {"vendedores": True},
        },
    )
    out = intentar_respuesta_local("Efectivo y transferencia", estado, SNAPSHOT)
    assert out is not None
    accion = out["proposed_actions"][0]
    assert accion["action"] == "crear_formas_pago"
    formas = accion["params"]["formas_pago"]
    assert len(formas) == 2
    assert formas[0]["descripcion"] == "Efectivo"
    assert formas[1]["descripcion"] == "Transferencia"


def test_intentar_local_formas_pago_lista_csv():
    estado = fusionar_estado(
        SNAPSHOT,
        {
            "confirmados": {nombre: True for nombre in SLOTS_OBLIGATORIOS},
            "omitidos": {"vendedores": True},
        },
    )
    out = intentar_respuesta_local(
        "efectivo, tarjeta, transferencia",
        estado,
        SNAPSHOT,
    )
    assert out is not None
    formas = out["proposed_actions"][0]["params"]["formas_pago"]
    assert len(formas) == 3


def test_intentar_local_vendedores_nombres():
    estado = fusionar_estado(
        SNAPSHOT,
        {
            "confirmados": {nombre: True for nombre in (
                "datos_generales",
                "responsable_iva",
                "responsable_inc",
                "facturacion_electronica",
                "caja_diaria",
                "tipo_operacion",
                "inventario",
                "propina",
                "bolsa",
                "domicilio",
            )},
            "omitidos": {},
        },
    )
    out = intentar_respuesta_local("Ana y Pedro", estado, SNAPSHOT)
    assert out is not None
    assert out["proposed_actions"][0]["action"] == "crear_vendedores"
    nombres = [
        v["nombre"] for v in out["proposed_actions"][0]["params"]["vendedores"]
    ]
    assert nombres == ["Ana", "Pedro"]


def test_intentar_local_omitir_vendedores():
    estado = fusionar_estado(
        SNAPSHOT,
        {
            "confirmados": {nombre: True for nombre in (
                "datos_generales",
                "responsable_iva",
                "responsable_inc",
                "facturacion_electronica",
                "caja_diaria",
                "tipo_operacion",
                "inventario",
                "propina",
                "bolsa",
                "domicilio",
            )},
            "omitidos": {},
        },
    )
    out = intentar_respuesta_local("omitir por ahora", estado, SNAPSHOT)
    assert out is not None
    assert out["proposed_actions"][0]["action"] == "omitir_vendedores"


def test_cupo_agotado_no_llama_a_ia():
    repo = _Repo(usadas=50)
    cliente = SimpleNamespace(interpretar=MagicMock())
    orquestador = _orquestador(repo, cliente)
    with (
        patch(
            "ewoa.core.services.parametrizacion_agente.orquestador.hidratar",
            return_value=SNAPSHOT,
        ),
        patch(
            "ewoa.core.services.parametrizacion_agente.orquestador."
            "limite_interacciones",
            return_value=50,
        ),
    ):
        data = orquestador.procesar_mensaje(_usuario(), SimpleNamespace(), "hola")
    cliente.interpretar.assert_not_called()
    assert repo.consumidas == 0
    assert data["cupo"]["agotado"] is True
    assert "límite" in repo.mensajes[-1]["contenido"]


@pytest.mark.django_db
def test_repetir_si_con_propuesta_aplica_sin_ia():
    repo = _Repo()
    repo.sesion.slots["propuesta_pendiente"] = {
        "actions": [
            {
                "action": "actualizar_datos_generales",
                "params": SNAPSHOT["datos_generales"],
            }
        ]
    }
    cliente = SimpleNamespace(interpretar=MagicMock())
    orquestador = _orquestador(repo, cliente)
    with (
        patch(
            "ewoa.core.services.parametrizacion_agente.orquestador.hidratar",
            return_value=SNAPSHOT,
        ),
        patch(
            "ewoa.core.services.parametrizacion_agente.orquestador."
            "limite_interacciones",
            return_value=50,
        ),
        patch(
            "ewoa.core.services.parametrizacion_agente.orquestador."
            "resolve_tenant_db_alias",
            return_value="default",
        ),
        patch(
            "ewoa.core.services.parametrizacion_agente.orquestador.despachar",
            return_value={},
        ) as despacho,
    ):
        data = orquestador.procesar_mensaje(
            _usuario(),
            SimpleNamespace(),
            "Sí, están correctos",
        )
    cliente.interpretar.assert_not_called()
    despacho.assert_called_once()
    assert data["puede_confirmar"] is False
    assert leer_slots(repo.sesion.slots)["confirmados"]["datos_generales"]


def test_confianza_baja_no_parametriza():
    repo = _Repo()
    cliente = SimpleNamespace(
        interpretar=MagicMock(
            return_value={
                "message": "¿Está registrada como responsable de IVA?",
                "extractions": [
                    {
                        "slot": "responsable_iva",
                        "value": True,
                        "confidence": "low",
                    }
                ],
                "proposed_actions": [
                    {
                        "action": "actualizar_responsable_iva",
                        "params": {"responsable_iva": True},
                    }
                ],
                "requires_confirmation": False,
                "confirma_pendiente": True,
            }
        )
    )
    orquestador = _orquestador(repo, cliente)
    with (
        patch(
            "ewoa.core.services.parametrizacion_agente.orquestador.hidratar",
            return_value=SNAPSHOT,
        ),
        patch(
            "ewoa.core.services.parametrizacion_agente.orquestador."
            "limite_interacciones",
            return_value=50,
        ),
        patch(
            "ewoa.core.services.parametrizacion_agente.orquestador.despachar"
        ) as despacho,
    ):
        data = orquestador.procesar_mensaje(
            _usuario(), SimpleNamespace(), "creo que sí manejo IVA"
        )
    despacho.assert_not_called()
    assert data["puede_confirmar"] is False
    assert repo.consumidas == 1


@pytest.mark.django_db
def test_varias_acciones_esperan_confirmacion_y_luego_se_aplican():
    repo = _Repo()
    acciones = [
        {
            "action": "actualizar_responsable_iva",
            "params": {"responsable_iva": True},
        },
        {
            "action": "actualizar_manejo_inventario",
            "params": {"maneja_existencias": True},
        },
        {
            "action": "crear_formas_pago",
            "params": {
                "formas_pago": [
                    {"descripcion": "Efectivo", "metodo_pago_dian": 1}
                ]
            },
        },
    ]
    cliente = SimpleNamespace(
        interpretar=MagicMock(
            return_value={
                "message": "Entiendo inventario, IVA y efectivo. ¿Es correcto?",
                "extractions": [
                    {"slot": "responsable_iva", "value": True, "confidence": "high"},
                    {"slot": "inventario", "value": True, "confidence": "high"},
                    {"slot": "formas_pago", "value": True, "confidence": "high"},
                ],
                "proposed_actions": acciones,
                "requires_confirmation": True,
                "confirma_pendiente": False,
            }
        )
    )
    orquestador = _orquestador(repo, cliente)
    with (
        patch(
            "ewoa.core.services.parametrizacion_agente.orquestador.hidratar",
            return_value=SNAPSHOT,
        ),
        patch(
            "ewoa.core.services.parametrizacion_agente.orquestador."
            "limite_interacciones",
            return_value=50,
        ),
        patch(
            "ewoa.core.services.parametrizacion_agente.orquestador."
            "resolve_tenant_db_alias",
            return_value="default",
        ),
        patch(
            "ewoa.core.services.parametrizacion_agente.orquestador.despachar",
            return_value={},
        ) as despacho,
    ):
        previa = orquestador.procesar_mensaje(
            _usuario(), SimpleNamespace(), "soy responsable de IVA y manejo inventario"
        )
        assert previa["puede_confirmar"] is True
        despacho.assert_not_called()
        assert repo.consumidas == 1
        usadas = repo.sesion.interacciones_usadas
        orquestador.confirmar(_usuario(), SimpleNamespace(), True)
    assert repo.sesion.interacciones_usadas == usadas
    assert despacho.call_count == 3
    slots = leer_slots(repo.sesion.slots)
    assert slots["confirmados"]["responsable_iva"] is True
    assert slots["confirmados"]["inventario"] is True
    assert slots["confirmados"]["formas_pago"] is True
    estado = fusionar_estado(
        {**SNAPSHOT, "responsable_iva": True, "inventario": True},
        slots,
    )
    assert estado["responsable_iva"]["faltante"] is False
    assert estado["inventario"]["faltante"] is False
    assert estado["formas_pago"]["faltante"] is False


@pytest.mark.django_db
def test_error_de_servicio_no_marca_el_slot():
    repo = _Repo()
    repo.sesion.slots["propuesta_pendiente"] = {
        "actions": [
            {
                "action": "actualizar_responsable_iva",
                "params": {"responsable_iva": True},
            }
        ]
    }
    orquestador = _orquestador(repo, SimpleNamespace())
    with (
        patch(
            "ewoa.core.services.parametrizacion_agente.orquestador.hidratar",
            return_value=SNAPSHOT,
        ),
        patch(
            "ewoa.core.services.parametrizacion_agente.orquestador."
            "limite_interacciones",
            return_value=50,
        ),
        patch(
            "ewoa.core.services.parametrizacion_agente.orquestador."
            "resolve_tenant_db_alias",
            return_value="default",
        ),
        patch(
            "ewoa.core.services.parametrizacion_agente.orquestador.despachar",
            side_effect=RuntimeError("la base rechazó el cambio"),
        ),
    ):
        data = orquestador.confirmar(_usuario(), SimpleNamespace(), True)
    assert "no pude completarla" in data["mensajes"][-1]["contenido"]
    assert "responsable_iva" not in leer_slots(repo.sesion.slots)["confirmados"]
    assert data["puede_confirmar"] is True
    assert repo.consumidas == 0


def test_normalizar_respuesta_exige_message():
    with pytest.raises(Exception):
        normalizar_respuesta({"proposed_actions": []})


def test_tipo_operacion_no_aplica_sin_caja_diaria():
    estado = fusionar_estado(
        SNAPSHOT,
        {"confirmados": {"caja_diaria": True}, "omitidos": {}},
    )
    assert estado["caja_diaria"]["confirmado"] is True
    assert estado["tipo_operacion"]["confirmado"] is True
    assert estado["tipo_operacion"]["faltante"] is False
    assert estado["tipo_operacion"]["valor_aplicado"] == "no_aplica"


def test_consultar_sin_conversacion_no_crea_sesion():
    class _RepoVacio(_Repo):
        def obtener_en_curso(self, user):
            del user
            return None

        def crear(self, user):
            del user
            raise AssertionError("consultar no debe crear sesión")

    data = _orquestador(_RepoVacio(), SimpleNamespace()).consultar_en_curso(
        _usuario()
    )
    assert data == {"sesion_en_curso": False}


def test_consultar_sesion_sin_mensajes_no_reanuda():
    data = _orquestador(_Repo(), SimpleNamespace()).consultar_en_curso(_usuario())
    assert data == {"sesion_en_curso": False}


def test_consultar_con_mensajes_reanuda():
    repo = _Repo()
    repo.mensajes.append(
        {
            "id": 1,
            "rol": "assistant",
            "contenido": "Hola",
            "metadata": {},
            "created_at": "2026-10-06T00:00:00",
        }
    )
    data = _orquestador(repo, SimpleNamespace()).consultar_en_curso(_usuario())
    assert data == {"sesion_en_curso": True, "sesion_id": 7}


def test_forma_pago_credito_usa_plazo_del_servicio():
    capturados: list = []

    def _crear(_user, serializer):
        capturados.append(dict(serializer.initial_data))
        nombre = serializer.initial_data["descripcion"]
        return {"data": {"descripcion": nombre}}

    accion = {
        "action": "crear_formas_pago",
        "params": {
            "formas_pago": [
                {"descripcion": "Crédito", "metodo_pago_dian": 2},
                {"descripcion": "Efectivo", "metodo_pago_dian": 1},
            ]
        },
    }
    with (
        patch(
            "ewoa.core.services.parametrizacion_agente.dispatcher."
            "FormaPagoService.create_forma_pago",
            side_effect=_crear,
        ),
        patch(
            "ewoa.core.services.parametrizacion_agente.dispatcher."
            "FormaDePagoSerializer",
            side_effect=lambda data: SimpleNamespace(initial_data=data),
        ),
    ):
        despachar(_usuario(), None, accion)

    esperado = FormaPagoService.plazo_credito_parametrizacion()
    assert esperado == {"dias": 30, "porc_valor": 100, "porc_iva": 100}
    assert capturados[0]["plazos"] == [esperado]
    assert capturados[1]["plazos"] == []
