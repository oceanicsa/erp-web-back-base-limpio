"""
Tests — ejecución facturación masiva.
"""

# pylint: disable=redefined-outer-name,protected-access

from datetime import date
from unittest.mock import patch

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.constants.facturacion_masiva_keys import (
    CONFIG_USAR_FACTURACION_MASIVA,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_facturacion_masiva import (
    FacturacionMasivaEnCursoError,
    FacturacionMasivaError,
)
from ewoa.inventory.models.facturacion_masiva import (
    EstadoFacturacionMasivaDetalle,
    EstadoFacturacionMasivaEjecucion,
    FacturacionMasivaEjecucion,
    FacturacionMasivaEjecucionDetalle,
    FacturacionMasivaPeriodoFacturado,
    FacturacionMasivaTerceroConfig,
)
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    CabReqTipoDocumentoChoices,
    TipoDocumentoConsecutivo,
)
from ewoa.inventory.services.facturacion_masiva_config_service import (
    FacturacionMasivaConfigService,
)
from ewoa.inventory.services.facturacion_masiva_ejecucion_service import (
    FacturacionMasivaEjecucionService,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)

pytestmark = pytest.mark.django_db


def _on_commit_eager(func, using=None):
    func()


@pytest.fixture
def usuario_generar(user):
    from django.contrib.auth.models import Permission
    from django.contrib.contenttypes.models import ContentType

    ct = ContentType.objects.get_for_model(FacturacionMasivaTerceroConfig)
    for codename in ("gestionar_facturacion_masiva", "generar_facturacion_masiva"):
        user.user_permissions.add(
            Permission.objects.get(content_type=ct, codename=codename)
        )
    ConfiguracionGeneral.objects.update_or_create(
        configuracion=CONFIG_USAR_FACTURACION_MASIVA,
        defaults={"valor_booleano": True},
    )
    return user


def _tipo_factura():
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
        cab_req_forma_pago=CabReqFormaPagoChoices.NO,
        cab_req_tercero=CabReqTipoDocumentoChoices.SI_REQUERIDO,
        cab_req_vendedor=CabReqTipoDocumentoChoices.NO,
        cab_req_documento_externo=CabReqTipoDocumentoChoices.NO,
        cab_req_dir_despacho=CabReqTipoDocumentoChoices.NO,
        es_documento_electronico=False,
        afecta_inventario=False,
        activo=True,
    )
    return tipo


