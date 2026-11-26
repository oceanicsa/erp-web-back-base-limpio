"""
Tests configuración tienda virtual.
"""

from unittest.mock import patch

import pytest

from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.facturacion_qr.constants import ModoPublicacionChoices
from ewoa.facturacion_qr.errors.errores_facturacion_qr import FacturacionQrError
from ewoa.facturacion_qr.models import FacturacionQrPublicTokenIndex
from ewoa.facturacion_qr.services.facturacion_qr_config_service import (
    FacturacionQrConfigService,
)
from ewoa.facturacion_qr.services.facturacion_qr_link_signing import (
    sign_tienda_link,
    unsign_tienda_link,
)
from ewoa.facturacion_qr.services.facturacion_qr_token_service import (
    FacturacionQrTokenService,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    FormaDePagoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.models import User


def _user_con_empresa(user: User) -> User:
    empresa = SuscriptorEmpresaFactory()
    user.empresa_id = empresa.id
    return user


@pytest.mark.django_db
def test_obtener_config_default_desactivado():
    result = FacturacionQrConfigService.obtener()
    assert result["data"]["modo"] == ModoPublicacionChoices.DESACTIVADO
    assert result["data"]["todos_los_productos"] is True


@pytest.mark.django_db
def test_guardar_modo_catalogo_requiere_bodega(user):
    user = _user_con_empresa(user)
    with pytest.raises(FacturacionQrError) as exc:
        FacturacionQrConfigService.guardar(
            user,
            {"modo": ModoPublicacionChoices.CATALOGO},
        )
    assert exc.value.detail["errors"][0]["field"] == "bodega"


@pytest.mark.django_db
def test_guardar_modo_catalogo_crea_token_index(user):
    user = _user_con_empresa(user)
    bodega = BodegaFactory(activo=True)
    with patch.object(
        FacturacionQrTokenService,
        "ensure_token_for_empresa",
        wraps=FacturacionQrTokenService.ensure_token_for_empresa,
    ) as ensure:
        result = FacturacionQrConfigService.guardar(
            user,
            {
                "modo": ModoPublicacionChoices.CATALOGO,
                "bodega_id": bodega.id,
            },
        )
    assert result["data"]["modo"] == ModoPublicacionChoices.CATALOGO
    assert result["data"]["publicado"] is True
    ensure.assert_called_once()


@pytest.mark.django_db
def test_guardar_modo_tienda_requiere_tipo_documento_y_wompi(user):
    user = _user_con_empresa(user)
    bodega = BodegaFactory(activo=True)
    with pytest.raises(FacturacionQrError) as exc:
        FacturacionQrConfigService.guardar(
            user,
            {
                "modo": ModoPublicacionChoices.TIENDA,
                "bodega_id": bodega.id,
            },
        )
    assert exc.value.detail["errors"][0]["field"] == "tipo_documento"


@pytest.mark.django_db
def test_guardar_modo_tienda_ok_con_wompi(user):
    user = _user_con_empresa(user)
    bodega = BodegaFactory(activo=True)
    tipo = TipoDocumentoFactory(
        activo=True,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    )
    FormaDePagoFactory(descripcion="QR", activo=True, para_ventas=True)
    with patch(
        "ewoa.facturacion_qr.services.facturacion_qr_config_service.is_pasarela_wompi_lista",
        return_value=True,
    ):
        result = FacturacionQrConfigService.guardar(
            user,
            {
                "modo": ModoPublicacionChoices.TIENDA,
                "bodega_id": bodega.id,
                "tipo_documento_id": tipo.id,
            },
        )
    assert result["data"]["modo"] == ModoPublicacionChoices.TIENDA
    assert result["data"]["tipo_documento_id"] == tipo.id
    assert result["data"]["forma_pago_id"] is not None

    sig = sign_tienda_link(empresa_id=42)
    assert unsign_tienda_link(sig) == 42


@pytest.mark.django_db
def test_acceso_publicado(user):
    user = _user_con_empresa(user)
    bodega = BodegaFactory(activo=True)
    FacturacionQrConfigService.guardar(
        user,
        {
            "modo": ModoPublicacionChoices.CATALOGO,
            "bodega_id": bodega.id,
        },
    )
    acceso = FacturacionQrTokenService.obtener_acceso(user)
    assert acceso["data"]["token"]
    assert "sig=" in acceso["data"]["entrada_path"]
    assert FacturacionQrPublicTokenIndex.objects.filter(
        empresa_id=user.empresa_id, is_active=True
    ).exists()
