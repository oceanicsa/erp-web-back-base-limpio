"""
Pruebas exhaustivas — limpieza masiva de movimientos (implementación admin).
"""

# pylint: disable=redefined-outer-name,protected-access

from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.db import transaction

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.contabilidad.constants.saldos_contabilidad_importacion_constants import (
    CODIGO_TIPO_COMPROBANTE_SALDOS_INICIALES,
    OBSERVACION_SALDOS_CUENTAS_CONTABLES,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.tipo_comprobante import ClaseDocumentoComprobanteChoices
from ewoa.contabilidad.tests.factories import DocumentoCtFactory, TipoComprobanteFactory
from ewoa.core.errors.limpiar_movimientos_errors import (
    LimpiarMovimientosBdNoDisponibleError,
    LimpiarMovimientosEjecucionError,
    LimpiarMovimientosEmpresaNoEncontradaError,
    LimpiarMovimientosSinMovimientosError,
)
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.services.limpiar_movimientos_empresa_service import (
    LimpiarMovimientosEmpresaService,
)
from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.cxc.models import ReciboCaja, ReciboFacturaPagada
from ewoa.cxc.models.documento_saldo import DocumentoCxc
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import Documento, EstadoEnvioChoices
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.tests.factories import (
    DocumentoElectronicoFactory,
    DocumentoFactory,
    TipoDocumentoFactory,
)
from ewoa.pos.models.control_diario import PosControlDiario

_PATH_RESOLVE_COMPANY_DB = (
    "ewoa.core.services.limpiar_movimientos_empresa_service."
    "CompanyDbResolver.resolve_company_db"
)
_PATH_RESOLVE_TENANT_ALIAS = (
    "ewoa.core.services.limpiar_movimientos_empresa_service.resolve_tenant_db_alias"
)


@pytest.fixture
def empresa_limpieza(db):
    empresa = SuscriptorEmpresaFactory()
    with patch(
        _PATH_RESOLVE_COMPANY_DB,
        return_value="default",
    ):
        yield empresa


@pytest.fixture
def periodo_abierto(db):
    return PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)


