import pytest

from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp
from ewoa.mcp.protocol.headers import (
    decodificar_valor_header,
    validar_headers,
    validar_origin,
)


def test_acepta_headers_que_coinciden_con_el_cuerpo():
    validar_headers(
        headers={
            "MCP-Protocol-Version": "2026-07-28",
            "Mcp-Method": "tools/call",
            "Mcp-Name": "buscar_productos",
        },
        metodo="tools/call",
        nombre="buscar_productos",
    )


def test_usa_version_por_defecto_cuando_falta_header_de_protocolo():
    version = validar_headers(
        headers={"Mcp-Method": "tools/list"},
        metodo="tools/list",
        nombre=None,
    )

    assert version == "2025-11-25"


def test_rechaza_version_de_protocolo_no_soportada():
    with pytest.raises(ErrorMcp) as exc:
        validar_headers(
            headers={
                "MCP-Protocol-Version": "1999-01-01",
                "Mcp-Method": "tools/list",
            },
            metodo="tools/list",
            nombre=None,
        )

    assert exc.value.codigo == CodigoError.PETICION_INVALIDA
    assert "no soportada" in exc.value.mensaje
    assert "1999-01-01" in exc.value.mensaje


def test_rechaza_cuando_el_header_de_metodo_no_coincide_con_el_cuerpo():
    with pytest.raises(ErrorMcp) as exc:
        validar_headers(
            headers={
                "MCP-Protocol-Version": "2026-07-28",
                "Mcp-Method": "tools/list",
            },
            metodo="tools/call",
            nombre="buscar_productos",
        )

    assert exc.value.codigo == CodigoError.HEADERS_NO_COINCIDEN
    assert "'Mcp-Method' no coincide" in exc.value.mensaje


def test_rechaza_cuando_el_header_de_nombre_no_coincide_con_el_cuerpo():
    with pytest.raises(ErrorMcp) as exc:
        validar_headers(
            headers={
                "MCP-Protocol-Version": "2026-07-28",
                "Mcp-Method": "tools/call",
                "Mcp-Name": "otro_tool",
            },
            metodo="tools/call",
            nombre="buscar_productos",
        )

    assert exc.value.codigo == CodigoError.HEADERS_NO_COINCIDEN
    assert "'Mcp-Name' no coincide" in exc.value.mensaje


def test_decodifica_nombre_codificado_en_base64():
    # La revisión 2026-07-28 permite =?base64?VALOR?= cuando el nombre no es ASCII.
    assert decodificar_valor_header("=?base64?YnVzY2FyX3Byb2R1Y3Rvcw==?=") == (
        "buscar_productos"
    )


def test_devuelve_el_valor_tal_cual_si_no_esta_codificado():
    assert decodificar_valor_header("tools/list") == "tools/list"


def test_origin_ausente_es_aceptado():
    validar_origin(None, permitidos=["https://chatgpt.com"])


def test_origin_permitido_es_aceptado():
    validar_origin("https://chatgpt.com", permitidos=["https://chatgpt.com"])


def test_origin_no_permitido_es_rechazado():
    with pytest.raises(ErrorMcp) as exc:
        validar_origin("https://malicioso.example", permitidos=["https://chatgpt.com"])

    assert exc.value.codigo == CodigoError.PETICION_INVALIDA
    assert "Origen no permitido" in exc.value.mensaje


def test_header_de_metodo_vacio_es_rechazado_en_revision_reciente():
    with pytest.raises(ErrorMcp) as exc:
        validar_headers(
            headers={"MCP-Protocol-Version": "2026-07-28", "Mcp-Method": ""},
            metodo="tools/list",
            nombre=None,
        )

    assert exc.value.codigo == CodigoError.PETICION_INVALIDA
    assert "Mcp-Method" in exc.value.mensaje


def test_rechaza_header_de_nombre_en_metodo_que_no_declara_nombre():
    # El borde pudo autorizar por ese 'Mcp-Name'; aquí no corresponde a nada.
    with pytest.raises(ErrorMcp) as exc:
        validar_headers(
            headers={
                "MCP-Protocol-Version": "2026-07-28",
                "Mcp-Method": "tools/list",
                "Mcp-Name": "borrar_todo",
            },
            metodo="tools/list",
            nombre=None,
        )

    assert exc.value.codigo == CodigoError.HEADERS_NO_COINCIDEN
    assert "no declara nombre" in exc.value.mensaje


