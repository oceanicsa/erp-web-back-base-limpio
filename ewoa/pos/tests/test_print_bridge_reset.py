"""
Reinicio configuración PrintBridge.
"""

from datetime import timedelta

import pytest
from django.utils import timezone

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.pos.models.bodega_secciones import PosBodegaConfiguracion
from ewoa.pos.models.print_bridge import (
    PrintBridgeAgente,
    PrintBridgeEnrollCode,
    PrintBridgeImpresora,
    PrintBridgeJob,
)
from ewoa.pos.services.print_bridge_reset import reset_print_bridge_configuration
from ewoa.pos.tests.factories import PosKdsSeccionFactory
from ewoa.users.tests.factories import UserFactory


@pytest.mark.django_db
def test_reset_print_bridge_borra_agente_e_impresora():
    agente = PrintBridgeAgente.objects.create(nombre_equipo="pc-test")
    PrintBridgeImpresora.objects.create(
        agente=agente,
        local_printer_id="win-name",
        nombre="Test",
    )
    PrintBridgeJob.objects.create(agente=agente, content_base64="YQ==")

    stats = reset_print_bridge_configuration(empresa_id=1, borrar_tenant_key=False)

    assert stats["agentes"] == 1
    assert stats["impresoras"] == 1
    assert stats["jobs"] == 1
    assert PrintBridgeAgente.objects.count() == 0


@pytest.mark.django_db
def test_reset_print_bridge_limpia_asignaciones_y_tenant_key():
    seccion = PosKdsSeccionFactory(impresora_id=501, nombre_impresora="PB-KDS")
    bodega = BodegaFactory()
    PosBodegaConfiguracion.objects.create(
        bodega=bodega,
        impresora_id=502,
        nombre_impresora="PB-MON",
    )
    ConfiguracionGeneral.objects.update_or_create(
        configuracion="print_bridge_tenant_key",
        defaults={"valor_texto": "key-test-123"},
    )
    PrintBridgeAgente.objects.create(nombre_equipo="pc-2")
    user = UserFactory()
    PrintBridgeEnrollCode.objects.create(
        code="ABCDEF",
        created_by=user,
        expires_at=timezone.now() + timedelta(minutes=15),
    )

    stats = reset_print_bridge_configuration(empresa_id=1, borrar_tenant_key=True)

    assert stats["kds_secciones"] == 1
    assert stats["bodegas_configuracion"] == 1
    assert stats["tenant_key"] == 1
    seccion.refresh_from_db()
    assert seccion.impresora_id is None
    assert not ConfiguracionGeneral.objects.filter(
        configuracion="print_bridge_tenant_key",
    ).exists()