@pytest.mark.django_db
class TestLimpiarMovimientosPreview:
    def test_preview_sin_movimientos(self, empresa_limpieza):
        payload = LimpiarMovimientosEmpresaService.preview(empresa_limpieza.id)
        assert payload["empresa_id"] == empresa_limpieza.id
        assert payload["tiene_movimientos"] is False

    def test_preview_cuenta_documentos_inventario(
        self, empresa_limpieza, periodo_abierto
    ):
        tipo = TipoDocumentoFactory(activo=True, es_documento_electronico=False)
        DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            fecha=date(2026, 4, 5),
            anulado=False,
        )
        payload = LimpiarMovimientosEmpresaService.preview(empresa_limpieza.id)
        assert payload["tiene_movimientos"] is True
        assert payload["resumen"]["eliminables"]["documentos_inventario"] == 1

    def test_preview_excluye_dian_enviado(self, empresa_limpieza, periodo_abierto):
        tipo = TipoDocumentoFactory(activo=True, es_documento_electronico=True)
        doc_dian = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            fecha=date(2026, 4, 5),
        )
        DocumentoElectronicoFactory(
            documento=doc_dian,
            estado_envio=EstadoEnvioChoices.ENVIADO,
            cufe="CUFE-TEST-123",
        )
        tipo2 = TipoDocumentoFactory(activo=True, es_documento_electronico=False)
        DocumentoFactory(
            tipo_de_documento=tipo2,
            tercero=TerceroFactory(activo=True),
            fecha=date(2026, 4, 6),
        )
        payload = LimpiarMovimientosEmpresaService.preview(empresa_limpieza.id)
        assert payload["resumen"]["conservados"]["documentos_dian_enviados"] == 1
        assert payload["resumen"]["eliminables"]["documentos_inventario"] == 1

    def test_preview_protege_dian_enviando(self, empresa_limpieza, periodo_abierto):
        tipo = TipoDocumentoFactory(activo=True, es_documento_electronico=True)
        doc = DocumentoFactory(
            tipo_de_documento=tipo, tercero=TerceroFactory(activo=True)
        )
        DocumentoElectronicoFactory(
            documento=doc, estado_envio=EstadoEnvioChoices.ENVIANDO
        )
        payload = LimpiarMovimientosEmpresaService.preview(empresa_limpieza.id)
        assert payload["resumen"]["conservados"]["documentos_dian_enviados"] == 1
        assert payload["resumen"]["eliminables"]["documentos_inventario"] == 0

    def test_preview_excluye_saldo_inicial_inventario_sinv(
        self, empresa_limpieza, periodo_abierto
    ):
        tipo_sinv = TipoDocumentoFactory(
            activo=True,
            clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO,
            codigo=TipoDocumentoConstants.CODIGO_TIPO_SALDO_INICIAL_INVENTARIO,
        )
        DocumentoFactory(
            tipo_de_documento=tipo_sinv,
            tercero=TerceroFactory(activo=True),
            fecha=date(2026, 4, 1),
        )
        tipo = TipoDocumentoFactory(activo=True, es_documento_electronico=False)
        DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            fecha=date(2026, 4, 2),
        )
        payload = LimpiarMovimientosEmpresaService.preview(empresa_limpieza.id)
        assert payload["resumen"]["conservados"]["documentos_saldo_inicial"] == 1
        assert payload["resumen"]["eliminables"]["documentos_inventario"] == 1

    def test_preview_excluye_saldo_inicial_cxc(self, empresa_limpieza, periodo_abierto):
        tipo_si = TipoDocumentoFactory(
            activo=True,
            clase_documento=TipoDocumentoConstants.CLASE_SALDO_INICIAL_CXC,
            codigo=TipoDocumentoConstants.CODIGO_TIPO_SALDO_INICIAL_CXC,
        )
        DocumentoFactory(
            tipo_de_documento=tipo_si,
            tercero=TerceroFactory(activo=True),
            fecha=date(2026, 4, 1),
        )
        tipo = TipoDocumentoFactory(activo=True, es_documento_electronico=False)
        DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            fecha=date(2026, 4, 2),
        )
        payload = LimpiarMovimientosEmpresaService.preview(empresa_limpieza.id)
        assert payload["resumen"]["conservados"]["documentos_saldo_inicial"] == 1
        assert payload["resumen"]["eliminables"]["documentos_inventario"] == 1

    def test_preview_excluye_saldo_inicial_contabilidad(
        self, empresa_limpieza, periodo_abierto
    ):
        tipo_si = TipoComprobanteFactory(
            codigo=CODIGO_TIPO_COMPROBANTE_SALDOS_INICIALES,
            clase_documento=ClaseDocumentoComprobanteChoices.SALDOS_INICIALES,
        )
        DocumentoCtFactory(
            tipo_comprobante=tipo_si,
            observaciones=OBSERVACION_SALDOS_CUENTAS_CONTABLES,
        )
        DocumentoCtFactory()
        payload = LimpiarMovimientosEmpresaService.preview(empresa_limpieza.id)
        assert (
            payload["resumen"]["conservados"][
                "documentos_contabilidad_saldos_iniciales"
            ]
            == 1
        )
        assert payload["resumen"]["eliminables"]["documentos_contabilidad"] == 1

    def test_preview_cuenta_solo_recibos_eliminables(
        self, empresa_limpieza, periodo_abierto
    ):
        from ewoa.inventory.tests.factories import BodegaFactory

        bodega = BodegaFactory(activo=True)
        tercero = TerceroFactory(activo=True)
        tipo_elec = TipoDocumentoFactory(activo=True, es_documento_electronico=True)
        fv_dian = DocumentoFactory(tipo_de_documento=tipo_elec, tercero=tercero)
        DocumentoElectronicoFactory(
            documento=fv_dian,
            estado_envio=EstadoEnvioChoices.ENVIADO,
            cufe="CUFE-ABC",
        )
        recibo_prot = ReciboCaja.objects.create(
            bodega=bodega,
            tipo_documento_recibo="recibo",
            numero_recibo=1,
            fecha=date(2026, 4, 3),
            tercero=tercero,
        )
        ReciboFacturaPagada.objects.create(
            recibo_caja=recibo_prot,
            documento=fv_dian,
            valor_pagado=Decimal("100"),
        )
        recibo_borrable = ReciboCaja.objects.create(
            bodega=bodega,
            tipo_documento_recibo="recibo",
            numero_recibo=2,
            fecha=date(2026, 4, 4),
            tercero=tercero,
        )
        tipo = TipoDocumentoFactory(activo=True, es_documento_electronico=False)
        fv_borrable = DocumentoFactory(tipo_de_documento=tipo, tercero=tercero)
        ReciboFacturaPagada.objects.create(
            recibo_caja=recibo_borrable,
            documento=fv_borrable,
            valor_pagado=Decimal("50"),
        )
        payload = LimpiarMovimientosEmpresaService.preview(empresa_limpieza.id)
        assert payload["resumen"]["eliminables"]["recibos_cxc"] == 1


