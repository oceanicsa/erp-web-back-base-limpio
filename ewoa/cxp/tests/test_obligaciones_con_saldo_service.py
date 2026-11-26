"""Pruebas unitarias: obligaciones con saldo CxP."""

from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission

from ewoa.common.tests.factories import TerceroFactory
from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.cxp.models import DocumentoCxp
from ewoa.cxp.services.obligaciones_con_saldo_service import ObligacionesConSaldoService
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import (
    DocumentoFactory,
    FormaDePagoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory


def _grant_documento_cxp_view(user):
    perm = Permission.objects.get(
        codename="view_documentocxp",
        content_type__app_label="cxp",
        content_type__model="documentocxp",
    )
    user.user_permissions.add(perm)


def _doc_cxp(
    *,
    tercero,
    fecha_doc: date,
    saldo: Decimal,
    fecha_vencimiento: date | None = None,
    prefijo: str = "OC",
    numero: int = 1,
    anulado: bool = False,
) -> DocumentoCxp:
    tipo = TipoDocumentoFactory()
    forma = FormaDePagoFactory()
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        tercero=tercero,
        forma_de_pago=forma,
        fecha=fecha_doc,
        prefijo=prefijo,
        numero_documento=numero,
        anulado=anulado,
    )
    v = fecha_vencimiento or fecha_doc
    return DocumentoCxp.objects.create(
        documento=doc,
        forma_de_pago=forma,
        fecha_vencimiento=v,
        valor_obligacion=Decimal("1000"),
        saldo=saldo,
    )


@pytest.mark.django_db
def test_sin_permiso_docinv_001():
    user = UserFactory()
    tercero = TerceroFactory(activo=True)
    with pytest.raises(CxpError) as exc:
        ObligacionesConSaldoService.consultar(
            user, fecha="2026-03-15", tercero=str(tercero.id)
        )
    assert exc.value.detail["errors"][0]["code"] == "DOCINV_001"


@pytest.mark.django_db
def test_fecha_requerida_docinv_006():
    user = UserFactory()
    _grant_documento_cxp_view(user)
    tercero = TerceroFactory(activo=True)
    with pytest.raises(CxpError) as exc:
        ObligacionesConSaldoService.consultar(user, fecha=None, tercero=str(tercero.id))
    assert exc.value.detail["errors"][0]["code"] == "DOCINV_006"
    with pytest.raises(CxpError) as exc:
        ObligacionesConSaldoService.consultar(user, fecha="", tercero=str(tercero.id))
    assert exc.value.detail["errors"][0]["code"] == "DOCINV_006"


@pytest.mark.django_db
def test_sin_tercero_retorna_obligaciones_de_todos_los_proveedores():
    user = UserFactory()
    _grant_documento_cxp_view(user)
    tercero_a = TerceroFactory(activo=True)
    tercero_b = TerceroFactory(activo=True)
    _doc_cxp(
        tercero=tercero_a,
        fecha_doc=date(2026, 3, 5),
        saldo=Decimal("40"),
        numero=1,
    )
    _doc_cxp(
        tercero=tercero_b,
        fecha_doc=date(2026, 3, 8),
        saldo=Decimal("60"),
        numero=2,
    )
    out = ObligacionesConSaldoService.consultar(user, fecha="2026-03-20", tercero=None)
    assert out["message"] == "Obligaciones con saldo"
    assert len(out["data"]) == 2
    assert out["saldo_anticipo_disponible"] == 0.0
    terceros_ids = {row["tercero"] for row in out["data"]}
    assert tercero_a.id in terceros_ids
    assert tercero_b.id in terceros_ids


@pytest.mark.django_db
def test_tercero_no_existe_ter_003():
    user = UserFactory()
    _grant_documento_cxp_view(user)
    with pytest.raises(CxpError) as exc:
        ObligacionesConSaldoService.consultar(
            user, fecha="2026-03-15", tercero="999999"
        )
    assert exc.value.detail["errors"][0]["code"] == "TER_003"


@pytest.mark.django_db
def test_tercero_inactivo_ter_007():
    user = UserFactory()
    _grant_documento_cxp_view(user)
    tercero = TerceroFactory(activo=False)
    with pytest.raises(CxpError) as exc:
        ObligacionesConSaldoService.consultar(
            user, fecha="2026-03-15", tercero=str(tercero.id)
        )
    assert exc.value.detail["errors"][0]["code"] == "TER_007"


@pytest.mark.django_db
def test_sin_obligaciones_retorna_lista_vacia():
    user = UserFactory()
    _grant_documento_cxp_view(user)
    tercero = TerceroFactory(activo=True)
    out = ObligacionesConSaldoService.consultar(
        user, fecha="2026-03-20", tercero=str(tercero.id)
    )
    assert out["message"] == "Obligaciones con saldo"
    assert out["data"] == []


