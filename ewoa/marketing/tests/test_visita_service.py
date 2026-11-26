"""Acumulación y consumo de visitas."""

import pytest

from ewoa.marketing.models.base import OrigenVisitaChoices
from ewoa.marketing.services import visita_service
from ewoa.marketing.tests.factories import CuponFactory, VisitaClienteFactory

pytestmark = pytest.mark.django_db


def test_registrar_visita_manual(cliente, user):
    visita = visita_service.registrar_visita_manual(cliente.id, usuario=user)

    assert visita.origen == OrigenVisitaChoices.MANUAL
    assert visita.documento_id is None
    assert visita_service.visitas_disponibles(cliente.id) == 1


def test_visitas_disponibles_ignora_las_consumidas(cliente):
    cupon = CuponFactory(tercero=cliente)
    VisitaClienteFactory.create_batch(3, tercero=cliente)
    VisitaClienteFactory(tercero=cliente, consumida_en_cupon=cupon)

    assert visita_service.visitas_disponibles(cliente.id) == 3


def test_consumir_visitas_toma_las_mas_antiguas(cliente):
    VisitaClienteFactory.create_batch(5, tercero=cliente)
    cupon = CuponFactory(tercero=cliente)

    consumidas = visita_service.consumir_visitas(cliente.id, 3, cupon)

    assert consumidas == 3
    assert visita_service.visitas_disponibles(cliente.id) == 2


def test_consumir_visitas_sin_visitas_no_falla(cliente):
    cupon = CuponFactory(tercero=cliente)

    assert visita_service.consumir_visitas(cliente.id, 2, cupon) == 0


def _factura_venta(cliente, **overrides):
    from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
    from ewoa.inventory.models.documentos import EstadoEdicionChoices
    from ewoa.inventory.tests.factories import DocumentoFactory, TipoDocumentoFactory

    datos = {
        "tercero": cliente,
        "tipo_de_documento": TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA
        ),
        "estado_edicion": EstadoEdicionChoices.EDICION_CERRADA,
        "anulado": False,
    }
    datos.update(overrides)
    return DocumentoFactory(**datos)


def test_visita_por_documento_es_idempotente(cliente):
    from ewoa.inventory.models.documentos import EstadoEdicionChoices

    documento = _factura_venta(cliente, estado_edicion=EstadoEdicionChoices.EN_EDICION)

    primera = visita_service.registrar_visita_por_documento(documento)
    segunda = visita_service.registrar_visita_por_documento(documento)

    assert primera is not None
    assert segunda is None
    assert visita_service.visitas_disponibles(cliente.id) == 1


def test_visita_ignora_documento_anulado(cliente):
    documento = _factura_venta(cliente, anulado=True)

    assert visita_service.registrar_visita_por_documento(documento) is None
    assert visita_service.visitas_disponibles(cliente.id) == 0


def test_visita_ignora_nota_credito(cliente):
    from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
    from ewoa.inventory.tests.factories import TipoDocumentoFactory

    documento = _factura_venta(
        cliente,
        tipo_de_documento=TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA
        ),
    )

    assert visita_service.registrar_visita_por_documento(documento) is None


def test_senal_al_cerrar_factura_registra_visita(cliente):
    from ewoa.marketing.models.visita import VisitaCliente

    documento = _factura_venta(cliente)

    assert VisitaCliente.objects.filter(documento=documento).count() == 1
    documento.save()
    assert VisitaCliente.objects.filter(documento=documento).count() == 1


def test_visita_duplicada_dentro_de_atomic_tenant_no_rompe_transaccion(cliente):
    """
    Regresión: al pagar, ``@atomic_tenant`` envuelve el save; la señal de visita
    debe usar savepoint en la misma BD. Si no, IntegrityError aborta tenant y
    retenciones fallan con TransactionManagementError.
    """
    from django.db import connection, transaction

    from ewoa.core.tenant_transaction import resolve_tenant_db_alias
    from ewoa.inventory.models.documentos import EstadoEdicionChoices
    from ewoa.marketing.models.visita import VisitaCliente

    documento = _factura_venta(cliente, estado_edicion=EstadoEdicionChoices.EN_EDICION)
    assert visita_service.registrar_visita_por_documento(documento) is not None
    assert VisitaCliente.objects.filter(documento=documento).count() == 1

    db_alias = resolve_tenant_db_alias()
    with transaction.atomic(using=db_alias):
        assert visita_service.registrar_visita_por_documento(documento) is None
        # Si el savepoint fue en la BD correcta, la conexión sigue usable.
        assert VisitaCliente.objects.filter(documento=documento).count() == 1
        connection.ensure_connection()
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            assert cursor.fetchone()[0] == 1