@pytest.mark.django_db
class TestLimpiarMovimientosEjecutar:
    def test_ejecutar_sin_movimientos_lanza_error_amigable(self, empresa_limpieza):
        with pytest.raises(LimpiarMovimientosSinMovimientosError) as exc:
            LimpiarMovimientosEmpresaService.ejecutar(empresa_limpieza.id)
        assert exc.value.detail["errors"][0]["code"] == "LIMPMOV_004"

    def test_ejecutar_elimina_documento_inventario(
        self, empresa_limpieza, periodo_abierto
    ):
        tipo = TipoDocumentoFactory(activo=True, es_documento_electronico=False)
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            fecha=date(2026, 4, 5),
            anulado=False,
        )
        result = LimpiarMovimientosEmpresaService.ejecutar(empresa_limpieza.id)
        assert result["resultado"]["eliminados"]["documentos_inventario"] == 1
        assert not Documento.objects.filter(id=doc.id).exists()

    def test_ejecutar_conserva_documento_sinv(self, empresa_limpieza, periodo_abierto):
        tipo_sinv = TipoDocumentoFactory(
            activo=True,
            clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO,
            codigo=TipoDocumentoConstants.CODIGO_TIPO_SALDO_INICIAL_INVENTARIO,
        )
        doc_sinv = DocumentoFactory(
            tipo_de_documento=tipo_sinv,
            tercero=TerceroFactory(activo=True),
            fecha=date(2026, 4, 1),
        )
        tipo = TipoDocumentoFactory(activo=True, es_documento_electronico=False)
        doc_borrable = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            fecha=date(2026, 4, 2),
        )
        result = LimpiarMovimientosEmpresaService.ejecutar(empresa_limpieza.id)
        assert Documento.objects.filter(id=doc_sinv.id).exists()
        assert not Documento.objects.filter(id=doc_borrable.id).exists()
        assert result["resultado"]["conservados"]["documentos_saldo_inicial"] >= 1

    def test_ejecutar_conserva_documento_dian_enviado(
        self, empresa_limpieza, periodo_abierto
    ):
        tipo_elec = TipoDocumentoFactory(activo=True, es_documento_electronico=True)
        doc_dian = DocumentoFactory(
            tipo_de_documento=tipo_elec,
            tercero=TerceroFactory(activo=True),
            fecha=date(2026, 4, 5),
        )
        DocumentoElectronicoFactory(
            documento=doc_dian,
            estado_envio=EstadoEnvioChoices.ENVIADO,
            cufe="CUFE-XYZ",
        )
        tipo = TipoDocumentoFactory(activo=True, es_documento_electronico=False)
        doc_borrable = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            fecha=date(2026, 4, 6),
        )
        result = LimpiarMovimientosEmpresaService.ejecutar(empresa_limpieza.id)
        assert Documento.objects.filter(id=doc_dian.id).exists()
        assert not Documento.objects.filter(id=doc_borrable.id).exists()
        assert result["resultado"]["conservados"]["documentos_dian_enviados"] == 1

    def test_ejecutar_conserva_recibo_y_cartera_de_fv_dian(
        self, empresa_limpieza, periodo_abierto
    ):
        from ewoa.inventory.tests.factories import BodegaFactory

        bodega = BodegaFactory(activo=True)
        tercero = TerceroFactory(activo=True)
        tipo_elec = TipoDocumentoFactory(activo=True, es_documento_electronico=True)
        fv_dian = DocumentoFactory(
            tipo_de_documento=tipo_elec,
            tercero=tercero,
            fecha=date(2026, 4, 5),
            prefijo="FV",
            numero_documento=900,
        )
        DocumentoElectronicoFactory(
            documento=fv_dian,
            estado_envio=EstadoEnvioChoices.ENVIADO,
            cufe="CUFE-CON-RECIBO",
        )
        cxc = DocumentoCxc.objects.create(
            documento=fv_dian,
            forma_de_pago=fv_dian.forma_de_pago,
            fecha_vencimiento=date(2026, 4, 30),
            valor_factura=Decimal("100"),
            saldo=Decimal("100"),
        )
        recibo = ReciboCaja.objects.create(
            bodega=bodega,
            tipo_documento_recibo="recibo",
            numero_recibo=10,
            fecha=date(2026, 4, 10),
            tercero=tercero,
        )
        ReciboFacturaPagada.objects.create(
            recibo_caja=recibo,
            documento=fv_dian,
            valor_pagado=Decimal("100"),
        )
        tipo = TipoDocumentoFactory(activo=True, es_documento_electronico=False)
        doc_borrable = DocumentoFactory(
            tipo_de_documento=tipo, tercero=tercero, fecha=date(2026, 4, 6)
        )

        LimpiarMovimientosEmpresaService.ejecutar(empresa_limpieza.id)

        assert Documento.objects.filter(id=fv_dian.id).exists()
        assert ReciboCaja.objects.filter(id=recibo.id).exists()
        assert DocumentoCxc.objects.filter(id=cxc.id).exists()
        assert not Documento.objects.filter(id=doc_borrable.id).exists()

    def test_ejecutar_conserva_comprobante_ct_ligado_a_fv_dian(
        self, empresa_limpieza, periodo_abierto
    ):
        tipo_elec = TipoDocumentoFactory(activo=True, es_documento_electronico=True)
        fv_dian = DocumentoFactory(
            tipo_de_documento=tipo_elec,
            tercero=TerceroFactory(activo=True),
            fecha=date(2026, 4, 5),
        )
        DocumentoElectronicoFactory(
            documento=fv_dian,
            estado_envio=EstadoEnvioChoices.ENVIADO,
            cufe="CUFE-CT",
        )
        ct_protegido = DocumentoCtFactory(documento_inv_origen=fv_dian)
        ct_borrable = DocumentoCtFactory()
        tipo = TipoDocumentoFactory(activo=True, es_documento_electronico=False)
        DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            fecha=date(2026, 4, 6),
        )

        LimpiarMovimientosEmpresaService.ejecutar(empresa_limpieza.id)

        assert DocumentoCt.objects.filter(id=ct_protegido.id).exists()
        assert not DocumentoCt.objects.filter(id=ct_borrable.id).exists()

    def test_ejecutar_conserva_saldo_inicial_cxc(
        self, empresa_limpieza, periodo_abierto
    ):
        tipo_si = TipoDocumentoFactory(
            activo=True,
            clase_documento=TipoDocumentoConstants.CLASE_SALDO_INICIAL_CXC,
            codigo=TipoDocumentoConstants.CODIGO_TIPO_SALDO_INICIAL_CXC,
        )
        doc_si = DocumentoFactory(
            tipo_de_documento=tipo_si,
            tercero=TerceroFactory(activo=True),
            fecha=date(2026, 4, 1),
        )
        DocumentoCxc.objects.create(
            documento=doc_si,
            forma_de_pago=doc_si.forma_de_pago,
            fecha_vencimiento=date(2026, 4, 30),
        )
        tipo = TipoDocumentoFactory(activo=True, es_documento_electronico=False)
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            fecha=date(2026, 4, 2),
        )
        LimpiarMovimientosEmpresaService.ejecutar(empresa_limpieza.id)
        assert Documento.objects.filter(id=doc_si.id).exists()
        assert not Documento.objects.filter(id=doc.id).exists()

    def test_ejecutar_elimina_recibos_solo_de_documentos_borrables(
        self, empresa_limpieza, periodo_abierto
    ):
        from ewoa.inventory.tests.factories import BodegaFactory

        bodega = BodegaFactory(activo=True)
        tercero = TerceroFactory(activo=True)
        tipo = TipoDocumentoFactory(activo=True, es_documento_electronico=False)
        factura = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=tercero,
            fecha=date(2026, 4, 5),
            prefijo="FV",
            numero_documento=100,
        )
        recibo = ReciboCaja.objects.create(
            bodega=bodega,
            tipo_documento_recibo="recibo",
            numero_recibo=1,
            fecha=date(2026, 4, 10),
            tercero=tercero,
        )
        ReciboFacturaPagada.objects.create(
            recibo_caja=recibo,
            documento=factura,
            valor_pagado=Decimal("50"),
        )
        result = LimpiarMovimientosEmpresaService.ejecutar(empresa_limpieza.id)
        assert result["resultado"]["eliminados"]["recibos_cxc"] == 1
        assert not ReciboCaja.objects.filter(id=recibo.id).exists()
        assert not Documento.objects.filter(id=factura.id).exists()

    def test_ejecutar_hace_rollback_si_falla_un_documento(
        self, empresa_limpieza, periodo_abierto
    ):
        tipo = TipoDocumentoFactory(activo=True, es_documento_electronico=False)
        doc1 = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            fecha=date(2026, 4, 5),
        )
        doc2 = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            fecha=date(2026, 4, 6),
        )
        original = DocumentoService.delete_documento_en_limpieza
        llamadas = {"n": 0}

        def side_effect(documento_id):
            llamadas["n"] += 1
            if llamadas["n"] == 2:
                raise RuntimeError("fallo simulado")
            return original(documento_id)

        with patch.object(
            DocumentoService,
            "delete_documento_en_limpieza",
            side_effect=side_effect,
        ):
            with pytest.raises(LimpiarMovimientosEjecucionError):
                LimpiarMovimientosEmpresaService.ejecutar(empresa_limpieza.id)

        assert Documento.objects.filter(id__in=[doc1.id, doc2.id]).count() == 2

    def test_ejecutar_usa_transaction_atomic_con_alias_tenant(
        self, empresa_limpieza, periodo_abierto
    ):
        tipo = TipoDocumentoFactory(activo=True, es_documento_electronico=False)
        DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            fecha=date(2026, 4, 5),
        )
        with patch(
            _PATH_RESOLVE_COMPANY_DB,
            return_value="empresa_test_alias",
        ), patch(
            _PATH_RESOLVE_TENANT_ALIAS,
            return_value="empresa_test_alias",
        ), patch.object(transaction, "atomic") as mock_atomic:
            mock_atomic.return_value.__enter__ = lambda self: None
            mock_atomic.return_value.__exit__ = lambda *args: None
            LimpiarMovimientosEmpresaService.ejecutar(empresa_limpieza.id)
        mock_atomic.assert_any_call(using="empresa_test_alias")

    def test_empresa_inexistente_lanza_404(self, db):
        with patch(
            _PATH_RESOLVE_COMPANY_DB,
            side_effect=ValueError("Empresa con ID 999 no encontrada en Admin DB"),
        ):
            with pytest.raises(LimpiarMovimientosEmpresaNoEncontradaError):
                LimpiarMovimientosEmpresaService.preview(999999)

    def test_bd_marcada_eliminada_lanza_503(self, db):
        empresa = SuscriptorEmpresaFactory()
        with patch(
            _PATH_RESOLVE_COMPANY_DB,
            side_effect=ValueError(
                f"Base de datos de empresa {empresa.id} marcada como eliminada"
            ),
        ):
            with pytest.raises(LimpiarMovimientosBdNoDisponibleError):
                LimpiarMovimientosEmpresaService.preview(empresa.id)

    def test_sin_bd_schema_lanza_503(self, db):
        empresa = SuscriptorEmpresaFactory()
        with patch(
            _PATH_RESOLVE_COMPANY_DB,
            side_effect=ValueError(f"Empresa {empresa.id} sin bd_schema en Admin DB"),
        ):
            with pytest.raises(LimpiarMovimientosBdNoDisponibleError):
                LimpiarMovimientosEmpresaService.preview(empresa.id)

    def test_ejecutar_elimina_documento_con_pago_qr_wompi(
        self, empresa_limpieza, periodo_abierto
    ):
        from ewoa.pos_qr.models.qr_pago_wompi import (
            QrPagoWompi,
            QrPagoWompiEstadoChoices,
        )

        tipo = TipoDocumentoFactory(activo=True, es_documento_electronico=False)
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            fecha=date(2026, 4, 5),
        )
        QrPagoWompi.objects.create(
            referencia="QR-LIMPIEZA-001",
            documento=doc,
            mesa_id=1,
            token="tok-limpieza",
            amount_in_cents=10000,
            estado=QrPagoWompiEstadoChoices.APROBADO,
        )

        LimpiarMovimientosEmpresaService.ejecutar(empresa_limpieza.id)

        assert not Documento.objects.filter(id=doc.id).exists()
        assert not QrPagoWompi.objects.filter(referencia="QR-LIMPIEZA-001").exists()

    def test_ejecutar_elimina_dias_pos_abiertos(
        self, empresa_limpieza, periodo_abierto
    ):
        from ewoa.inventory.tests.factories import BodegaFactory

        bodega = BodegaFactory(activo=True)
        PosControlDiario.objects.create(
            fecha=date(2026, 4, 10),
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("100"),
        )
        tipo = TipoDocumentoFactory(activo=True, es_documento_electronico=False)
        DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            fecha=date(2026, 4, 5),
        )
        result = LimpiarMovimientosEmpresaService.ejecutar(empresa_limpieza.id)
        assert result["resultado"]["eliminados"]["dias_pos_control"] == 1
        assert PosControlDiario.objects.count() == 0

    def test_ejecutar_conserva_tarifa_bolsa_configuracion(
        self, empresa_limpieza, periodo_abierto
    ):
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="tarifa_bolsa",
            defaults={"valor_numero": 75, "valor_texto": "tenant_custom"},
        )
        tipo = TipoDocumentoFactory(activo=True, es_documento_electronico=False)
        DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            fecha=date(2026, 4, 5),
        )
        LimpiarMovimientosEmpresaService.ejecutar(empresa_limpieza.id)
        tarifa = ConfiguracionGeneral.objects.get(configuracion="tarifa_bolsa")
        assert tarifa.valor_numero == 75
        assert tarifa.valor_texto == "tenant_custom"


