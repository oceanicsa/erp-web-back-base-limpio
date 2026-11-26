"""
Tests cola por revisar — detalle y acciones.
"""

# pylint: disable=redefined-outer-name,protected-access

from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from ewoa.contabilidad.errors.errores_contabilidad_metodo_ia import (
    ContabilidadIaPorRevisarNoEncontradoError,
    ContabilidadIaPorRevisarOrigenInvalidoError,
)
from ewoa.contabilidad.models.contabilidad_ia_auditoria import ContabilidadIaAuditoria
from ewoa.contabilidad.models.contabilidad_ia_por_revisar import (
    ContabilidadIaPorRevisar,
)
from ewoa.contabilidad.models.contabilidad_metodo_ia import ContabilidadMetodoIa
from ewoa.contabilidad.services.contabilidad_ia_por_revisar_acciones_service import (
    ContabilidadIaPorRevisarAccionesService,
)
from ewoa.contabilidad.services.contabilidad_ia_por_revisar_service import (
    ContabilidadIaPorRevisarService,
)

pytestmark = pytest.mark.django_db

URL_DETALLE = "/api/contabilidad/ia/por-revisar/{}/"
URL_RESOLVER = "/api/contabilidad/ia/por-revisar/{}/resolver/"
URL_REINTENTAR = "/api/contabilidad/ia/por-revisar/{}/reintentar/"


@pytest.fixture
def usuario_contabilidad_ia(user):
    from django.contrib.auth.models import Permission
    from django.contrib.contenttypes.models import ContentType

    ct = ContentType.objects.get_for_model(ContabilidadMetodoIa)
    for codename in ("view_contabilidadmetodoia", "change_contabilidadmetodoia"):
        perm = Permission.objects.get(content_type=ct, codename=codename)
        user.user_permissions.add(perm)
    user.empresa_id = 1
    return user


@pytest.fixture
def fila_por_revisar():
    return ContabilidadIaPorRevisar.objects.create(
        origen="inventario",
        documento_id=9001,
        tipo="FC",
        numero="FC-1",
        total=1000,
        pregunta_al_contador="Revise cuentas",
        resuelto=False,
    )


def test_detalle_con_auditoria(usuario_contabilidad_ia, fila_por_revisar):
    ContabilidadIaAuditoria.objects.create(
        documento_inv_id=9001,
        operacion="compra_inventario",
        prompt_version="1",
        modelo="test/model",
        tokens_entrada=10,
        tokens_salida=20,
        respuesta_json={
            "confianza_global": 0.5,
            "lineas": [{"cuenta": "143501", "naturaleza": "D", "valor": 1000}],
            "_meta_prompt_version": "1",
            "_meta_modelo": "test/model",
        },
    )
    data = ContabilidadIaPorRevisarAccionesService.detalle(
        usuario_contabilidad_ia,
        9001,
    )
    assert data["cola"]["documento_id"] == 9001
    assert data["cola"]["origen"] == "inventario"
    assert data["auditoria"]["tokens_entrada"] == 10
    assert len(data["asiento"]["lineas"]) == 1


def test_detalle_sin_fila(usuario_contabilidad_ia):
    with pytest.raises(ContabilidadIaPorRevisarNoEncontradoError):
        ContabilidadIaPorRevisarAccionesService.detalle(
            usuario_contabilidad_ia,
            99999,
        )


def test_marcar_resuelto(usuario_contabilidad_ia, fila_por_revisar):
    ContabilidadIaPorRevisarAccionesService.marcar_resuelto(
        usuario_contabilidad_ia,
        9001,
    )
    assert not ContabilidadIaPorRevisar.objects.filter(
        pk=fila_por_revisar.pk, resuelto=False
    ).exists()


def test_auditoria_discrimina_origen(usuario_contabilidad_ia):
    ContabilidadIaAuditoria.objects.create(
        origen="inventario",
        documento_inv_id=42,
        operacion="venta",
        respuesta_json={"confianza_global": 0.9, "lineas": []},
    )
    ContabilidadIaAuditoria.objects.create(
        origen="cxc",
        documento_inv_id=42,
        operacion="recaudo_cartera",
        respuesta_json={"confianza_global": 0.95, "lineas": []},
    )
    from ewoa.contabilidad.services.contabilidad_ia_auditoria_service import (
        ContabilidadIaAuditoriaService,
    )

    inv = ContabilidadIaAuditoriaService.ultima_por_documento(42, origen="inventario")
    cxc = ContabilidadIaAuditoriaService.ultima_por_documento(42, origen="cxc")
    assert inv.operacion == "venta"
    assert cxc.operacion == "recaudo_cartera"


def test_detalle_cxc_con_origen_query(usuario_contabilidad_ia):
    fila = ContabilidadIaPorRevisar.objects.create(
        origen="cxc",
        documento_id=7001,
        tipo="recibo",
        numero="1",
        total=500,
        resuelto=False,
    )
    ContabilidadIaAuditoria.objects.create(
        origen="cxc",
        documento_inv_id=7001,
        operacion="recaudo_cartera",
        respuesta_json={"confianza_global": 0.5, "lineas": []},
    )
    data = ContabilidadIaPorRevisarAccionesService.detalle(
        usuario_contabilidad_ia,
        7001,
        origen="cxc",
    )
    assert data["cola"]["origen"] == "cxc"
    assert data["auditoria"]["operacion"] == "recaudo_cartera"
    assert fila.pk


