from django.apps import apps

from ewoa.mcp.constants import PROTOCOL_VERSION, VERSIONES_ACEPTADAS


def test_app_mcp_registrada():
    assert apps.is_installed("ewoa.mcp")


def test_version_de_protocolo_es_la_esperada():
    """Guardia deliberado contra subir la versión del protocolo sin revisarla.

    La versión determina qué headers se exigen y cómo se valida cada petición,
    así que cambiarla sin ajustar el validador de headers rompería el servidor
    en silencio. Este test obliga a que el cambio sea consciente.

    La segunda aserción es hoy una tautología, porque ``VERSIONES_ACEPTADAS`` se
    deriva de ``PROTOCOL_VERSION``. Se mantiene como invariante: el día que la
    lista incorpore versiones antiguas declaradas aparte, seguirá garantizando
    que el servidor acepta la versión que anuncia.
    """
    assert PROTOCOL_VERSION == "2026-07-28"
    assert PROTOCOL_VERSION in VERSIONES_ACEPTADAS