@pytest.mark.django_db
class TestLimpiarMovimientosSaldosInventario:
    def test_ejecutar_elimina_saldo_producto_sin_items_vivos(
        self, empresa_limpieza, periodo_abierto
    ):
        from ewoa.inventory.models.documentos import SaldoProducto
        from ewoa.inventory.tests.factories import (
            BodegaFactory,
            DocumentoItemFactory,
            ProductoFactory,
        )

        tipo = TipoDocumentoFactory(activo=True, es_documento_electronico=False)
        tercero = TerceroFactory(activo=True)
        bodega = BodegaFactory(activo=True)
        producto = ProductoFactory(activo=True)
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=tercero,
            fecha=date(2026, 4, 5),
            anulado=False,
        )
        DocumentoItemFactory(
            documento=doc,
            bodega=bodega,
            producto=producto,
            numero_item=1,
        )
        saldo, _ = SaldoProducto.objects.update_or_create(
            anio=2026,
            mes=4,
            bodega=bodega,
            producto=producto,
            defaults={
                "saldo_total": Decimal("10"),
                "costo_total": Decimal("100"),
                "ultimo_costo": Decimal("10"),
            },
        )

        result = LimpiarMovimientosEmpresaService.ejecutar(empresa_limpieza.id)

        assert not SaldoProducto.objects.filter(id=saldo.id).exists()
        assert result["resultado"]["eliminados"]["saldos_producto_inventario"] >= 1

    # pylint: disable=too-many-locals
    def test_ejecutar_conserva_saldo_de_documento_dian_con_items(
        self, empresa_limpieza, periodo_abierto
    ):
        from ewoa.inventory.models.documentos import SaldoProducto
        from ewoa.inventory.tests.factories import (
            BodegaFactory,
            DocumentoItemFactory,
            ProductoFactory,
        )

        bodega = BodegaFactory(activo=True)
        producto = ProductoFactory(activo=True)
        tercero = TerceroFactory(activo=True)
        tipo_elec = TipoDocumentoFactory(activo=True, es_documento_electronico=True)
        fv_dian = DocumentoFactory(
            tipo_de_documento=tipo_elec,
            tercero=tercero,
            fecha=date(2026, 4, 5),
            anulado=False,
        )
        DocumentoElectronicoFactory(
            documento=fv_dian,
            estado_envio=EstadoEnvioChoices.ENVIADO,
            cufe="CUFE-SALDO",
        )
        DocumentoItemFactory(
            documento=fv_dian,
            bodega=bodega,
            producto=producto,
            numero_item=1,
        )
        saldo_dian, _ = SaldoProducto.objects.update_or_create(
            anio=2026,
            mes=4,
            bodega=bodega,
            producto=producto,
            defaults={
                "saldo_total": Decimal("5"),
                "costo_total": Decimal("50"),
                "ultimo_costo": Decimal("10"),
            },
        )
        tipo = TipoDocumentoFactory(activo=True, es_documento_electronico=False)
        doc_borrable = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=tercero,
            fecha=date(2026, 4, 6),
        )
        saldo_borrable = SaldoProducto.objects.create(
            anio=2026,
            mes=4,
            bodega=bodega,
            producto=ProductoFactory(activo=True),
            saldo_total=Decimal("0"),
            costo_total=Decimal("0"),
            ultimo_costo=Decimal("0"),
        )

        LimpiarMovimientosEmpresaService.ejecutar(empresa_limpieza.id)

        assert Documento.objects.filter(id=fv_dian.id).exists()
        assert not Documento.objects.filter(id=doc_borrable.id).exists()
        assert SaldoProducto.objects.filter(id=saldo_dian.id).exists()
        assert not SaldoProducto.objects.filter(id=saldo_borrable.id).exists()


@pytest.mark.django_db
class TestLimpiarMovimientosOrdenDocumentos:
    def test_ordenar_documentos_hijos_primero(self):
        tipo = TipoDocumentoFactory.build()
        padre = DocumentoFactory.build(
            id=1, factura_origen_id=None, tipo_de_documento=tipo
        )
        hijo = DocumentoFactory.build(id=2, factura_origen_id=1, tipo_de_documento=tipo)
        orden = LimpiarMovimientosEmpresaService._ordenar_ids_documentos_para_borrado(
            [(padre.id, padre.factura_origen_id), (hijo.id, hijo.factura_origen_id)]
        )
        assert orden[0] == 2
        assert orden[1] == 1