def test_rechaza_tools_call_sin_header_de_nombre():
    with pytest.raises(ErrorMcp) as exc:
        validar_headers(
            headers={
                "MCP-Protocol-Version": "2026-07-28",
                "Mcp-Method": "tools/call",
            },
            metodo="tools/call",
            nombre="buscar_productos",
        )

    assert exc.value.codigo == CodigoError.PETICION_INVALIDA
    assert "exige el header" in exc.value.mensaje


def test_rechaza_tools_call_cuando_el_cuerpo_no_declara_nombre():
    # Falta el nombre en el cuerpo: es una petición malformada, y eso se decide
    # antes de comparar el espejo.
    with pytest.raises(ErrorMcp) as exc:
        validar_headers(
            headers={
                "MCP-Protocol-Version": "2026-07-28",
                "Mcp-Method": "tools/call",
                "Mcp-Name": "buscar_productos",
            },
            metodo="tools/call",
            nombre=None,
        )

    assert exc.value.codigo == CodigoError.PETICION_INVALIDA
    assert "'name' o 'uri'" in exc.value.mensaje


def test_rechaza_base64_con_caracteres_fuera_del_alfabeto():
    # Decodificar en laxo permitiría que este header y 'YnVzY2Fy...' sin los '!!!'
    # dieran el mismo nombre: un gateway estricto vería otra cosa que el servidor.
    with pytest.raises(ErrorMcp) as exc:
        decodificar_valor_header("=?base64?YnVzY2Fy!!!X3Byb2R1Y3Rvcw==?=")

    assert exc.value.codigo == CodigoError.PETICION_INVALIDA
    assert "no se pudo decodificar" in exc.value.mensaje


def test_decodifica_nombre_no_ascii():
    # El motivo de existir de =?base64?...?= es justamente el nombre no ASCII.
    assert decodificar_valor_header("=?base64?Y29uc3VsdGFyX2HDsW8=?=") == (
        "consultar_año"
    )


def test_origin_es_rechazado_cuando_no_hay_ningun_permitido():
    with pytest.raises(ErrorMcp) as exc:
        validar_origin("https://chatgpt.com", permitidos=[])

    assert exc.value.codigo == CodigoError.PETICION_INVALIDA
    assert "Origen no permitido" in exc.value.mensaje


def test_nombre_vacio_en_el_cuerpo_se_trata_como_ausente():
    """Un nombre vacío no es un nombre: debe seguir la misma regla que su ausencia.

    El header usa criterio de verdad para decidir si llegó, así que el cuerpo
    debe usar el mismo. Mezclar ``is None`` con falsedad producía un mensaje que
    afirmaba que ``tools/list`` exige ``Mcp-Name``, lo que manda al que depura
    al sitio equivocado.
    """
    validar_headers(
        headers={
            "MCP-Protocol-Version": "2026-07-28",
            "Mcp-Method": "tools/list",
        },
        metodo="tools/list",
        nombre="",
    )


def test_nombre_vacio_en_metodo_que_exige_nombre_es_peticion_invalida():
    with pytest.raises(ErrorMcp) as exc:
        validar_headers(
            headers={
                "MCP-Protocol-Version": "2026-07-28",
                "Mcp-Method": "tools/call",
                "Mcp-Name": "",
            },
            metodo="tools/call",
            nombre="",
        )

    assert exc.value.codigo == CodigoError.PETICION_INVALIDA
    assert "'name' o 'uri'" in exc.value.mensaje


def test_rechaza_header_de_nombre_en_otra_caja_en_metodo_que_no_declara_nombre():
    """La caja del nombre del header no puede eludir el fail-closed del espejo.

    En HTTP 'mcp-name' y 'Mcp-Name' son el mismo header, así que el gateway pudo
    autorizar por él. Si aquí se lee con caja exacta, el espejo no se ve y la
    petición pasa: es el fail-open cerrado en el commit anterior, reabierto para
    cualquier grafía distinta.
    """
    with pytest.raises(ErrorMcp) as exc:
        validar_headers(
            headers={
                "MCP-Protocol-Version": "2026-07-28",
                "Mcp-Method": "tools/list",
                "mcp-name": "borrar_todo",
            },
            metodo="tools/list",
            nombre=None,
        )

    assert exc.value.codigo == CodigoError.HEADERS_NO_COINCIDEN
    assert "no declara nombre" in exc.value.mensaje


