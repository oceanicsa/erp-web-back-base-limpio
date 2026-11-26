import pytest
from django.core.cache import cache

from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp
from ewoa.mcp.security.throttling import PREFIJO, consumir_cupo

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _limpiar_cupos():
    for clave in ("prueba-a", "prueba-b", "prueba-c", "prueba-d"):
        cache.delete(f"{PREFIJO}{clave}")
    yield
    for clave in ("prueba-a", "prueba-b", "prueba-c", "prueba-d"):
        cache.delete(f"{PREFIJO}{clave}")


def test_permite_hasta_el_limite():
    for _ in range(5):
        consumir_cupo("prueba-a", limite=5, ventana_segundos=60)


def test_bloquea_al_superar_el_limite():
    for _ in range(5):
        consumir_cupo("prueba-b", limite=5, ventana_segundos=60)

    with pytest.raises(ErrorMcp) as exc:
        consumir_cupo("prueba-b", limite=5, ventana_segundos=60)

    assert exc.value.codigo == CodigoError.LIMITE_EXCEDIDO


def test_las_claves_son_independientes():
    for _ in range(5):
        consumir_cupo("prueba-c", limite=5, ventana_segundos=60)

    consumir_cupo("prueba-d", limite=5, ventana_segundos=60)
