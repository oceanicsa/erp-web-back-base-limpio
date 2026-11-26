"""
Pruebas: informe tirilla de cierre (validación, JSON, PDF continuo).
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from django.contrib.auth.models import Permission
from django.http import QueryDict

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import EstadoPagoChoices
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    DocumentoPagoFactory,
    FormaDePagoFactory,
    TipoDocumentoFactory,
)
from ewoa.pos.errors.errores_control_diario import PosControlDiarioDatosError
from ewoa.pos.errors.errores_informe_tirilla_cierre import (
    PosTirillaCierreDiaNoCerradoError,
    PosTirillaCierreRangoFechasError,
)
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.services.informe_tirilla_cierre_service import InformeTirillaCierreService
from ewoa.pos.services.tirilla_cierre_payload import (
    fecha_larga_es,
    fecha_semana_y_larga,
)
from ewoa.pos.tests.factories import (
    PosReciboEgresoFactory,
    PosReciboIngresoFactory,
    PosSeccionBodegaFactory,
    PosSeccionMesaFactory,
)
from ewoa.users.tests.factories import UserFactory


def _user_informe_tirilla(bodega):
    """Usuario con bodega, consulta control diario y lectura de documentos."""
    user = UserFactory(
        bodega=bodega,
        username=f"ttc_{uuid.uuid4().hex[:20]}",
        email=f"{uuid.uuid4().hex[:12]}@test.local",
    )
    p_pos = Permission.objects.get(
        codename="view_poscontroldiario",
        content_type__app_label="pos",
    )
    p_doc = Permission.objects.get(
        codename="view_documento",
        content_type__app_label="inventory",
        content_type__model="documento",
    )
    user.user_permissions.add(p_pos, p_doc)
    user.save()
    return user


def _req(**params) -> object:
    q = QueryDict(mutable=True)
    for k, v in params.items():
        if v is not None:
            q[k] = str(v)
    return type("Req", (), {"query_params": q})()


def _req_tirilla(bodega, **params) -> object:
    """Informe tirilla: bodega obligatoria en query (id. de la caja del usuario)."""
    merged = {"bodega": str(bodega.id), **params}
    return _req(**merged)


def _control_cerrado(bodega, fecha_d: date, *, usuario):
    return PosControlDiario.objects.create(
        fecha=fecha_d,
        bodega=bodega,
        esta_aperturado=False,
        base_inicial=Decimal("0"),
        usuario_aperturo=usuario,
        usuario_cerro=usuario,
    )


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestInformeTirillaCierreValidacion:
    def test_cuando_fecha_inicial_mayor_que_final_entonces_tircer_001(self):
        bodega = BodegaFactory()
        user = _user_informe_tirilla(bodega)
        PeriodoFactory(anio=2025, mes=3, estado=EstadoPeriodoChoices.ABIERTO)
        req = _req_tirilla(
            bodega,
            fecha_inicial="2025-03-20",
            fecha_final="2025-03-10",
        )
        with pytest.raises(PosTirillaCierreRangoFechasError) as exc:
            InformeTirillaCierreService.datos_desde_peticion(user, req)
        assert exc.value.detail["errors"][0]["code"] == "TIRCER_001"

    def test_cuando_falta_fecha_inicial_entonces_condia_006(self):
        bodega = BodegaFactory()
        user = _user_informe_tirilla(bodega)
        req = _req_tirilla(bodega, fecha_final="2025-03-10")
        with pytest.raises(PosControlDiarioDatosError) as exc:
            InformeTirillaCierreService.datos_desde_peticion(user, req)
        assert exc.value.detail["errors"][0]["code"] == "CONDIA_006"

    def test_cuando_falta_bodega_entonces_condia_006(self):
        bodega = BodegaFactory()
        user = _user_informe_tirilla(bodega)
        PeriodoFactory(anio=2025, mes=3, estado=EstadoPeriodoChoices.ABIERTO)
        _control_cerrado(bodega, date(2025, 3, 5), usuario=user)
        req = _req(
            fecha_inicial="2025-03-05",
            fecha_final="2025-03-05",
        )
        with pytest.raises(PosControlDiarioDatosError) as exc:
            InformeTirillaCierreService.datos_desde_peticion(user, req)
        assert exc.value.detail["errors"][0]["code"] == "CONDIA_006"
        assert exc.value.detail["errors"][0]["field"] == "bodega"

    def test_cuando_dia_sin_control_entonces_tircer_002(self):
        bodega = BodegaFactory()
        user = _user_informe_tirilla(bodega)
        PeriodoFactory(anio=2025, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        req = _req_tirilla(bodega, fecha_inicial="2025-04-10", fecha_final="2025-04-10")
        with pytest.raises(PosTirillaCierreDiaNoCerradoError) as exc:
            InformeTirillaCierreService.datos_desde_peticion(user, req)
        assert exc.value.detail["errors"][0]["code"] == "TIRCER_002"

    def test_cuando_dia_aperturado_entonces_se_incluye_en_tirilla(self):
        bodega = BodegaFactory()
        user = _user_informe_tirilla(bodega)
        PeriodoFactory(anio=2025, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        PosControlDiario.objects.create(
            fecha=date(2025, 4, 12),
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
            usuario_aperturo=user,
        )
        req = _req_tirilla(bodega, fecha_inicial="2025-04-12", fecha_final="2025-04-12")
        data = InformeTirillaCierreService.datos_desde_peticion(user, req)
        assert len(data["tirillas"]) == 1
        assert data["tirillas"][0]["fecha"] == "2025-04-12"
        assert data["tirillas"][0]["cuadre"]["estado_dia"] == "Abierto"

    def test_cuando_tipos_doc_invalidos_entonces_condia_006(self):
        bodega = BodegaFactory()
        user = _user_informe_tirilla(bodega)
        PeriodoFactory(anio=2025, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
        _control_cerrado(bodega, date(2025, 5, 5), usuario=user)
        req = _req_tirilla(
            bodega,
            fecha_inicial="2025-05-05",
            fecha_final="2025-05-05",
            tipos_doc="999999",
        )
        with pytest.raises(PosControlDiarioDatosError) as exc:
            InformeTirillaCierreService.datos_desde_peticion(user, req)
        assert exc.value.detail["errors"][0]["field"] == "tipos_doc"

    def test_cuando_bodega_distinta_a_usuario_entonces_condia_006(self):
        bodega = BodegaFactory()
        otra = BodegaFactory()
        user = _user_informe_tirilla(bodega)
        PeriodoFactory(anio=2025, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
        _control_cerrado(bodega, date(2025, 5, 5), usuario=user)
        req = _req(
            bodega=str(otra.id),
            fecha_inicial="2025-05-05",
            fecha_final="2025-05-05",
        )
        with pytest.raises(PosControlDiarioDatosError) as exc:
            InformeTirillaCierreService.datos_desde_peticion(user, req)
        assert exc.value.detail["errors"][0]["code"] == "CONDIA_006"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestInformeTirillaCierreJson:
    def test_numero_transacciones_tirilla_usa_misma_regla_de_cuadre_caja(self):
        bodega = BodegaFactory(prefijo="A")
        user = _user_informe_tirilla(bodega)
        PeriodoFactory(anio=2025, mes=7, estado=EstadoPeriodoChoices.ABIERTO)
        _control_cerrado(bodega, date(2025, 7, 15), usuario=user)

        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )

        mesa = PosSeccionMesaFactory(
            seccion_bodega=PosSeccionBodegaFactory(bodega=bodega)
        )
        doc_fv = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            prefijo=bodega.prefijo,
            fecha=date(2025, 7, 15),
            fecha_cierre=date(2025, 7, 15),
            mesa=mesa,
            anulado=False,
        )
        DocumentoItemFactory(documento=doc_fv, bodega=bodega)
        doc_nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            prefijo=bodega.prefijo,
            fecha=date(2025, 7, 15),
            fecha_cierre=date(2025, 7, 15),
            factura_origen=doc_fv,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        DocumentoItemFactory(documento=doc_nc, bodega=bodega)
        doc_anulado = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            prefijo=bodega.prefijo,
            fecha=date(2025, 7, 15),
            fecha_cierre=date(2025, 7, 15),
            mesa=mesa,
            anulado=True,
        )
        DocumentoItemFactory(documento=doc_anulado, bodega=bodega)
        forma_pago = FormaDePagoFactory()
        PosReciboIngresoFactory(
            bodega=bodega,
            fecha=date(2025, 7, 15),
            forma_de_pago=forma_pago,
            valor=Decimal("100"),
        )
        PosReciboEgresoFactory(
            bodega=bodega,
            fecha=date(2025, 7, 15),
            forma_de_pago=forma_pago,
            valor=Decimal("50"),
        )

        req = _req_tirilla(
            bodega,
            fecha_inicial="2025-07-15",
            fecha_final="2025-07-15",
        )
        data = InformeTirillaCierreService.datos_desde_peticion(user, req)
        # 2 documentos no anulados + 1 recibo ingreso + 1 recibo egreso
        assert data["tirillas"][0]["cuadre"]["num_transacciones"] == 4

    def test_tipos_doc_excluye_factura_de_tipo_no_seleccionado(self):
        bodega = BodegaFactory(prefijo="01")
        user = _user_informe_tirilla(bodega)
        PeriodoFactory(anio=2026, mes=10, estado=EstadoPeriodoChoices.ABIERTO)
        _control_cerrado(bodega, date(2026, 10, 1), usuario=user)

        tipo_fv_a = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
            codigo="FVA",
        )
        tipo_fv_b = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
            codigo="FVB",
        )
        mesa = PosSeccionMesaFactory(
            seccion_bodega=PosSeccionBodegaFactory(bodega=bodega)
        )
        doc_b = DocumentoFactory(
            tipo_de_documento=tipo_fv_b,
            prefijo=bodega.prefijo,
            numero_documento=99,
            fecha=date(2026, 10, 1),
            fecha_cierre=date(2026, 10, 1),
            mesa=mesa,
            anulado=False,
        )
        DocumentoItemFactory(documento=doc_b, bodega=bodega)

        req = _req_tirilla(
            bodega,
            fecha_inicial="2026-10-01",
            fecha_final="2026-10-01",
            tipos_doc=str(tipo_fv_a.id),
        )
        data = InformeTirillaCierreService.datos_desde_peticion(user, req)
        rango_fv = data["tirillas"][0]["rango_facturas_txt"]
        assert "sin movimientos" in rango_fv
        assert data["tipos_doc"] == [tipo_fv_a.id]

    def test_tipos_doc_excluye_nc_con_origen_de_otro_tipo(self):
        bodega = BodegaFactory(prefijo="01")
        user = _user_informe_tirilla(bodega)
        PeriodoFactory(anio=2026, mes=11, estado=EstadoPeriodoChoices.ABIERTO)
        _control_cerrado(bodega, date(2026, 11, 5), usuario=user)

        tipo_fv_a = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
            codigo="FVA",
        )
        tipo_fv_b = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
            codigo="FVB",
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            codigo="NC",
        )
        mesa = PosSeccionMesaFactory(
            seccion_bodega=PosSeccionBodegaFactory(bodega=bodega)
        )
        doc_fv = DocumentoFactory(
            tipo_de_documento=tipo_fv_b,
            prefijo=bodega.prefijo,
            numero_documento=10,
            fecha=date(2026, 11, 5),
            fecha_cierre=date(2026, 11, 5),
            mesa=mesa,
            anulado=False,
            tot_gran_total=Decimal("50000"),
            tot_valor_iva=Decimal("9500"),
        )
        DocumentoItemFactory(
            documento=doc_fv,
            bodega=bodega,
            tot_base=Decimal("50000"),
            tot_valor_iva=Decimal("9500"),
        )
        doc_nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            prefijo=bodega.prefijo,
            numero_documento=11,
            fecha=date(2026, 11, 5),
            fecha_cierre=date(2026, 11, 5),
            factura_origen=doc_fv,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            tot_gran_total=Decimal("9000"),
            tot_valor_iva=Decimal("1437"),
        )
        DocumentoItemFactory(
            documento=doc_nc,
            bodega=bodega,
            tot_base=Decimal("9000"),
            tot_valor_iva=Decimal("1437"),
        )
        efectivo = FormaDePagoFactory(descripcion="Efectivo")
        DocumentoPagoFactory(
            documento=doc_nc,
            forma_pago=efectivo,
            valor_pago=Decimal("9000"),
        )

        req = _req_tirilla(
            bodega,
            fecha_inicial="2026-11-05",
            fecha_final="2026-11-05",
            tipos_doc=str(tipo_fv_a.id),
        )
        data = InformeTirillaCierreService.datos_desde_peticion(user, req)
        t0 = data["tirillas"][0]
        rf = t0["resumen_facturacion"]
        cuadre = t0["cuadre"]["totales_cuadre"]

        assert rf["total_notas_credito"] == Decimal("0")
        assert cuadre["total_notas_credito"] == Decimal("0")
        assert "sin movimientos" in t0["rango_notas_credito_txt"]
        for fp in t0["ventas_por_forma_pago"]["formas"]:
            assert fp["base_iva"] == Decimal("0")
            assert fp["iva"] == Decimal("0")

    def test_resumen_nc_coincide_con_cuadre_al_filtrar_tipo(self):
        bodega = BodegaFactory(prefijo="01")
        user = _user_informe_tirilla(bodega)
        PeriodoFactory(anio=2026, mes=11, estado=EstadoPeriodoChoices.ABIERTO)
        _control_cerrado(bodega, date(2026, 11, 6), usuario=user)

        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
            codigo="FEP",
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            codigo="NC",
        )
        mesa = PosSeccionMesaFactory(
            seccion_bodega=PosSeccionBodegaFactory(bodega=bodega)
        )
        doc_fv = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            prefijo=bodega.prefijo,
            numero_documento=20,
            fecha=date(2026, 11, 6),
            fecha_cierre=date(2026, 11, 6),
            mesa=mesa,
            anulado=False,
            tot_gran_total=Decimal("50000"),
            tot_valor_iva=Decimal("9500"),
        )
        DocumentoItemFactory(
            documento=doc_fv,
            bodega=bodega,
            tot_base=Decimal("50000"),
            tot_valor_iva=Decimal("9500"),
        )
        doc_nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            prefijo=bodega.prefijo,
            numero_documento=21,
            fecha=date(2026, 11, 6),
            fecha_cierre=date(2026, 11, 6),
            factura_origen=doc_fv,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            tot_gran_total=Decimal("9000"),
            tot_valor_iva=Decimal("1437"),
        )
        DocumentoItemFactory(
            documento=doc_nc,
            bodega=bodega,
            tot_base=Decimal("9000"),
            tot_valor_iva=Decimal("1437"),
        )
        efectivo = FormaDePagoFactory(descripcion="Efectivo")
        DocumentoPagoFactory(
            documento=doc_fv,
            forma_pago=efectivo,
            valor_pago=Decimal("50000"),
        )
        DocumentoPagoFactory(
            documento=doc_nc,
            forma_pago=efectivo,
            valor_pago=Decimal("9000"),
        )

        req = _req_tirilla(
            bodega,
            fecha_inicial="2026-11-06",
            fecha_final="2026-11-06",
            tipos_doc=str(tipo_fv.id),
        )
        data = InformeTirillaCierreService.datos_desde_peticion(user, req)
        t0 = data["tirillas"][0]
        rf = t0["resumen_facturacion"]
        cuadre_nc = t0["cuadre"]["totales_cuadre"]["total_notas_credito"]
        fp_nc = next(
            fp["notas_credito"]
            for fp in t0["ventas_por_forma_pago"]["formas"]
            if fp["notas_credito"]
        )

        assert rf["total_notas_credito"] == Decimal("9000")
        assert cuadre_nc == Decimal("9000")
        assert fp_nc == Decimal("9000")

    def test_ventas_por_forma_propina_coincide_con_cuadre_varios_items(self):
        """Varios ítems duplicaban pagos en prorrateo; propina debe ser la del cuadre."""
        bodega = BodegaFactory(prefijo="01")
        user = _user_informe_tirilla(bodega)
        PeriodoFactory(anio=2026, mes=9, estado=EstadoPeriodoChoices.ABIERTO)
        _control_cerrado(bodega, date(2026, 9, 20), usuario=user)

        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
            codigo="001",
        )
        mesa = PosSeccionMesaFactory(
            seccion_bodega=PosSeccionBodegaFactory(bodega=bodega)
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            prefijo=bodega.prefijo,
            numero_documento=114,
            fecha=date(2026, 9, 20),
            fecha_cierre=date(2026, 9, 20),
            mesa=mesa,
            anulado=False,
            estado_pago=EstadoPagoChoices.PAGADO,
            tot_gran_total=Decimal("100000"),
            tot_valor_iva=Decimal("0"),
        )
        for i in range(3):
            DocumentoItemFactory(
                documento=doc,
                bodega=bodega,
                cantidad=Decimal("1"),
                precio_unitario=Decimal("10000"),
                tot_base=Decimal("10000"),
            )
        nequi = FormaDePagoFactory(descripcion="Nequi")
        DocumentoPagoFactory(
            documento=doc,
            forma_pago=nequi,
            valor_pago=Decimal("100000"),
            valor_propina=Decimal("10000"),
        )

        req = _req_tirilla(
            bodega,
            fecha_inicial="2026-09-20",
            fecha_final="2026-09-20",
            tipos_doc=str(tipo_fv.id),
        )
        data = InformeTirillaCierreService.datos_desde_peticion(user, req)
        t0 = data["tirillas"][0]
        cuadre_fp = {int(r["forma_pago_id"]): r for r in t0["cuadre"]["formas_cuadre"]}
        vfp = t0["ventas_por_forma_pago"]
        for fp in vfp["formas"]:
            cid = int(fp["forma_pago_id"])
            assert fp["propina"] == cuadre_fp[cid]["propina"]
        assert (
            vfp["totales"]["propina"] == t0["cuadre"]["totales_cuadre"]["total_propina"]
        )

    def test_rango_notas_credito_incluye_nc_tipo_si_unico(self):
        """NC POS suele ser SI_UNICO; la tirilla debe mostrar rango, no «sin movimientos»."""
        bodega = BodegaFactory(prefijo="01")
        user = _user_informe_tirilla(bodega)
        PeriodoFactory(anio=2026, mes=9, estado=EstadoPeriodoChoices.ABIERTO)
        _control_cerrado(bodega, date(2026, 9, 14), usuario=user)

        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
            codigo="FEP",
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            codigo="NC",
        )
        mesa = PosSeccionMesaFactory(
            seccion_bodega=PosSeccionBodegaFactory(bodega=bodega)
        )
        doc_fv = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            prefijo=bodega.prefijo,
            numero_documento=351,
            fecha=date(2026, 9, 14),
            fecha_cierre=date(2026, 9, 14),
            mesa=mesa,
            anulado=False,
        )
        DocumentoItemFactory(documento=doc_fv, bodega=bodega)
        doc_nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            prefijo="01",
            numero_documento=42,
            fecha=date(2026, 9, 14),
            fecha_cierre=date(2026, 9, 14),
            factura_origen=doc_fv,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        DocumentoItemFactory(documento=doc_nc, bodega=bodega)

        req = _req_tirilla(
            bodega,
            fecha_inicial="2026-09-14",
            fecha_final="2026-09-14",
        )
        data = InformeTirillaCierreService.datos_desde_peticion(user, req)
        rango_nc = data["tirillas"][0]["rango_notas_credito_txt"]
        assert "sin movimientos" not in rango_nc
        assert "01-42" in rango_nc

    def test_rango_con_dia_sin_control_no_bloquea_e_imprime_los_existentes(self):
        bodega = BodegaFactory()
        user = _user_informe_tirilla(bodega)
        PeriodoFactory(anio=2025, mes=7, estado=EstadoPeriodoChoices.ABIERTO)
        _control_cerrado(bodega, date(2025, 7, 8), usuario=user)
        # 2025-07-09 sin control (debe omitirse)
        _control_cerrado(bodega, date(2025, 7, 10), usuario=user)

        req = _req_tirilla(
            bodega,
            fecha_inicial="2025-07-08",
            fecha_final="2025-07-10",
        )
        data = InformeTirillaCierreService.datos_desde_peticion(user, req)
        assert [t["fecha"] for t in data["tirillas"]] == ["2025-07-08", "2025-07-10"]

    def test_un_dia_cerrado_devuelve_una_tirilla(self):
        bodega = BodegaFactory()
        user = _user_informe_tirilla(bodega)
        PeriodoFactory(anio=2025, mes=7, estado=EstadoPeriodoChoices.ABIERTO)
        _control_cerrado(bodega, date(2025, 7, 8), usuario=user)
        req = _req_tirilla(bodega, fecha_inicial="2025-07-08", fecha_final="2025-07-08")
        data = InformeTirillaCierreService.datos_desde_peticion(user, req)
        assert data["fecha_inicial"] == "2025-07-08"
        assert data["fecha_final"] == "2025-07-08"
        assert data["bodega_id"] == bodega.id
        assert len(data["tirillas"]) == 1
        t0 = data["tirillas"][0]
        assert t0["fecha"] == "2025-07-08"
        assert "cuadre" in t0
        assert "resumen_facturacion" in t0
        assert "ventas_por_forma_pago" in t0
        assert t0["cuadre"]["estado_dia"] == "Cerrado"
        assert t0["cerrado_por"]

    def test_rango_dos_dias_cerrados_dos_tirillas(self):
        bodega = BodegaFactory()
        user = _user_informe_tirilla(bodega)
        PeriodoFactory(anio=2025, mes=8, estado=EstadoPeriodoChoices.ABIERTO)
        _control_cerrado(bodega, date(2025, 8, 1), usuario=user)
        _control_cerrado(bodega, date(2025, 8, 2), usuario=user)
        req = _req_tirilla(bodega, fecha_inicial="2025-08-01", fecha_final="2025-08-02")
        data = InformeTirillaCierreService.datos_desde_peticion(user, req)
        assert len(data["tirillas"]) == 2
        assert data["tirillas"][0]["fecha"] == "2025-08-01"
        assert data["tirillas"][1]["fecha"] == "2025-08-02"

    def test_cerrado_por_query_sobreescribe_etiqueta(self):
        bodega = BodegaFactory()
        user = _user_informe_tirilla(bodega)
        PeriodoFactory(anio=2025, mes=9, estado=EstadoPeriodoChoices.ABIERTO)
        _control_cerrado(bodega, date(2025, 9, 9), usuario=user)
        req = _req_tirilla(
            bodega,
            fecha_inicial="2025-09-09",
            fecha_final="2025-09-09",
            cerrado_por="Responsable QA",
        )
        data = InformeTirillaCierreService.datos_desde_peticion(user, req)
        assert data["cerrado_por"] == "Responsable QA"
        assert data["tirillas"][0]["cerrado_por"] == "Responsable QA"

    def test_tarifas_con_impuesto_cero_no_aparecen_en_resumen(self):
        bodega = BodegaFactory(prefijo="A")
        user = _user_informe_tirilla(bodega)
        PeriodoFactory(anio=2025, mes=10, estado=EstadoPeriodoChoices.ABIERTO)
        _control_cerrado(bodega, date(2025, 10, 1), usuario=user)

        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        mesa = PosSeccionMesaFactory(
            seccion_bodega=PosSeccionBodegaFactory(bodega=bodega)
        )
        doc_fv = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            prefijo=bodega.prefijo,
            fecha=date(2025, 10, 1),
            fecha_cierre=date(2025, 10, 1),
            mesa=mesa,
            anulado=False,
        )
        DocumentoItemFactory(
            documento=doc_fv,
            bodega=bodega,
            impuesto_iva_porcentaje=Decimal("0"),
            impuesto_inc_porcentaje=Decimal("0"),
            tot_base=Decimal("10000"),
            tot_valor_iva=Decimal("0"),
            tot_base_inc=Decimal("10000"),
            tot_valor_inc=Decimal("0"),
        )
        DocumentoItemFactory(
            documento=doc_fv,
            bodega=bodega,
            impuesto_iva_porcentaje=Decimal("19"),
            tot_base=Decimal("5000"),
            tot_valor_iva=Decimal("950"),
            tot_base_inc=Decimal("0"),
            tot_valor_inc=Decimal("0"),
        )

        req = _req_tirilla(
            bodega,
            fecha_inicial="2025-10-01",
            fecha_final="2025-10-01",
        )
        data = InformeTirillaCierreService.datos_desde_peticion(user, req)
        rf = data["tirillas"][0]["resumen_facturacion"]
        assert rf["iva_por_tarifa"] == [
            {
                "tarifa_pct": 19.0,
                "tarifa_txt": "19",
                "base": Decimal("5000"),
                "base_fmt": "5.000,00",
                "impuesto": Decimal("950"),
                "impuesto_fmt": "950,00",
            }
        ]
        assert rf["impuesto_consumo_por_tarifa"] == []


@pytest.mark.unit
class TestInformeTirillaCierreEstimarAlto:
    def test_estimar_alto_mm_acota_y_suma_bloques(self):
        data = {
            "tirillas": [
                {
                    "cuadre": {"formas_cuadre": [{"x": 1}]},
                    "resumen_facturacion": {
                        "iva_por_tarifa": [1, 2],
                        "impuesto_consumo_por_tarifa": [1],
                    },
                    "recibos_ingreso": [1, 2],
                    "recibos_egreso": [],
                    "ventas_por_forma_pago": {"formas": [1, 2, 3]},
                },
                {
                    "cuadre": {"formas_cuadre": []},
                    "resumen_facturacion": {
                        "iva_por_tarifa": [],
                        "impuesto_consumo_por_tarifa": [],
                    },
                    "recibos_ingreso": [],
                    "recibos_egreso": [],
                    "ventas_por_forma_pago": {"formas": []},
                },
            ]
        }
        alto = InformeTirillaCierreService._estimar_alto_mm(data)
        assert alto >= 280
        assert alto <= 12000


@pytest.mark.unit
class TestTirillaCierrePayloadFormatosFecha:
    def test_fecha_larga_es(self):
        assert "marzo" in fecha_larga_es(date(2025, 3, 27))
        assert "2025" in fecha_larga_es(date(2025, 3, 27))

    def test_fecha_semana_y_larga(self):
        s = fecha_semana_y_larga(date(2025, 4, 1))
        assert "Abril" in s
        assert "2025" in s


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestInformeTirillaCierrePdf:
    @patch("ewoa.pos.services.informe_tirilla_cierre_service.HTML")
    def test_pdf_llama_weasyprint_y_devuelve_file_response(self, mock_html_cls):
        bodega = BodegaFactory()
        user = _user_informe_tirilla(bodega)
        PeriodoFactory(anio=2025, mes=10, estado=EstadoPeriodoChoices.ABIERTO)
        _control_cerrado(bodega, date(2025, 10, 10), usuario=user)
        req = _req_tirilla(
            bodega,
            fecha_inicial="2025-10-10",
            fecha_final="2025-10-10",
            imprimir="true",
        )
        inst = MagicMock()
        inst.write_pdf.return_value = b"%PDF-1.4 mock"
        mock_html_cls.return_value = inst
        resp = InformeTirillaCierreService.respuesta_desde_peticion(user, req)
        assert resp.status_code == 200
        assert resp["Content-Type"] == "application/pdf"
        mock_html_cls.assert_called_once()
        inst.write_pdf.assert_called_once()
        body = b"".join(resp.streaming_content)
        assert body.startswith(b"%PDF")

    @patch("ewoa.pos.services.informe_tirilla_cierre_service.HTML")
    def test_pdf_un_solo_documento_continuo_altura_total(self, mock_html_cls):
        """Un solo @page cuyo alto estimado cubre todos los días (tirilla continua)."""
        bodega = BodegaFactory()
        user = _user_informe_tirilla(bodega)
        PeriodoFactory(anio=2025, mes=11, estado=EstadoPeriodoChoices.ABIERTO)
        _control_cerrado(bodega, date(2025, 11, 1), usuario=user)
        _control_cerrado(bodega, date(2025, 11, 2), usuario=user)
        req = _req_tirilla(
            bodega,
            fecha_inicial="2025-11-01",
            fecha_final="2025-11-02",
            imprimir="true",
        )
        captured: dict = {}

        def _capture_html(string, **_kw):
            captured["html"] = string
            m = MagicMock()
            m.write_pdf.return_value = b"%PDF"
            return m

        mock_html_cls.side_effect = _capture_html
        InformeTirillaCierreService.pdf_desde_peticion(user, req)
        html = captured.get("html", "")
        assert html.count("@page") >= 1
        assert "dia-bloque" in html
        assert html.count("dia-bloque") >= 2
