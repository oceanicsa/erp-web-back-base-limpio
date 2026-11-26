"""
Configuración global de pytest para el proyecto ERP.
"""

import logging
import os
from unittest import mock as unittest_mock

import pytest
from rest_framework.test import APIClient, RequestsClient

from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.models.pais import Ciudad, Pais, Region
from ewoa.common.models.tercero import Tercero, TipoDeIdentificacion
from ewoa.core.models import (
    Concepto,
    CondicionPago,
    Disenio,
    UnidadDeMedida,
    UnidadDeNegocio,
)
from ewoa.core.models.configuracion_general import (
    ConfiguracionGeneral,
    ConfiguracionGeneralOpciones,
)
from ewoa.core.tests.factories import (
    CentroDeCostoFactory,
    CiudadFactory,
    ConceptoFactory,
    CondicionPagoFactory,
    DisenioFactory,
    PaisFactory,
    RegionFactory,
    SuscriptorContactoFactory,
    SuscriptorEmpresaFactory,
    SuscriptorFactory,
    SuscriptorRestriccionFactory,
    TerceroFactory,
    TipoDeIdentificacionFactory,
    TipoDeInventarioFactory,
    UnidadDeMedidaFactory,
    UnidadDeNegocioFactory,
)
from ewoa.inventory.models.grupo import Grupo, Subgrupo
from ewoa.inventory.models.tipo_inventario import TipoDeInventario
from ewoa.inventory.tests.factories import GrupoFactory, SubgrupoFactory
from ewoa.users.models import User
from ewoa.users.tests.factories import AdminFactory, UserFactory

logger = logging.getLogger(__name__)


@pytest.fixture(autouse=True)
def _silence_auditlog_signals(request):
    """Desconecta señales de bitácora durante tests.

    Evita IntegrityError en teardown: al hacer rollback el usuario actor ya no
    existe y ``log_delete``/`log_update` intentan insertar en ``audit_logentry``.

    Opt-in: marcar el test con ``@pytest.mark.auditlog`` deja las señales
    activas (tests que afirman creación de ``LogEntry``).
    """
    if request.node.get_closest_marker("auditlog"):
        yield
        return

    from ewoa.audit.registry import auditlog

    modelos = list(auditlog._registry.keys())
    for model in modelos:
        auditlog._disconnect_signals(model)
    try:
        yield
    finally:
        for model in modelos:
            if model in auditlog._registry:
                auditlog._connect_signals(model)


@pytest.fixture(autouse=True)
def _tipo_documento_columna_compromete_inventario_default(db):
    """
    BD de pytest puede tener ``compromete_inventario`` NOT NULL sin campo Django.
    """
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute(
            """
            DO $$ BEGIN ALTER TABLE inp_tipo_documento ALTER COLUMN
            compromete_inventario SET DEFAULT FALSE; EXCEPTION WHEN undefined_column
            THEN NULL; END $$;
            """

        )


ALLOWED_TEST_DOMAIN = ".test.com"


@pytest.fixture
def mocker():
    """Compatibilidad mínima con pytest-mock (no está en dependencias del proyecto).

    Soporta ``mocker.patch`` y ``mocker.Mock`` usados en tests de gamificación Oceanic;
    detiene los patches al finalizar el test.
    """
    patches: list = []

    class _Mocker:
        Mock = unittest_mock.MagicMock
        MagicMock = unittest_mock.MagicMock
        ANY = unittest_mock.ANY
        call = unittest_mock.call

        def patch(self, *args, **kwargs):
            patcher = unittest_mock.patch(*args, **kwargs)
            started = patcher.start()
            patches.append(patcher)
            return started

        def patch_object(self, *args, **kwargs):
            patcher = unittest_mock.patch.object(*args, **kwargs)
            started = patcher.start()
            patches.append(patcher)
            return started

    yield _Mocker()
    for patcher in reversed(patches):
        patcher.stop()


@pytest.fixture(autouse=True)
def media_storage(settings, tmpdir):
    settings.MEDIA_ROOT = tmpdir.strpath