def _setup_ejecucion(usuario_generar):
    PeriodoFactory(anio=2026, mes=11, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(prefijo="BM1", activo=True)
    tipo = _tipo_factura()
    TipoDocumentoConsecutivo.objects.create(
        tipo_documento=tipo,
        bodega=bodega,
        consecutivo=0,
    )
    tercero = TerceroFactory(activo=True)
    producto = ProductoFactory(activo=True)
    FacturacionMasivaConfigService.guardar_tercero_config(
        usuario_generar,
        tercero_id=tercero.id,
        productos=[{"producto_id": producto.id, "precio_unitario": "5000"}],
    )
    return tercero, tipo, bodega


@patch(
    "ewoa.inventory.services.facturacion_masiva_ejecucion_service."
    "ejecutar_ejecucion_en_background"
)
def test_preview_cuenta_terceros_y_omitidos(mock_bg, usuario_generar):
    tercero, tipo, bodega = _setup_ejecucion(usuario_generar)
    preview = FacturacionMasivaEjecucionService.preview(
        usuario_generar,
        {"fecha_factura": date(2026, 11, 1)},
    )
    assert preview["terceros"] == 1
    assert preview["items"] >= 1
    ej = FacturacionMasivaEjecucionService.encolar_generacion(
        usuario_generar,
        {
            "fecha_factura": date(2026, 11, 1),
            "tipo_documento_id": tipo.id,
            "prefijo": bodega.prefijo,
        },
    )
    from ewoa.inventory.tests.factories import DocumentoFactory

    doc = DocumentoFactory(tipo_de_documento=tipo, prefijo=bodega.prefijo)
    FacturacionMasivaPeriodoFacturado.objects.create(
        tercero_id=tercero.id,
        anio=2026,
        mes=11,
        documento=doc,
        ejecucion=ej,
    )
    preview2 = FacturacionMasivaEjecucionService.preview(
        usuario_generar,
        {"fecha_factura": date(2026, 11, 15)},
    )
    assert preview2["omitidos_periodo"] == 1


def test_preview_permitir_repetir_periodo_no_omite_terceros(
    usuario_generar,
):
    tercero, tipo, bodega = _setup_ejecucion(usuario_generar)
    from ewoa.inventory.tests.factories import DocumentoFactory

    doc = DocumentoFactory(tipo_de_documento=tipo, prefijo=bodega.prefijo)
    FacturacionMasivaPeriodoFacturado.objects.create(
        tercero_id=tercero.id,
        anio=2026,
        mes=11,
        documento=doc,
        ejecucion=FacturacionMasivaEjecucion.objects.create(
            usuario_id=usuario_generar.id,
            fecha_factura=date(2026, 11, 1),
            anio=2026,
            mes=11,
            tipo_documento=tipo,
            prefijo=bodega.prefijo,
            estado=EstadoFacturacionMasivaEjecucion.COMPLETADA,
        ),
    )
    preview = FacturacionMasivaEjecucionService.preview(
        usuario_generar,
        {
            "fecha_factura": date(2026, 11, 15),
            "permitir_repetir_periodo": True,
        },
    )
    assert preview["omitidos_periodo"] == 0
    assert preview["terceros"] == 1
    assert preview["permitir_repetir_periodo"] is True


def test_preview_acepta_fecha_iso_string(usuario_generar):
    _setup_ejecucion(usuario_generar)
    preview = FacturacionMasivaEjecucionService.preview(
        usuario_generar,
        {"fecha_factura": "2026-11-15"},
    )
    assert preview["anio"] == 2026
    assert preview["mes"] == 11


def test_fecha_factura_invalida(usuario_generar):
    _setup_ejecucion(usuario_generar)
    with pytest.raises(FacturacionMasivaError) as exc:
        FacturacionMasivaEjecucionService.preview(
            usuario_generar,
            {"fecha_factura": "no-es-fecha"},
        )
    assert exc.value.detail["errors"][0]["code"] == "FMAS_026"


@patch(
    "ewoa.inventory.services.facturacion_masiva_ejecucion_service."
    "transaction.on_commit",
    side_effect=_on_commit_eager,
)
@patch("ewoa.inventory.services.facturacion_masiva_ejecucion_service.threading.Thread")
def test_encolar_persiste_y_programa_hilo(
    mock_thread, _mock_on_commit, usuario_generar, settings
):
    settings.TESTING = False
    _tercero, tipo, bodega = _setup_ejecucion(usuario_generar)
    hilo = mock_thread.return_value
    ej = FacturacionMasivaEjecucionService.encolar_generacion(
        usuario_generar,
        {
            "fecha_factura": "2026-11-01",
            "tipo_documento_id": tipo.id,
            "prefijo": bodega.prefijo,
        },
    )
    assert FacturacionMasivaEjecucion.objects.filter(pk=ej.id).exists()
    mock_thread.assert_called_once()
    hilo.start.assert_called_once()


def test_encolar_sin_terceros_falla(usuario_generar):
    PeriodoFactory(anio=2026, mes=11, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory()
    tipo = _tipo_factura()
    with pytest.raises(FacturacionMasivaError):
        FacturacionMasivaEjecucionService.encolar_generacion(
            usuario_generar,
            {
                "fecha_factura": date(2026, 11, 1),
                "tipo_documento_id": tipo.id,
                "prefijo": bodega.prefijo,
            },
        )


def test_no_dos_ejecuciones_simultaneas(usuario_generar):
    _, tipo, bodega = _setup_ejecucion(usuario_generar)
    FacturacionMasivaEjecucion.objects.create(
        usuario_id=usuario_generar.id,
        fecha_factura=date(2026, 11, 1),
        anio=2026,
        mes=11,
        tipo_documento=tipo,
        prefijo=bodega.prefijo,
        estado=EstadoFacturacionMasivaEjecucion.EN_PROCESO,
    )
    with pytest.raises(FacturacionMasivaEnCursoError):
        FacturacionMasivaEjecucionService.encolar_generacion(
            usuario_generar,
            {
                "fecha_factura": date(2026, 11, 1),
                "tipo_documento_id": tipo.id,
                "prefijo": bodega.prefijo,
            },
        )


def test_periodo_cerrado_falla_preview(usuario_generar):
    PeriodoFactory(anio=2026, mes=11, estado=EstadoPeriodoChoices.CERRADO)
    with pytest.raises(FacturacionMasivaError):
        FacturacionMasivaEjecucionService.preview(
            usuario_generar,
            {"fecha_factura": date(2026, 11, 1)},
        )


@patch(
    "ewoa.inventory.services.facturacion_masiva_ejecucion_service."
    "transaction.on_commit",
    side_effect=_on_commit_eager,
)
@patch(
    "ewoa.inventory.services.facturacion_masiva_ejecucion_service."
    "ejecutar_ejecucion_en_background"
)
def test_encolar_crea_detalles_pendientes(_mock_on_commit, mock_bg, usuario_generar):
    _, tipo, bodega = _setup_ejecucion(usuario_generar)
    ej = FacturacionMasivaEjecucionService.encolar_generacion(
        usuario_generar,
        {
            "fecha_factura": date(2026, 11, 1),
            "tipo_documento_id": tipo.id,
            "prefijo": bodega.prefijo,
            "tercero_ids": [],
        },
    )
    assert ej.total_terceros >= 1
    assert ej.detalles.filter(estado=EstadoFacturacionMasivaDetalle.PENDIENTE).exists()
    mock_bg.assert_called_once()