@pytest.mark.django_db
def test_documento_sin_registro_cxp_retorna_vacio():
    user = UserFactory()
    _grant_documento_cxp_view(user)
    tercero = TerceroFactory(activo=True)
    tipo = TipoDocumentoFactory()
    forma = FormaDePagoFactory()
    DocumentoFactory(
        tipo_de_documento=tipo,
        tercero=tercero,
        forma_de_pago=forma,
        fecha=date(2026, 3, 5),
        anulado=False,
    )
    out = ObligacionesConSaldoService.consultar(
        user, fecha="2026-03-20", tercero=str(tercero.id)
    )
    assert out["data"] == []


@pytest.mark.django_db
def test_saldo_cero_retorna_vacio():
    user = UserFactory()
    _grant_documento_cxp_view(user)
    tercero = TerceroFactory(activo=True)
    _doc_cxp(
        tercero=tercero,
        fecha_doc=date(2026, 3, 5),
        saldo=Decimal("0"),
    )
    out = ObligacionesConSaldoService.consultar(
        user, fecha="2026-03-20", tercero=str(tercero.id)
    )
    assert out["data"] == []


@pytest.mark.django_db
def test_obligacion_fecha_posterior_a_solicitada_retorna_vacio():
    user = UserFactory()
    _grant_documento_cxp_view(user)
    tercero = TerceroFactory(activo=True)
    _doc_cxp(
        tercero=tercero,
        fecha_doc=date(2026, 3, 25),
        saldo=Decimal("50"),
        numero=1,
    )
    out = ObligacionesConSaldoService.consultar(
        user, fecha="2026-03-20", tercero=str(tercero.id)
    )
    assert out["data"] == []


@pytest.mark.django_db
def test_mismo_mes_fecha_anterior_incluye():
    user = UserFactory()
    _grant_documento_cxp_view(user)
    tercero = TerceroFactory(activo=True)
    _doc_cxp(
        tercero=tercero,
        fecha_doc=date(2026, 3, 10),
        saldo=Decimal("40"),
        numero=1,
    )
    with patch(
        "ewoa.cxp.services.obligaciones_con_saldo_service._hoy",
        return_value=date(2026, 3, 15),
    ):
        out = ObligacionesConSaldoService.consultar(
            user, fecha="2026-03-20", tercero=str(tercero.id)
        )
    assert len(out["data"]) == 1
    assert out["data"][0]["saldo"] == Decimal("40")
    assert out["data"][0]["fecha"] == date(2026, 3, 10)


@pytest.mark.django_db
def test_mes_anterior_incluye():
    user = UserFactory()
    _grant_documento_cxp_view(user)
    tercero = TerceroFactory(activo=True)
    _doc_cxp(
        tercero=tercero,
        fecha_doc=date(2026, 2, 15),
        saldo=Decimal("25"),
        numero=2,
    )
    with patch(
        "ewoa.cxp.services.obligaciones_con_saldo_service._hoy",
        return_value=date(2026, 3, 10),
    ):
        out = ObligacionesConSaldoService.consultar(
            user, fecha="2026-03-20", tercero=str(tercero.id)
        )
    assert len(out["data"]) == 1
    assert out["data"][0]["fecha"] == date(2026, 2, 15)


@pytest.mark.django_db
def test_dos_obligaciones_una_sin_saldo_retorna_solo_con_saldo():
    user = UserFactory()
    _grant_documento_cxp_view(user)
    tercero = TerceroFactory(activo=True)
    _doc_cxp(
        tercero=tercero,
        fecha_doc=date(2026, 3, 1),
        saldo=Decimal("0"),
        numero=1,
    )
    _doc_cxp(
        tercero=tercero,
        fecha_doc=date(2026, 3, 2),
        saldo=Decimal("90"),
        numero=2,
    )
    with patch(
        "ewoa.cxp.services.obligaciones_con_saldo_service._hoy",
        return_value=date(2026, 3, 15),
    ):
        out = ObligacionesConSaldoService.consultar(
            user, fecha="2026-03-20", tercero=str(tercero.id)
        )
    assert len(out["data"]) == 1
    assert out["data"][0]["numero_documento"] == 2
    assert out["data"][0]["saldo"] == Decimal("90")


@pytest.mark.django_db
def test_dos_con_saldo_periodo_solicitado_y_posterior_solo_mismo_periodo():
    user = UserFactory()
    _grant_documento_cxp_view(user)
    tercero = TerceroFactory(activo=True)
    _doc_cxp(
        tercero=tercero,
        fecha_doc=date(2026, 3, 5),
        saldo=Decimal("10"),
        prefijo="A",
        numero=10,
    )
    _doc_cxp(
        tercero=tercero,
        fecha_doc=date(2026, 4, 2),
        saldo=Decimal("20"),
        prefijo="B",
        numero=20,
    )
    with patch(
        "ewoa.cxp.services.obligaciones_con_saldo_service._hoy",
        return_value=date(2026, 3, 15),
    ):
        out = ObligacionesConSaldoService.consultar(
            user, fecha="2026-03-25", tercero=str(tercero.id)
        )
    assert len(out["data"]) == 1
    assert out["data"][0]["prefijo"] == "A"
    assert out["data"][0]["numero_documento"] == 10