@pytest.fixture(autouse=True)
def _limpiar_thread_locals_middleware():
    """
    Evita que set_current_user/db de un test contamine al siguiente.
    """
    from ewoa.mcp.utils.db_schema import limpiar_cache_columnas

    limpiar_cache_columnas()
    yield
    from ewoa.core import middleware as mw

    for attr in (
        "current_user",
        "current_empresa",
        "current_db_name",
        "force_default_db",
    ):
        if hasattr(mw._thread_locals, attr):
            delattr(mw._thread_locals, attr)
    limpiar_cache_columnas()


@pytest.fixture
def user() -> User:
    return UserFactory()


@pytest.fixture
def admin() -> User:
    return AdminFactory()


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()


@pytest.fixture
def request_client() -> RequestsClient:
    return RequestsClient()


@pytest.fixture
def concepto() -> Concepto:
    return ConceptoFactory()


@pytest.fixture
def centro_costos() -> CentroDeCosto:
    return CentroDeCostoFactory()


@pytest.fixture
def pais() -> Pais:
    return PaisFactory()


@pytest.fixture
def disenio() -> Disenio:
    return DisenioFactory()


@pytest.fixture
def grupo() -> Grupo:
    return GrupoFactory()


@pytest.fixture
def tipo_inventario() -> TipoDeInventario:
    return TipoDeInventarioFactory()


@pytest.fixture
def unidad_medida() -> UnidadDeMedida:
    return UnidadDeMedidaFactory()


@pytest.fixture
def subgrupo() -> Subgrupo:
    return SubgrupoFactory()


@pytest.fixture
def Region() -> Region:
    return RegionFactory()


@pytest.fixture
def tercero() -> Tercero:
    return TerceroFactory()


@pytest.fixture
def proveedor() -> Tercero:
    return TerceroFactory(es_proveedor=True, es_cliente=False)


@pytest.fixture
def cliente() -> Tercero:
    return TerceroFactory(es_proveedor=False, es_cliente=True)


@pytest.fixture
def condiciones_pago() -> CondicionPago:
    return CondicionPagoFactory()


@pytest.fixture
def ciudad() -> Ciudad:
    return CiudadFactory()


@pytest.fixture
def tipo_identificacion() -> TipoDeIdentificacion:
    return TipoDeIdentificacionFactory()


@pytest.fixture
def unidad_negocios() -> UnidadDeNegocio:
    return UnidadDeNegocioFactory()


_PLAN_PAYMENT_GUARD_TEST_MODULES = frozenset(
    {
        "ewoa.core.tests.test_plan_document_payment_guard",
    }
)


@pytest.fixture(autouse=True)
def _stub_pago_documento_plan_activo_en_tests(request):
    """No exige empresa/plan en admin al pagar documentos en pytest.

    Los tests de ``test_plan_document_payment_guard`` validan el guard real.
    """
    if request.node.get_closest_marker("django_db") is None:
        yield
        return
    mod = getattr(request.module, "__name__", "") or ""
    if mod in _PLAN_PAYMENT_GUARD_TEST_MODULES:
        yield
        return
    with unittest_mock.patch(
        "ewoa.core.services.plan_validator.ensure_document_payment_allowed",
    ):
        yield


@pytest.fixture(autouse=True)
def _faclatam_sqs_stub_en_tests(request, mocker):
    """
    Evita boto3 SQS real cuando FaclatamService() se instancia en tests.
    """
    if request.node.get_closest_marker("django_db") is None:
        return

    mock_client = mocker.MagicMock()
    mock_client.enviar_mensaje.return_value = {"MessageId": "test-msg-id"}
    mocker.patch(
        "ewoa.inventory.aws.sqs_client.SQSClient",
        return_value=mock_client,
    )