def test_rechaza_el_mismo_header_repetido_con_distinta_caja():
    # No hay forma de saber cuál de las dos grafías vio el gateway.
    with pytest.raises(ErrorMcp) as exc:
        validar_headers(
            headers={
                "MCP-Protocol-Version": "2026-07-28",
                "Mcp-Method": "tools/call",
                "Mcp-Name": "buscar_productos",
                "mcp-name": "borrar_todo",
            },
            metodo="tools/call",
            nombre="buscar_productos",
        )

    assert exc.value.codigo == CodigoError.PETICION_INVALIDA
    assert "más de una vez" in exc.value.mensaje


def test_acepta_headers_enviados_en_minuscula():
    # Un cliente HTTP/2 manda todos los nombres de header en minúscula.
    validar_headers(
        headers={
            "mcp-protocol-version": "2026-07-28",
            "mcp-method": "tools/call",
            "mcp-name": "buscar_productos",
        },
        metodo="tools/call",
        nombre="buscar_productos",
    )


def test_header_de_nombre_vacio_codificado_se_trata_como_ausente():
    # '=?base64?=' es otra forma de escribir el vacío. Debe dar la misma señal
    # que 'Mcp-Name: ""', no la de discrepancia, o el atacante elige qué código
    # provocar.
    with pytest.raises(ErrorMcp) as exc:
        validar_headers(
            headers={
                "MCP-Protocol-Version": "2026-07-28",
                "Mcp-Method": "tools/call",
                "Mcp-Name": "=?base64?=",
            },
            metodo="tools/call",
            nombre="buscar_productos",
        )

    assert exc.value.codigo == CodigoError.PETICION_INVALIDA
    assert "exige el header" in exc.value.mensaje


def test_no_decodifica_base64_en_el_header_de_metodo():
    # Los nombres de método son ASCII y un conjunto cerrado, así que admitir la
    # codificación solo ampliaría la superficie de desacuerdo con el gateway.
    # '=?base64?dG9vbHMvbGlzdA==?=' es 'tools/list' codificado.
    with pytest.raises(ErrorMcp) as exc:
        validar_headers(
            headers={
                "MCP-Protocol-Version": "2026-07-28",
                "Mcp-Method": "=?base64?dG9vbHMvbGlzdA==?=",
            },
            metodo="tools/list",
            nombre=None,
        )

    assert exc.value.codigo == CodigoError.HEADERS_NO_COINCIDEN
    assert "'Mcp-Method' no coincide" in exc.value.mensaje


def test_acepta_base64_canonico():
    assert decodificar_valor_header("=?base64?YQ==?=") == "a"


def test_rechaza_base64_no_canonico():
    # 'YQ==', 'YR==' y 'YS==' decodifican los tres a 'a' porque Python descarta
    # los bits sobrantes del último grupo. Un decodificador estricto de otro
    # lenguaje rechazaría dos de los tres, y esa discrepancia entre el borde y
    # el servidor es la que se quiere cerrar.
    for valor in ["=?base64?YR==?=", "=?base64?YS==?="]:
        with pytest.raises(ErrorMcp) as exc:
            decodificar_valor_header(valor)

        assert exc.value.codigo == CodigoError.PETICION_INVALIDA
        assert "canónico" in exc.value.mensaje


def test_rechaza_valor_de_header_no_textual():
    # En una frontera, un valor que no es texto debe salir como -32600 y no como
    # un TypeError que el cliente vería como 500.
    with pytest.raises(ErrorMcp) as exc:
        validar_headers(
            headers={
                "MCP-Protocol-Version": "2026-07-28",
                "Mcp-Method": b"tools/list",
            },
            metodo="tools/list",
            nombre=None,
        )

    assert exc.value.codigo == CodigoError.PETICION_INVALIDA
    assert "texto" in exc.value.mensaje