def test_origen_invalido_devuelve_ctbia_022(usuario_contabilidad_ia):
    with pytest.raises(ContabilidadIaPorRevisarOrigenInvalidoError) as exc_info:
        ContabilidadIaPorRevisarAccionesService.detalle(
            usuario_contabilidad_ia,
            1,
            origen="cxp",
        )
    assert exc_info.value.detail["errors"][0]["code"] == "CTBIA_022"


def test_total_cxc_no_suma_excedente_doble():
    recibo = MagicMock()
    recibo.valor_anticipo_aplicado = Decimal("0")
    recibo.valor_excedente = Decimal("5000")
    recibo.cuentas_bancarias.all.return_value = [
        MagicMock(valor_recibido=Decimal("1005000")),
    ]
    recibo.facturas_pagadas.all.return_value = []
    total = ContabilidadIaPorRevisarService._total_recibo_para_cola(recibo)
    assert total == Decimal("1005000")


@patch(
    "ewoa.contabilidad.services.contabilidad_ia_contabilizar_cxc_service."
    "ContabilidadIaContabilizarCxcService.contabilizar"
)
@patch(
    "ewoa.contabilidad.services.contabilidad_ia_por_revisar_acciones_service."
    "_obtener_vinculado_cxc"
)
@patch(
    "ewoa.contabilidad.services.contabilidad_ia_por_revisar_acciones_service."
    "ContabilidadMetodoIaService.usar_ia",
    return_value=True,
)
def test_reintentar_cxc_cierra_cola(
    _usar_ia,
    mock_tipo_comp,
    mock_cont,
    usuario_contabilidad_ia,
):
    fila = ContabilidadIaPorRevisar.objects.create(
        origen="cxc",
        documento_id=8001,
        tipo="recibo",
        numero="1",
        total=500,
        resuelto=False,
    )
    mock_tipo_comp.return_value = MagicMock(activo=True, pk=1)
    mock_cont.return_value = {"procesado": True, "documento_ct_id": 1}
    recibo = MagicMock(pk=8001)
    with patch(
        "ewoa.contabilidad.services.contabilidad_ia_por_revisar_acciones_service."
        "ReciboCaja.objects"
    ) as mock_qs:
        chain = mock_qs.select_related.return_value.filter.return_value
        chain.first.return_value = recibo
        ContabilidadIaPorRevisarAccionesService.reintentar(
            usuario_contabilidad_ia,
            8001,
            origen="cxc",
        )
    assert ContabilidadIaPorRevisar.objects.get(pk=fila.pk).resuelto
    mock_cont.assert_called_once()


def test_reintentar_cxc_api(api_client, usuario_contabilidad_ia):
    ContabilidadIaPorRevisar.objects.create(
        origen="cxc",
        documento_id=8002,
        tipo="recibo",
        numero="2",
        total=100,
        resuelto=False,
    )
    api_client.force_authenticate(user=usuario_contabilidad_ia)
    with patch(
        "ewoa.contabilidad.services.contabilidad_ia_por_revisar_acciones_service."
        "ContabilidadMetodoIaService.usar_ia",
        return_value=True,
    ):
        with patch(
            "ewoa.contabilidad.views.contabilidad_ia_por_revisar."
            "ContabilidadIaPorRevisarAccionesService.reintentar",
            return_value={"procesado": True},
        ) as mock_reint:
            resp = api_client.post(
                f"{URL_REINTENTAR.format(8002)}?origen=cxc",
            )
    assert resp.status_code == 200
    mock_reint.assert_called_once()
    assert mock_reint.call_args.kwargs.get("origen") == "cxc"


def test_resolver_api(api_client, usuario_contabilidad_ia, fila_por_revisar):
    api_client.force_authenticate(user=usuario_contabilidad_ia)
    resp = api_client.post(URL_RESOLVER.format(9001))
    assert resp.status_code == 200
    assert resp.data["resuelto"] is True


@patch(
    "ewoa.contabilidad.services.contabilidad_ia_contabilizar_inventario_service."
    "ContabilidadIaContabilizarInventarioService.contabilizar"
)
@patch(
    "ewoa.contabilidad.services.contabilidad_ia_por_revisar_acciones_service."
    "_obtener_vinculado_inventario"
)
@patch(
    "ewoa.contabilidad.services.contabilidad_ia_por_revisar_acciones_service."
    "ContabilidadMetodoIaService.usar_ia",
    return_value=True,
)
def test_reintentar_cierra_cola(
    _usar_ia,
    mock_tipo_comp,
    mock_cont,
    usuario_contabilidad_ia,
    fila_por_revisar,
):
    mock_tipo_comp.return_value = MagicMock(activo=True, pk=1)
    mock_cont.return_value = {"procesado": True, "documento_ct_id": 1}
    doc = MagicMock(pk=9001)
    doc.tipo_de_documento = MagicMock()
    with patch.object(
        ContabilidadIaPorRevisarAccionesService,
        "_fila_abierta",
        return_value=fila_por_revisar,
    ):
        with patch(
            "ewoa.contabilidad.services.contabilidad_ia_por_revisar_acciones_service."
            "Documento.objects"
        ) as mock_qs:
            chain = mock_qs.select_related.return_value.filter.return_value
            chain.first.return_value = doc
            ContabilidadIaPorRevisarAccionesService.reintentar(
                usuario_contabilidad_ia,
                9001,
            )
    assert ContabilidadIaPorRevisar.objects.get(pk=fila_por_revisar.pk).resuelto