@pytest.fixture(autouse=True)
def _evitar_generacion_pdf_en_tests(request, monkeypatch):
    """No renderizar PDFs reales en CI (WeasyPrint/fontTools).

    Opt-in: GUARDAR_INFORMES_MUESTRA=1.
    """
    if os.environ.get("GUARDAR_INFORMES_MUESTRA", "").strip().lower() in (
        "1",
        "true",
        "yes",
    ):
        yield
        return
    if request.node.get_closest_marker("genera_pdf"):
        yield
        return

    def _fake_write_pdf(self, *args, **kwargs):
        # Stub suficientemente grande para asserts de tests (>500 bytes) sin WeasyPrint.
        return b"%PDF-1.4 test-mock\n" + (b"0" * 600)

    try:
        monkeypatch.setattr("weasyprint.HTML.write_pdf", _fake_write_pdf)
    except Exception:
        pass
    yield


@pytest.fixture(autouse=True)
def configuracion_db(request):
    """
    BD host/port para SuscriptorFactory y similares.
    """
    if request.node.get_closest_marker("django_db") is None:
        return
    request.getfixturevalue("db")
    ConfiguracionGeneral.objects.get_or_create(
        configuracion=ConfiguracionGeneralOpciones.DBHost.value,
        defaults={"valor_texto": "localhost"},
    )
    ConfiguracionGeneral.objects.get_or_create(
        configuracion=ConfiguracionGeneralOpciones.DBPort.value,
        defaults={"valor_texto": "5432"},
    )


@pytest.fixture(autouse=True)
def _omitir_creacion_bd_tenant_en_tests(request, monkeypatch):
    """
    SuscriptorEmpresa.post_save no debe provisionar BD real en pytest.
    """
    if request.node.get_closest_marker("django_db") is None:
        return

    mock_inst = unittest_mock.MagicMock()
    mock_inst.crear_base_datos_empresa.return_value = {
        "success": True,
        "credentials": {},
    }
    mock_inst.guardar_empresa_en_bd_principal.return_value = None
    monkeypatch.setattr(
        "ewoa.core.signals.DatabaseService",
        unittest_mock.MagicMock(return_value=mock_inst),
    )


@pytest.fixture(autouse=True)
def _limpiar_aliases_db_dinamicos():
    """Tras cada test, quita aliases registrados dinámicamente (admin_db / empresa_*).

    Si un test llama a AdminDbService._ensure_admin_connection(), el alias queda en
    DATABASES y pytest-django bloquea accesos posteriores (DatabaseOperationForbidden).
    """
    yield
    from django.conf import settings
    from django.db import connections

    for alias in list(connections.databases.keys()):
        if str(alias).startswith("empresa_"):
            try:
                connections[alias].close()
            except Exception:
                pass
            connections.databases.pop(alias, None)
            settings.DATABASES.pop(alias, None)
            continue
        if alias != "admin_db":
            continue
        # Solo quitar admin_db si fue registrado dinámicamente (ATOMIC_REQUESTS=True).
        if settings.DATABASES.get(alias, {}).get("ATOMIC_REQUESTS"):
            try:
                connections[alias].close()
            except Exception:
                pass
            connections.databases.pop(alias, None)
            settings.DATABASES.pop(alias, None)


def pytest_collection_modifyitems(items):
    """
    Permite alias admin_db (espejo) en todos los tests @django_db.
    """
    for item in items:
        marker = item.get_closest_marker("django_db")
        if marker is None:
            continue
        databases = marker.kwargs.get("databases")
        if databases == "__all__":
            continue
        if databases is None:
            item.add_marker(pytest.mark.django_db(databases=["default", "admin_db"]))
        elif "admin_db" not in databases:
            item.add_marker(pytest.mark.django_db(databases=[*databases, "admin_db"]))


@pytest.fixture
def suscriptor(configuracion_db):
    return SuscriptorFactory()


@pytest.fixture
def suscriptor_empresa(configuracion_db):
    return SuscriptorEmpresaFactory()


@pytest.fixture
def suscriptor_contacto(configuracion_db):
    return SuscriptorContactoFactory()


@pytest.fixture
def suscriptor_restriccion(configuracion_db):
    return SuscriptorRestriccionFactory()