def test_rechaza_lista_de_origenes_permitidos_mal_configurada():
    # 'in' sobre una cadena compara subcadenas, así que un origen de una sola
    # letra pasaría. Ocurre al leer la lista de una variable de entorno sin
    # partirla por comas.
    with pytest.raises(ErrorMcp) as exc:
        validar_origin("h", permitidos="https://chatgpt.com")

    assert exc.value.codigo == CodigoError.ERROR_INTERNO
    assert "mal configurada" in exc.value.mensaje


def test_un_header_ajeno_repetido_no_tumba_la_peticion():
    """La ambigüedad de caja solo importa en los headers por los que filtra el borde."""
    validar_headers(
        headers={
            "MCP-Protocol-Version": "2026-07-28",
            "Mcp-Method": "tools/list",
            "Content-Type": "application/json",
            "content-type": "application/json",
        },
        metodo="tools/list",
        nombre=None,
    )


def test_devuelve_la_version_negociada():
    # La vista la necesita para contrastarla con la declarada en '_meta'.
    version = validar_headers(
        headers={
            "MCP-Protocol-Version": "2025-11-25",
            "Mcp-Method": "tools/list",
        },
        metodo="tools/list",
        nombre=None,
    )

    assert version == "2025-11-25"


def test_una_revision_antigua_no_necesita_los_headers_espejo():
    # 'Mcp-Method' y 'Mcp-Name' nacieron con 2026-07-28: exigirlos antes
    # rompería a los clientes que hablan las revisiones anteriores.
    version = validar_headers(
        headers={"MCP-Protocol-Version": "2025-06-18"},
        metodo="tools/call",
        nombre="buscar_productos",
    )

    assert version == "2025-06-18"


def test_una_revision_reciente_exige_header_de_metodo():
    with pytest.raises(ErrorMcp) as exc:
        validar_headers(
            headers={"MCP-Protocol-Version": "2026-07-28"},
            metodo="tools/list",
            nombre=None,
        )

    assert exc.value.codigo == CodigoError.PETICION_INVALIDA
    assert "Mcp-Method" in exc.value.mensaje


def test_una_revision_antigua_valida_el_espejo_de_metodo_si_llega():
    # Un espejo que contradice al cuerpo es una contradicción en cualquier
    # versión: el borde pudo decidir por él.
    with pytest.raises(ErrorMcp) as exc:
        validar_headers(
            headers={
                "MCP-Protocol-Version": "2025-06-18",
                "Mcp-Method": "tools/list",
            },
            metodo="tools/call",
            nombre="buscar_productos",
        )

    assert exc.value.codigo == CodigoError.HEADERS_NO_COINCIDEN
    assert "'Mcp-Method' no coincide" in exc.value.mensaje


def test_una_revision_antigua_rechaza_el_nombre_espejo_en_metodo_sin_nombre():
    with pytest.raises(ErrorMcp) as exc:
        validar_headers(
            headers={
                "MCP-Protocol-Version": "2025-11-25",
                "Mcp-Name": "borrar_todo",
            },
            metodo="tools/list",
            nombre=None,
        )

    assert exc.value.codigo == CodigoError.HEADERS_NO_COINCIDEN
    assert "no declara nombre" in exc.value.mensaje


def test_una_revision_antigua_rechaza_el_nombre_espejo_que_contradice():
    with pytest.raises(ErrorMcp) as exc:
        validar_headers(
            headers={
                "MCP-Protocol-Version": "2025-06-18",
                "Mcp-Method": "tools/call",
                "Mcp-Name": "otro_tool",
            },
            metodo="tools/call",
            nombre="buscar_productos",
        )

    assert exc.value.codigo == CodigoError.HEADERS_NO_COINCIDEN
    assert "'Mcp-Name' no coincide" in exc.value.mensaje


def test_la_version_no_soportada_enumera_las_admitidas_en_los_datos():
    # Enumerarlas deja al cliente renegociar en vez de solo fallar.
    with pytest.raises(ErrorMcp) as exc:
        validar_headers(
            headers={
                "MCP-Protocol-Version": "2025-03-26",
                "Mcp-Method": "tools/list",
            },
            metodo="tools/list",
            nombre=None,
        )

    assert exc.value.datos["versiones_soportadas"] == [
        "2025-06-18",
        "2025-11-25",
        "2026-07-28",
    ]
