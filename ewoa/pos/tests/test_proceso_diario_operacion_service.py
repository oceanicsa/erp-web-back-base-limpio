"""
Proceso diario unificado: config, cuadre con FV facturación y validación CONDIA_007.
"""

import uuid
from datetime import date
from decimal import Decimal

import pytest

from ewoa.core.tests.factories import ConfiguracionGeneralFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento import DocumentoInvalidDataError
from ewoa.inventory.models.documentos import EstadoPagoChoices
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    TipoDocumentoFactory,
)
from ewoa.pos.constants import (
    CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
    CONFIG_USA_PROCESO_DIARIO,
    TIPO_OPERACION_RESTAURANTE,
)
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.services.control_diario_services import PosControlDiarioService
from ewoa.pos.services.proceso_diario_operacion_service import (
    ProcesoDiarioOperacionService,
)
from ewoa.pos.tests.test_control_diario_service import (
    _item_en_bodega,
    _mesa_para_bodega,
    _user_with_bodega_y_perms,
)
from ewoa.users.tests.factories import UserFactory


def _activar_proceso_diario(*, restaurante: bool = False) -> None:
    ConfiguracionGeneralFactory(
        configuracion=CONFIG_USA_PROCESO_DIARIO,
        valor_booleano=True,
    )
    if restaurante:
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
            valor_texto=TIPO_OPERACION_RESTAURANTE,
        )


@pytest.mark.django_db
@pytest.mark.unit
class TestProcesoDiarioOperacionConfig:
    def test_defaults_sin_config(self):
        assert ProcesoDiarioOperacionService.usa_proceso_diario() is False
        assert ProcesoDiarioOperacionService.tipo_operacion() == "retail"
        assert ProcesoDiarioOperacionService.es_modo_restaurante() is False

    def test_payload_para_front(self):
        _activar_proceso_diario(restaurante=True)
        payload = ProcesoDiarioOperacionService.payload_para_front()
        assert payload["usa_proceso_diario"] is True
        assert payload["tipo_operacion"] == TIPO_OPERACION_RESTAURANTE
        assert payload["hay_historial_caja"] is False

    def test_hay_historial_caja_sin_tabla_pos(self, monkeypatch):
        from django.db import ProgrammingError

        class _Qs:
            def using(self, _db):
                return self

            def exists(self):
                raise ProgrammingError('relation "pos_control_diario" does not exist')

        monkeypatch.setattr(PosControlDiario.objects, "all", lambda: _Qs())
        assert ProcesoDiarioOperacionService.hay_historial_caja() is False

    def test_payload_marca_historial_si_hubo_caja(self):
        bodega = BodegaFactory()
        PosControlDiario.objects.create(
            fecha=date(2026, 1, 5),
            bodega=bodega,
            esta_aperturado=False,
            base_inicial=Decimal("0"),
        )
        payload = ProcesoDiarioOperacionService.payload_para_front()
        assert payload["hay_historial_caja"] is True


@pytest.mark.django_db
@pytest.mark.unit
class TestProcesoDiarioValidacionDiaAbierto:
    def test_sin_flag_no_exige_dia(self):
        bodega = BodegaFactory()
        user = UserFactory(bodega=bodega)
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA
        )
        ProcesoDiarioOperacionService.validar_dia_abierto_si_proceso_diario(
            user, tipo
        )

    def test_con_flag_sin_dia_abierto_lanza_condia_007(self):
        _activar_proceso_diario()
        bodega = BodegaFactory()
        user = UserFactory(
            bodega=bodega,
            username=f"u_{uuid.uuid4().hex[:20]}",
            email=f"{uuid.uuid4().hex[:12]}@t.local",
        )
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA
        )
        with pytest.raises(DocumentoInvalidDataError) as exc:
            ProcesoDiarioOperacionService.validar_dia_abierto_si_proceso_diario(
                user, tipo
            )
        assert exc.value.detail["errors"][0]["code"] == "CONDIA_007"

    def test_con_flag_y_dia_abierto_ok(self):
        _activar_proceso_diario()
        fecha_d = date(2026, 3, 10)
        bodega = BodegaFactory(prefijo="U")
        user = UserFactory(
            bodega=bodega,
            username=f"u_{uuid.uuid4().hex[:20]}",
            email=f"{uuid.uuid4().hex[:12]}@t.local",
        )
        PosControlDiario.objects.create(
            fecha=fecha_d,
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA
        )
        ProcesoDiarioOperacionService.validar_dia_abierto_si_proceso_diario(
            user, tipo
        )


@pytest.mark.django_db
@pytest.mark.unit
class TestCuadreIncluyeFvFacturacionConProcesoDiario:
    def test_fv_sin_mesa_entra_en_cuadre_si_proceso_diario(self):
        _activar_proceso_diario()
        fecha_d = date(2025, 10, 5)
        bodega = BodegaFactory(prefijo="C")
        user = _user_with_bodega_y_perms(
            bodega, view=False, cuadre_caja=True, abrir=False, cerrar=False
        )
        PosControlDiario.objects.create(
            fecha=fecha_d,
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        doc_facturacion = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            prefijo=bodega.prefijo,
            fecha=date(2025, 10, 7),
            fecha_cierre=fecha_d,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        _item_en_bodega(doc_facturacion, bodega)

        out = PosControlDiarioService.obtener_cuadre_caja_dia_abierto(user)

        assert doc_facturacion.id in {d["id"] for d in out["documentos"]}

    def test_fv_sin_mesa_no_entra_sin_proceso_diario(self):
        fecha_d = date(2025, 10, 5)
        bodega = BodegaFactory(prefijo="C")
        user = _user_with_bodega_y_perms(
            bodega, view=False, cuadre_caja=True, abrir=False, cerrar=False
        )
        PosControlDiario.objects.create(
            fecha=fecha_d,
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        doc_facturacion = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            prefijo=bodega.prefijo,
            fecha=date(2025, 10, 7),
            fecha_cierre=fecha_d,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        _item_en_bodega(doc_facturacion, bodega)

        out = PosControlDiarioService.obtener_cuadre_caja_dia_abierto(user)

        assert doc_facturacion.id not in {d["id"] for d in out["documentos"]}

    def test_touch_con_mesa_sigue_en_cuadre_con_proceso_diario(self):
        _activar_proceso_diario()
        fecha_d = date(2025, 10, 11)
        bodega = BodegaFactory(prefijo="Z")
        user = _user_with_bodega_y_perms(
            bodega, view=False, cuadre_caja=True, abrir=False, cerrar=False
        )
        PosControlDiario.objects.create(
            fecha=fecha_d,
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        mesa = _mesa_para_bodega(bodega)
        doc_touch = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            prefijo=bodega.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            mesa=mesa,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        _item_en_bodega(doc_touch, bodega)

        out = PosControlDiarioService.obtener_cuadre_caja_dia_abierto(user)

        assert doc_touch.id in {d["id"] for d in out["documentos"]}
