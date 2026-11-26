import pytest

from ewoa.mcp.constants import VERSIONES_ACEPTADAS
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp
from ewoa.mcp.protocol.versiones import (
    _FORMATO_DE_REVISION,
    VERSION_SIN_HANDSHAKE,
    exige_headers_espejo,
    negociar_version,
    version_declarada_en_meta,
)


def test_las_tres_revisiones_estan_admitidas():
    for version in ("2025-06-18", "2025-11-25", "2026-07-28"):
        assert negociar_version(version) == version


def test_una_revision_desconocida_enumera_las_admitidas():
    with pytest.raises(ErrorMcp) as exc:
        negociar_version("2024-01-01")

    assert exc.value.codigo == CodigoError.PETICION_INVALIDA
    assert exc.value.datos["versiones_soportadas"] == [
        "2025-06-18",
        "2025-11-25",
        "2026-07-28",
    ]


def test_la_revision_mas_antigua_sin_header_de_version_no_se_admite():
    # 2025-03-26 es la única que no define MCP-Protocol-Version.
    with pytest.raises(ErrorMcp):
        negociar_version("2025-03-26")


def test_solo_la_revision_nueva_exige_los_headers_espejo():
    assert exige_headers_espejo("2026-07-28") is True
    assert exige_headers_espejo("2025-11-25") is False
    assert exige_headers_espejo("2025-06-18") is False


def test_todas_las_revisiones_admitidas_usan_el_esquema_de_fecha_iso():
    """Recorre el conjunto real para que no pueda divergir de la suposición.

    El orden entre revisiones se compara como texto, y eso solo es correcto con
    fechas ISO de ancho fijo. El test de arriba fija tres cadenas escritas a
    mano, así que una cuarta revisión mal nombrada lo dejaría verde: '1.0' se
    ordenaría por debajo de 2026-07-28 y volvería opcionales los headers
    espejo, que es un fail-open silencioso.
    """
    for version in VERSIONES_ACEPTADAS:
        assert _FORMATO_DE_REVISION.match(version), version


def test_la_constante_de_corte_es_la_revision_sin_handshake():
    assert VERSION_SIN_HANDSHAKE == "2026-07-28"


def test_lee_la_version_declarada_en_meta():
    parametros = {
        "_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28"},
    }

    assert version_declarada_en_meta(parametros) == "2026-07-28"


def test_devuelve_none_cuando_no_hay_meta():
    assert version_declarada_en_meta({}) is None


def test_meta_que_no_es_diccionario_no_revienta():
    assert version_declarada_en_meta({"_meta": "cualquier cosa"}) is None