@pytest.mark.django_db
def test_dias_vencidos_usa_fecha_sistema_vencida():
    user = UserFactory()
    _grant_documento_cxp_view(user)
    tercero = TerceroFactory(activo=True)
    _doc_cxp(
        tercero=tercero,
        fecha_doc=date(2026, 1, 1),
        saldo=Decimal("5"),
        fecha_vencimiento=date(2026, 1, 5),
        numero=1,
    )
    with patch(
        "ewoa.cxp.services.obligaciones_con_saldo_service._hoy",
        return_value=date(2026, 1, 20),
    ):
        out = ObligacionesConSaldoService.consultar(
            user, fecha="2026-12-31", tercero=str(tercero.id)
        )
    row = out["data"][0]
    assert row["dias_vencidos"] == 15
    assert row["vence_en_dias"] == 0


@pytest.mark.django_db
def test_vence_en_dias_usa_fecha_sistema_futura():
    user = UserFactory()
    _grant_documento_cxp_view(user)
    tercero = TerceroFactory(activo=True)
    _doc_cxp(
        tercero=tercero,
        fecha_doc=date(2026, 1, 1),
        saldo=Decimal("5"),
        fecha_vencimiento=date(2026, 2, 1),
        numero=1,
    )
    with patch(
        "ewoa.cxp.services.obligaciones_con_saldo_service._hoy",
        return_value=date(2026, 1, 20),
    ):
        out = ObligacionesConSaldoService.consultar(
            user, fecha="2026-12-31", tercero=str(tercero.id)
        )
    row = out["data"][0]
    assert row["dias_vencidos"] == 0
    assert row["vence_en_dias"] == 12


@pytest.mark.django_db
def test_no_retorna_anulados():
    user = UserFactory()
    _grant_documento_cxp_view(user)
    tercero = TerceroFactory(activo=True)
    _doc_cxp(
        tercero=tercero,
        fecha_doc=date(2026, 3, 1),
        saldo=Decimal("30"),
        anulado=True,
        numero=1,
    )
    out = ObligacionesConSaldoService.consultar(
        user, fecha="2026-03-20", tercero=str(tercero.id)
    )
    assert out["data"] == []


@pytest.mark.django_db
def test_nc_historica_no_sale_y_anula_factura_compra():
    user = UserFactory()
    _grant_documento_cxp_view(user)
    tercero = TerceroFactory(activo=True)
    tipo_fc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA
    )
    tipo_nc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA
    )
    forma = FormaDePagoFactory()
    fc = DocumentoFactory(
        tipo_de_documento=tipo_fc,
        tercero=tercero,
        forma_de_pago=forma,
        fecha=date(2026, 3, 5),
        prefijo="FC",
        numero_documento=1,
        anulado=False,
    )
    nc = DocumentoFactory(
        tipo_de_documento=tipo_nc,
        tercero=tercero,
        forma_de_pago=forma,
        fecha=date(2026, 3, 6),
        prefijo="NC",
        numero_documento=2,
        anulado=False,
        factura_origen=fc,
    )
    otra = DocumentoFactory(
        tipo_de_documento=tipo_fc,
        tercero=tercero,
        forma_de_pago=forma,
        fecha=date(2026, 3, 7),
        prefijo="FC",
        numero_documento=3,
        anulado=False,
    )
    DocumentoCxp.objects.create(
        documento=fc,
        forma_de_pago=forma,
        fecha_vencimiento=date(2026, 4, 5),
        valor_obligacion=Decimal("800"),
        saldo=Decimal("800"),
    )
    DocumentoCxp.objects.create(
        documento=nc,
        forma_de_pago=forma,
        fecha_vencimiento=date(2026, 4, 6),
        valor_notas_credito=Decimal("800"),
        saldo=Decimal("800"),
    )
    DocumentoCxp.objects.create(
        documento=otra,
        forma_de_pago=forma,
        fecha_vencimiento=date(2026, 4, 7),
        valor_obligacion=Decimal("200"),
        saldo=Decimal("200"),
    )
    out = ObligacionesConSaldoService.consultar(
        user, fecha="2026-03-20", tercero=str(tercero.id)
    )
    assert len(out["data"]) == 1
    assert out["data"][0]["numero_documento"] == 3
    assert out["data"][0]["saldo"] == Decimal("200")
    assert out["data"][0]["notas"] == []
