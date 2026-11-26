import pytest

from ewoa.mcp.models import McpAuditEntry
from ewoa.mcp.services.auditoria_service import registrar_llamada
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _limpiar_auditoria():
    McpAuditEntry.objects.all().delete()
    yield
    McpAuditEntry.objects.all().delete()


def test_registra_una_llamada_exitosa():
    usuario = UserFactory()

    registrar_llamada(
        usuario_id=usuario.id,
        empresa_id=42,
        client_id="abc",
        tool="buscar_productos",
        argumentos={"texto": "coca"},
        filas_devueltas=3,
        duracion_ms=87,
        exitoso=True,
        jti="j-1",
    )

    entrada = McpAuditEntry.objects.get(jti="j-1")
    assert entrada.tool == "buscar_productos"
    assert entrada.filas_devueltas == 3
    assert entrada.exitoso is True


def test_registra_un_fallo_con_su_mensaje():
    registrar_llamada(
        usuario_id=1,
        empresa_id=42,
        client_id="abc",
        tool="buscar_productos",
        argumentos={},
        filas_devueltas=0,
        duracion_ms=5,
        exitoso=False,
        jti="j-2",
        mensaje_error="Permiso faltante",
    )

    assert McpAuditEntry.objects.get(jti="j-2").mensaje_error == "Permiso faltante"


def test_los_argumentos_sensibles_no_se_guardan_en_claro():
    registrar_llamada(
        usuario_id=1,
        empresa_id=42,
        client_id="abc",
        tool="buscar_productos",
        argumentos={"texto": "coca", "password": "secreto"},
        filas_devueltas=0,
        duracion_ms=5,
        exitoso=True,
        jti="j-3",
    )

    guardados = McpAuditEntry.objects.get(jti="j-3").argumentos
    assert guardados["texto"] == "coca"
    assert guardados["password"] == "***"
