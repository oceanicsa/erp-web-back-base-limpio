"""
Pruebas unitarias: control diario POS (listar, aperturar y cerrar día).
"""

import uuid
from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission

from ewoa.common.errors.errores_periodo import PeriodoClosedError, PeriodoNotFoundError
from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.core.tests.factories import ConfiguracionGeneralFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoElectronico,
    EstadoEnvioChoices,
    EstadoPagoChoices,
)
from ewoa.inventory.models.forma_pago import ValoresMetodoDePagoDian
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    NaturalezaChoices,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    DocumentoPagoFactory,
    FormaDePagoFactory,
    TipoDocumentoFactory,
)
from ewoa.pos.errors.errores_control_diario import (
    PosControlDiarioCierreBloqueadoError,
    PosControlDiarioDatosError,
    PosControlDiarioDiaCerradoError,
    PosControlDiarioDiaExistenteError,
    PosControlDiarioDiaPrevioAperturadoError,
    PosControlDiarioPermissionError,
    PosControlDiarioReaperturaYaAperturadoError,
)
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.services.control_diario_services import PosControlDiarioService
from ewoa.pos.tests.factories import (
    PosReciboEgresoFactory,
    PosReciboIngresoFactory,
    PosSeccionBodegaFactory,
    PosSeccionMesaFactory,
)
from ewoa.users.tests.factories import UserFactory


def _item_en_bodega(documento, bodega):
    return DocumentoItemFactory(documento=documento, bodega=bodega)


def _mesa_para_bodega(bodega):
    seccion = PosSeccionBodegaFactory(bodega=bodega)
    return PosSeccionMesaFactory(seccion_bodega=seccion)


def _user_with_bodega_y_perms(
    bodega,
    *,
    view: bool = True,
    abrir: bool = False,
    cerrar: bool = False,
    reaperturar: bool = False,
    cuadre_caja: bool = False,
):
    user = UserFactory(
        bodega=bodega,
        username=f"tu_{uuid.uuid4().hex[:24]}",
        email=f"{uuid.uuid4().hex[:16]}@test.local",
    )
    perms = []
    if view:
        perms.append("view_poscontroldiario")
    if abrir:
        perms.append("abrir_dia_poscontroldiario")
    if cerrar:
        perms.append("cerrar_dia_poscontroldiario")
    if reaperturar:
        perms.append("reaperturar_dia_poscontroldiario")
    if cuadre_caja:
        perms.append("cuadre_caja_poscontroldiario")
    for codename in perms:
        perm = Permission.objects.get(codename=codename)
        user.user_permissions.add(perm)
    user.save()
    return user


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosControlDiarioApertura:
    def test_cuando_apertura_sin_permiso_entonces_condia_001(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, view=True)
        PeriodoFactory(anio=2025, mes=3, estado=EstadoPeriodoChoices.ABIERTO)

        with pytest.raises(PosControlDiarioPermissionError) as exc:
            PosControlDiarioService.aperturar_dia(
                user, {"fecha": "2025-03-15", "base_inicial": 0}
            )
        assert exc.value.detail["errors"][0]["code"] == "CONDIA_001"

    def test_cuando_apertura_valida_entonces_crea_registro(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, view=True, abrir=True)
        PeriodoFactory(anio=2025, mes=3, estado=EstadoPeriodoChoices.ABIERTO)

        out = PosControlDiarioService.aperturar_dia(
            user, {"fecha": "2025-03-10", "base_inicial": "100.50"}
        )

        assert out["bodega"] == bodega.id
        assert out["fecha"] == "2025-03-10"
        assert out["esta_aperturado"] is True
        assert Decimal(str(out["base_inicial"])) == Decimal("100.50")
        assert PosControlDiario.objects.filter(
            fecha=date(2025, 3, 10), bodega=bodega
        ).exists()

    def test_cuando_sin_fecha_entonces_condia_006(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, abrir=True)

        with pytest.raises(PosControlDiarioDatosError) as exc:
            PosControlDiarioService.aperturar_dia(user, {"base_inicial": 0})
        assert exc.value.detail["errors"][0]["code"] == "CONDIA_006"
        assert "fecha" in exc.value.detail["errors"][0]["message"].lower()

    def test_cuando_periodo_no_existe_entonces_per_003(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, abrir=True)

        with pytest.raises(PeriodoNotFoundError) as exc:
            PosControlDiarioService.aperturar_dia(
                user, {"fecha": "2099-07-01", "base_inicial": 0}
            )
        assert exc.value.detail["errors"][0]["code"] == "PER_003"

    def test_cuando_periodo_cerrado_entonces_per_007(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, abrir=True)
        PeriodoFactory(anio=2025, mes=4, estado=EstadoPeriodoChoices.CERRADO)

        with pytest.raises(PeriodoClosedError) as exc:
            PosControlDiarioService.aperturar_dia(
                user, {"fecha": "2025-04-10", "base_inicial": 0}
            )
        assert exc.value.detail["errors"][0]["code"] == "PER_007"

    def test_cuando_dia_ya_registrado_aperturado_entonces_condia_002(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, abrir=True)
        PeriodoFactory(anio=2025, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
        PosControlDiario.objects.create(
            fecha=date(2025, 5, 12),
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )

        with pytest.raises(PosControlDiarioDiaExistenteError) as exc:
            PosControlDiarioService.aperturar_dia(
                user, {"fecha": "2025-05-12", "base_inicial": 0}
            )
        assert exc.value.detail["errors"][0]["code"] == "CONDIA_002"
        assert "aperturado" in exc.value.detail["errors"][0]["message"].lower()

    def test_cuando_dia_ya_registrado_cerrado_entonces_condia_002(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, abrir=True)
        PeriodoFactory(anio=2025, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
        PosControlDiario.objects.create(
            fecha=date(2025, 5, 20),
            bodega=bodega,
            esta_aperturado=False,
            base_inicial=Decimal("0"),
        )

        with pytest.raises(PosControlDiarioDiaExistenteError):
            PosControlDiarioService.aperturar_dia(
                user, {"fecha": "2025-05-20", "base_inicial": 0}
            )

    def test_cuando_no_hay_registros_entonces_apertura_ok(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, abrir=True)
        PeriodoFactory(anio=2025, mes=6, estado=EstadoPeriodoChoices.ABIERTO)

        PosControlDiarioService.aperturar_dia(
            user, {"fecha": "2025-06-01", "base_inicial": 0}
        )
        assert PosControlDiario.objects.count() == 1

    def test_cuando_dia_posterior_inmediato_al_ultimo_cerrado_entonces_ok(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, abrir=True)
        PeriodoFactory(anio=2025, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
        PosControlDiario.objects.create(
            fecha=date(2025, 6, 10),
            bodega=bodega,
            esta_aperturado=False,
            base_inicial=Decimal("0"),
        )

        PosControlDiarioService.aperturar_dia(
            user, {"fecha": "2025-06-11", "base_inicial": 0}
        )
        assert (
            PosControlDiario.objects.filter(
                bodega=bodega, fecha=date(2025, 6, 11)
            ).count()
            == 1
        )

    def test_cuando_dia_posterior_no_contiguo_ultimo_cerrado_entonces_ok(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, abrir=True)
        PeriodoFactory(anio=2025, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
        PosControlDiario.objects.create(
            fecha=date(2025, 6, 1),
            bodega=bodega,
            esta_aperturado=False,
            base_inicial=Decimal("0"),
        )

        PosControlDiarioService.aperturar_dia(
            user, {"fecha": "2025-06-20", "base_inicial": 0}
        )
        assert PosControlDiario.objects.filter(bodega=bodega).count() == 2

    def test_cuando_ultimo_dia_aun_aperturado_entonces_condia_008(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, abrir=True)
        PeriodoFactory(anio=2025, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
        PosControlDiario.objects.create(
            fecha=date(2025, 6, 5),
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )

        with pytest.raises(PosControlDiarioDiaPrevioAperturadoError) as exc:
            PosControlDiarioService.aperturar_dia(
                user, {"fecha": "2025-06-10", "base_inicial": 0}
            )
        assert exc.value.detail["errors"][0]["code"] == "CONDIA_008"

    def test_cuando_existen_registros_posteriores_entonces_condia_006(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, abrir=True)
        PeriodoFactory(anio=2025, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
        PosControlDiario.objects.create(
            fecha=date(2025, 6, 15),
            bodega=bodega,
            esta_aperturado=False,
            base_inicial=Decimal("0"),
        )

        with pytest.raises(PosControlDiarioDatosError) as exc:
            PosControlDiarioService.aperturar_dia(
                user, {"fecha": "2025-06-10", "base_inicial": 0}
            )
        assert exc.value.detail["errors"][0]["code"] == "CONDIA_006"
        assert "último" in exc.value.detail["errors"][0]["message"].lower()
        assert "15/06/2025" in exc.value.detail["errors"][0]["message"]

    def test_cuando_base_inicial_negativa_entonces_condia_006(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, abrir=True)
        PeriodoFactory(anio=2025, mes=7, estado=EstadoPeriodoChoices.ABIERTO)

        with pytest.raises(PosControlDiarioDatosError) as exc:
            PosControlDiarioService.aperturar_dia(
                user, {"fecha": "2025-07-01", "base_inicial": -1}
            )
        assert exc.value.detail["errors"][0]["code"] == "CONDIA_006"
        assert "base" in exc.value.detail["errors"][0]["message"].lower()

    @patch(
        "ewoa.pos.services.control_diario_services.timezone.localdate",
        return_value=date(2025, 7, 5),
    )
    def test_cuando_fecha_posterior_a_hoy_apertura_rechazada(self, _mock):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, abrir=True)
        PeriodoFactory(anio=2025, mes=7, estado=EstadoPeriodoChoices.ABIERTO)

        with pytest.raises(PosControlDiarioDatosError) as exc:
            PosControlDiarioService.aperturar_dia(
                user, {"fecha": "2025-07-10", "base_inicial": 0}
            )
        assert exc.value.detail["errors"][0]["code"] == "CONDIA_006"
        assert "posterior" in exc.value.detail["errors"][0]["message"].lower()
        assert "05/07/2025" in exc.value.detail["errors"][0]["message"]
        assert not PosControlDiario.objects.filter(
            fecha=date(2025, 7, 10), bodega=bodega
        ).exists()


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosControlDiarioListar:
    def test_admin_lista_solo_su_bodega_en_la_fecha(self):
        b1 = BodegaFactory()
        b2 = BodegaFactory()
        admin = UserFactory(
            is_superuser=True,
            username=f"adm_{uuid.uuid4().hex[:20]}",
            email=f"{uuid.uuid4().hex[:16]}@admin.test",
        )
        perm = Permission.objects.get(codename="view_poscontroldiario")
        admin.user_permissions.add(perm)
        admin.bodega = b1
        admin.save()

        PosControlDiario.objects.create(
            fecha=date(2025, 8, 1),
            bodega=b1,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        PosControlDiario.objects.create(
            fecha=date(2025, 8, 1),
            bodega=b2,
            esta_aperturado=False,
            base_inicial=Decimal("0"),
        )

        data = PosControlDiarioService.listar_por_fecha(admin, "2025-08-01")
        assert len(data) == 1
        assert data[0]["bodega"] == b1.id

    def test_no_admin_solo_su_bodega(self):
        b1 = BodegaFactory()
        b2 = BodegaFactory()
        user = _user_with_bodega_y_perms(b1, view=True)
        PosControlDiario.objects.create(
            fecha=date(2025, 8, 10),
            bodega=b1,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        PosControlDiario.objects.create(
            fecha=date(2025, 8, 10),
            bodega=b2,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )

        data = PosControlDiarioService.listar_por_fecha(user, "2025-08-10")
        assert len(data) == 1
        assert data[0]["bodega"] == b1.id

    def test_usuario_solo_permiso_cerrar_puede_listar_sin_view(self):
        """
        Quien solo puede cerrar día debe poder listar por fecha sin
        `view_poscontroldiario`.
        """
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, view=False, cerrar=True)
        PosControlDiario.objects.create(
            fecha=date(2025, 8, 20),
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        data = PosControlDiarioService.listar_por_fecha(user, "2025-08-20")
        assert len(data) == 1
        assert data[0]["bodega"] == bodega.id


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosControlDiarioContextoLectura:
    def test_obtener_contexto_con_solo_permiso_abrir_sin_view(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, view=False, abrir=True)
        ctx = PosControlDiarioService.obtener_contexto_apertura(user)
        assert "fecha_sistema" in ctx
        assert ctx.get("bodega_id") == bodega.id

    def test_obtener_contexto_sin_bodega_incluye_flags_proceso_diario(self):
        ConfiguracionGeneralFactory(
            configuracion="usa_proceso_diario",
            valor_booleano=True,
        )
        user = UserFactory(
            bodega=None,
            username=f"tu_{uuid.uuid4().hex[:24]}",
            email=f"{uuid.uuid4().hex[:16]}@test.local",
        )
        user.user_permissions.add(
            Permission.objects.get(codename="abrir_dia_poscontroldiario")
        )
        ctx = PosControlDiarioService.obtener_contexto_apertura(user)
        assert ctx.get("bodega_id") is None
        assert ctx.get("usa_proceso_diario") is True
        assert ctx.get("dia_abierto") is False
        assert "tipo_operacion" in ctx


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosControlDiarioCuadreCaja:
    def test_obtener_cuadre_solo_permiso_cuadre_sin_consulta_control(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(
            bodega, view=False, cuadre_caja=True, abrir=False, cerrar=False
        )
        PosControlDiario.objects.create(
            fecha=date(2025, 10, 1),
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        out = PosControlDiarioService.obtener_cuadre_caja_dia_abierto(user)
        assert out["fecha"] == "2025-10-01"
        assert out["bodega_id"] == bodega.id

    def test_listar_con_solo_permiso_cuadre_sin_consulta_entonces_condia_001(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(
            bodega, view=False, cuadre_caja=True, abrir=False, cerrar=False
        )
        PosControlDiario.objects.create(
            fecha=date(2025, 10, 2),
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        with pytest.raises(PosControlDiarioPermissionError) as exc:
            PosControlDiarioService.listar_por_fecha(user, "2025-10-02")
        assert exc.value.detail["errors"][0]["code"] == "CONDIA_001"

    def test_cuadre_calcula_base_final_solo_con_efectivo_configurado(self):
        fecha_d = date(2025, 10, 3)
        bodega = BodegaFactory(prefijo="A")
        user = _user_with_bodega_y_perms(
            bodega, view=False, cuadre_caja=True, abrir=False, cerrar=False
        )
        PosControlDiario.objects.create(
            fecha=fecha_d,
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("100"),
        )

        forma_efectivo = FormaDePagoFactory(es_efectivo=True, descripcion="Efectivo")
        forma_tarjeta = FormaDePagoFactory(es_efectivo=False, descripcion="Tarjeta")
        ConfiguracionGeneralFactory(
            configuracion="pago_doc_forma_pago_efectivo",
            valor_numero=forma_efectivo.id,
            valor_texto=None,
        )

        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        mesa = _mesa_para_bodega(bodega)

        doc_fv_ef = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            prefijo=bodega.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            mesa=mesa,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        doc_fv_tar = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            prefijo=bodega.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            mesa=mesa,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        doc_nc_ef = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            prefijo=bodega.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            factura_origen=doc_fv_ef,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        _item_en_bodega(doc_fv_ef, bodega)
        _item_en_bodega(doc_fv_tar, bodega)
        _item_en_bodega(doc_nc_ef, bodega)

        DocumentoPagoFactory(
            documento=doc_fv_ef,
            forma_pago=forma_efectivo,
            valor_pago=Decimal("80"),
        )
        DocumentoPagoFactory(
            documento=doc_fv_tar,
            forma_pago=forma_tarjeta,
            valor_pago=Decimal("200"),
        )
        DocumentoPagoFactory(
            documento=doc_nc_ef,
            forma_pago=forma_efectivo,
            valor_pago=Decimal("20"),
        )
        PosReciboIngresoFactory(
            bodega=bodega,
            fecha=fecha_d,
            forma_de_pago=forma_efectivo,
            valor=Decimal("10"),
        )
        PosReciboEgresoFactory(
            bodega=bodega,
            fecha=fecha_d,
            forma_de_pago=forma_efectivo,
            valor=Decimal("5"),
        )

        out = PosControlDiarioService.obtener_cuadre_caja_dia_abierto(user)

        assert Decimal(str(out["totales_cuadre"]["base_final"])) == Decimal("165")
        assert Decimal(str(out["totales_cuadre"]["total_cierre_neto"])) == Decimal(
            "265"
        )

    def test_cuadre_base_final_excluye_forma_contado_sin_es_efectivo(self):
        fecha_d = date(2025, 10, 5)
        bodega = BodegaFactory(prefijo="A")
        user = _user_with_bodega_y_perms(
            bodega, view=False, cuadre_caja=True, abrir=False, cerrar=False
        )
        PosControlDiario.objects.create(
            fecha=fecha_d,
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("100"),
        )

        forma_efectivo = FormaDePagoFactory(es_efectivo=True, descripcion="Efectivo")
        forma_contado = FormaDePagoFactory(
            es_efectivo=False,
            descripcion="Transferencia contado",
            metodo_pago_dian=ValoresMetodoDePagoDian.CONTADO,
        )
        ConfiguracionGeneralFactory(
            configuracion="pago_doc_forma_pago_efectivo",
            valor_numero=forma_contado.id,
            valor_texto=None,
        )

        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        mesa = _mesa_para_bodega(bodega)
        doc_fv = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            prefijo=bodega.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            mesa=mesa,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        _item_en_bodega(doc_fv, bodega)
        DocumentoPagoFactory(
            documento=doc_fv,
            forma_pago=forma_efectivo,
            valor_pago=Decimal("50"),
        )
        DocumentoPagoFactory(
            documento=doc_fv,
            forma_pago=forma_contado,
            valor_pago=Decimal("300"),
        )

        out = PosControlDiarioService.obtener_cuadre_caja_dia_abierto(user)

        assert Decimal(str(out["totales_cuadre"]["base_final"])) == Decimal("150")
        assert Decimal(str(out["totales_cuadre"]["efectivo_facturacion"])) == Decimal(
            "50"
        )

    def test_cuadre_totales_informativos_propina_domicilio_flete_bolsas(self):
        fecha_d = date(2025, 10, 7)
        bodega = BodegaFactory(prefijo="A")
        user = _user_with_bodega_y_perms(
            bodega, view=False, cuadre_caja=True, abrir=False, cerrar=False
        )
        PosControlDiario.objects.create(
            fecha=fecha_d,
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )

        forma_efectivo = FormaDePagoFactory(es_efectivo=True, descripcion="Efectivo")
        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        mesa = _mesa_para_bodega(bodega)

        doc_fv = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            prefijo=bodega.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            mesa=mesa,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            domicilio_activo=True,
            domicilio_monto=Decimal("3500"),
            valor_flete=Decimal("2000"),
            cantidad_de_bolsas=2,
            valor_total_bolsas=Decimal("400"),
        )
        _item_en_bodega(doc_fv, bodega)
        DocumentoPagoFactory(
            documento=doc_fv,
            forma_pago=forma_efectivo,
            valor_pago=Decimal("50000"),
            valor_propina=Decimal("1500"),
        )

        out = PosControlDiarioService.obtener_cuadre_caja_dia_abierto(user)
        info = out["totales_informativos"]

        assert Decimal(str(info["propina"]["total"])) == Decimal("1500")
        assert Decimal(str(info["domicilio"]["total"])) == Decimal("3500")
        assert Decimal(str(info["flete"]["total"])) == Decimal("2000")
        assert int(info["bolsas"]["cantidad"]) == 2
        assert Decimal(str(info["bolsas"]["total"])) == Decimal("400")

    def test_cerrar_dia_guarda_conteo_efectivo(self):
        fecha_d = date(2025, 10, 6)
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(
            bodega, view=False, cuadre_caja=False, abrir=False, cerrar=True
        )
        PeriodoFactory(anio=2025, mes=10, estado=EstadoPeriodoChoices.ABIERTO)
        PosControlDiario.objects.create(
            fecha=fecha_d,
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )

        out = PosControlDiarioService.cerrar_dia(
            user,
            {
                "fecha": fecha_d.isoformat(),
                "conteo_efectivo": {
                    "total": "1284000",
                    "denominaciones": [
                        {"valor": 100000, "cantidad": 10, "label": "$100.000"},
                        {"valor": 50000, "cantidad": 4, "label": "$50.000"},
                        {"valor": 10000, "cantidad": 84, "label": "$10.000"},
                    ],
                },
            },
        )

        control = PosControlDiario.objects.get(pk=out["id"])
        assert control.efectivo_contado == Decimal("1284000")
        assert len(control.conteo_denominaciones or []) == 3
        assert control.conteo_denominaciones[0]["cantidad"] == 10

    def test_cuadre_incluye_nc_sin_fecha_cierre_usando_fecha_documento(self):
        fecha_d = date(2025, 10, 4)
        bodega = BodegaFactory(prefijo="B")
        user = _user_with_bodega_y_perms(
            bodega, view=False, cuadre_caja=True, abrir=False, cerrar=False
        )
        PosControlDiario.objects.create(
            fecha=fecha_d,
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )

        forma = FormaDePagoFactory()
        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        mesa = _mesa_para_bodega(bodega)

        doc_fv = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            prefijo=bodega.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            mesa=mesa,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        doc_nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            prefijo=bodega.prefijo,
            fecha=fecha_d,
            fecha_cierre=None,
            factura_origen=doc_fv,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        _item_en_bodega(doc_fv, bodega)
        _item_en_bodega(doc_nc, bodega)

        DocumentoPagoFactory(
            documento=doc_fv,
            forma_pago=forma,
            valor_pago=Decimal("100"),
        )
        DocumentoPagoFactory(
            documento=doc_nc,
            forma_pago=forma,
            valor_pago=Decimal("25"),
        )

        out = PosControlDiarioService.obtener_cuadre_caja_dia_abierto(user)

        assert Decimal(str(out["totales_cuadre"]["total_facturacion"])) == Decimal(
            "100"
        )
        assert Decimal(str(out["totales_cuadre"]["total_notas_credito"])) == Decimal(
            "25"
        )
        assert Decimal(str(out["totales_cuadre"]["total_cierre_neto"])) == Decimal("75")

    def test_cuadre_incluye_todos_los_tipos_fv_activos_sin_pos_tipo_documento(self):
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
        tipo_fv_config = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        tipo_fv_otro = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        ConfiguracionGeneralFactory(
            configuracion="pos_tipo_documento",
            valor_numero=tipo_fv_config.id,
            valor_texto=None,
        )
        mesa = _mesa_para_bodega(bodega)
        doc_config = DocumentoFactory(
            tipo_de_documento=tipo_fv_config,
            prefijo=bodega.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            mesa=mesa,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        doc_otro = DocumentoFactory(
            tipo_de_documento=tipo_fv_otro,
            prefijo=bodega.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            mesa=mesa,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        _item_en_bodega(doc_config, bodega)
        _item_en_bodega(doc_otro, bodega)

        out = PosControlDiarioService.obtener_cuadre_caja_dia_abierto(user)

        assert {d["id"] for d in out["documentos"]} == {doc_config.id, doc_otro.id}

    def test_cuadre_lista_solo_fv_pos_y_nc_pagada_con_origen_pos(self):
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

        tipo_fv_pos = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        tipo_fv_otro = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        ConfiguracionGeneralFactory(
            configuracion="pos_tipo_documento",
            valor_numero=tipo_fv_pos.id,
            valor_texto=None,
        )
        mesa = _mesa_para_bodega(bodega)

        doc_fv = DocumentoFactory(
            tipo_de_documento=tipo_fv_pos,
            prefijo=bodega.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            mesa=mesa,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        doc_nc_pagada = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            prefijo=bodega.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            factura_origen=doc_fv,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        DocumentoFactory(
            tipo_de_documento=tipo_nc,
            prefijo=bodega.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            factura_origen=doc_fv,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
        )
        doc_fv_facturacion = DocumentoFactory(
            tipo_de_documento=tipo_fv_otro,
            prefijo=bodega.prefijo,
            fecha=date(2025, 10, 7),
            fecha_cierre=fecha_d,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        _item_en_bodega(doc_fv, bodega)
        _item_en_bodega(doc_nc_pagada, bodega)
        _item_en_bodega(doc_fv_facturacion, bodega)

        out = PosControlDiarioService.obtener_cuadre_caja_dia_abierto(user)

        assert out["resumen"]["total_documentos"] == 3
        docs = out["documentos"]
        doc_nc_sin_pagar = Documento.objects.get(
            tipo_de_documento=tipo_nc,
            factura_origen=doc_fv,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
        )
        assert len(docs) == 3
        assert {d["id"] for d in docs} == {
            doc_fv.id,
            doc_nc_pagada.id,
            doc_nc_sin_pagar.id,
        }
        nc_row = next(d for d in docs if d["id"] == doc_nc_pagada.id)
        assert nc_row["tipo_documento_label"] == "Nota crédito"

    def test_cuadre_incluye_nc_si_unico_con_origen_pos(self):
        """
        NCV/NDV maestros usan cab_req_forma_pago SI_UNICO, no SI_MULTIPLE.
        """
        fecha_d = date(2025, 10, 5)
        bodega = BodegaFactory(prefijo="E")
        user = _user_with_bodega_y_perms(
            bodega, view=False, cuadre_caja=True, abrir=False, cerrar=False
        )
        PosControlDiario.objects.create(
            fecha=fecha_d,
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        tipo_fv_pos = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        tipo_nc_si_unico = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        tipo_nd_si_unico = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        ConfiguracionGeneralFactory(
            configuracion="pos_tipo_documento",
            valor_numero=tipo_fv_pos.id,
            valor_texto=None,
        )
        mesa = _mesa_para_bodega(bodega)
        doc_fv = DocumentoFactory(
            tipo_de_documento=tipo_fv_pos,
            prefijo=bodega.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            mesa=mesa,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        doc_nc = DocumentoFactory(
            tipo_de_documento=tipo_nc_si_unico,
            prefijo=bodega.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            factura_origen=doc_fv,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        doc_nd = DocumentoFactory(
            tipo_de_documento=tipo_nd_si_unico,
            prefijo=bodega.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            factura_origen=doc_fv,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        _item_en_bodega(doc_fv, bodega)
        _item_en_bodega(doc_nc, bodega)
        _item_en_bodega(doc_nd, bodega)

        out = PosControlDiarioService.obtener_cuadre_caja_dia_abierto(user)

        assert {d["id"] for d in out["documentos"]} == {
            doc_fv.id,
            doc_nc.id,
            doc_nd.id,
        }
        labels = {d["tipo_documento_label"] for d in out["documentos"]}
        assert labels == {"Factura", "Nota crédito", "Nota débito"}

    def test_cuadre_incluye_nc_con_prefijo_resolucion_distinto_a_caja(self):
        """
        NCV/NDV no usan el prefijo de bodega POS (01); filtro fecha no debe exigirlo.
        """
        fecha_d = date(2025, 10, 8)
        bodega = BodegaFactory(prefijo="01")
        user = _user_with_bodega_y_perms(
            bodega, view=False, cuadre_caja=True, abrir=False, cerrar=False
        )
        PosControlDiario.objects.create(
            fecha=fecha_d,
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        tipo_fv_pos = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        ConfiguracionGeneralFactory(
            configuracion="pos_tipo_documento",
            valor_numero=tipo_fv_pos.id,
            valor_texto=None,
        )
        mesa = _mesa_para_bodega(bodega)
        forma = FormaDePagoFactory()

        doc_fv = DocumentoFactory(
            tipo_de_documento=tipo_fv_pos,
            prefijo="01",
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            mesa=mesa,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        doc_nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            prefijo="NC",
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            factura_origen=doc_fv,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        _item_en_bodega(doc_fv, bodega)
        _item_en_bodega(doc_nc, bodega)
        DocumentoPagoFactory(
            documento=doc_fv,
            forma_pago=forma,
            valor_pago=Decimal("100"),
        )
        DocumentoPagoFactory(
            documento=doc_nc,
            forma_pago=forma,
            valor_pago=Decimal("30"),
        )

        out = PosControlDiarioService.obtener_cuadre_caja_dia_abierto(user)

        assert {d["id"] for d in out["documentos"]} == {doc_fv.id, doc_nc.id}
        assert Decimal(str(out["totales_cuadre"]["total_notas_credito"])) == Decimal(
            "30"
        )

    def test_cuadre_lista_nc_emitida_despues_si_fv_origen_es_del_dia(self):
        fecha_cuadre = date(2025, 10, 9)
        fecha_nc = date(2025, 10, 15)
        bodega = BodegaFactory(prefijo="01")
        user = _user_with_bodega_y_perms(
            bodega, view=False, cuadre_caja=True, abrir=False, cerrar=False
        )
        PosControlDiario.objects.create(
            fecha=fecha_cuadre,
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        tipo_fv_pos = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        ConfiguracionGeneralFactory(
            configuracion="pos_tipo_documento",
            valor_numero=tipo_fv_pos.id,
            valor_texto=None,
        )
        mesa = _mesa_para_bodega(bodega)
        doc_fv = DocumentoFactory(
            tipo_de_documento=tipo_fv_pos,
            prefijo="01",
            fecha=fecha_cuadre,
            fecha_cierre=fecha_cuadre,
            mesa=mesa,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        doc_nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            prefijo="NC",
            fecha=fecha_nc,
            fecha_cierre=fecha_nc,
            factura_origen=doc_fv,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
        )
        _item_en_bodega(doc_fv, bodega)

        out = PosControlDiarioService.obtener_cuadre_caja_dia_abierto(user)

        assert doc_nc.id in {d["id"] for d in out["documentos"]}
        assert Decimal(str(out["totales_cuadre"]["total_notas_credito"])) == Decimal(
            "0"
        )

    def test_cuadre_excluye_fv_facturacion_misma_bodega_fecha_distinta_a_cierre(self):
        fecha_d = date(2025, 10, 6)
        bodega = BodegaFactory(prefijo="D")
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
        doc_pos = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            prefijo=bodega.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            mesa=mesa,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        doc_facturacion = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            prefijo=bodega.prefijo,
            fecha=date(2025, 10, 10),
            fecha_cierre=fecha_d,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
        )
        _item_en_bodega(doc_pos, bodega)
        _item_en_bodega(doc_facturacion, bodega)

        out = PosControlDiarioService.obtener_cuadre_caja_dia_abierto(user)

        assert out["resumen"]["total_documentos"] == 1
        assert out["resumen"]["total_sin_pagar"] == 0
        assert [d["id"] for d in out["documentos"]] == [doc_pos.id]
        doc_row = out["documentos"][0]
        assert doc_row["tot_gran_total"] == float(doc_pos.tot_gran_total)
        assert doc_row["tot_gran_total_fmt"]


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosControlDiarioCierre:
    def test_cuando_cierra_sin_permiso_entonces_condia_001(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, view=True, abrir=True)
        PeriodoFactory(anio=2025, mes=9, estado=EstadoPeriodoChoices.ABIERTO)
        PosControlDiario.objects.create(
            fecha=date(2025, 9, 5),
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        with pytest.raises(PosControlDiarioPermissionError) as exc:
            PosControlDiarioService.cerrar_dia(user, {"fecha": "2025-09-05"})
        assert exc.value.detail["errors"][0]["code"] == "CONDIA_001"
        assert "cerrar" in exc.value.detail.get("message", "").lower()

    def test_cuando_cierra_dia_valido_entonces_ok(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, view=True, cerrar=True)
        PeriodoFactory(anio=2025, mes=9, estado=EstadoPeriodoChoices.ABIERTO)
        PosControlDiario.objects.create(
            fecha=date(2025, 9, 8),
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        out = PosControlDiarioService.cerrar_dia(user, {"fecha": "2025-09-08"})
        assert out["esta_aperturado"] is False
        assert out["fecha_hora_cerrado"] is not None
        ctrl = PosControlDiario.objects.get(fecha=date(2025, 9, 8), bodega=bodega)
        assert ctrl.esta_aperturado is False

    def test_cuando_cierra_sin_fecha_entonces_condia_006(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, cerrar=True)
        with pytest.raises(PosControlDiarioDatosError) as exc:
            PosControlDiarioService.cerrar_dia(user, {})
        assert exc.value.detail["errors"][0]["code"] == "CONDIA_006"
        assert "cerrar" in exc.value.detail["errors"][0]["message"].lower()

    def test_cuando_cierra_dia_ya_cerrado_entonces_condia_007(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, cerrar=True)
        PeriodoFactory(anio=2025, mes=9, estado=EstadoPeriodoChoices.ABIERTO)
        PosControlDiario.objects.create(
            fecha=date(2025, 9, 9),
            bodega=bodega,
            esta_aperturado=False,
            base_inicial=Decimal("0"),
        )
        with pytest.raises(PosControlDiarioDiaCerradoError) as exc:
            PosControlDiarioService.cerrar_dia(user, {"fecha": "2025-09-09"})
        assert exc.value.detail["errors"][0]["code"] == "CONDIA_007"

    def test_cuando_cierra_periodo_cerrado_entonces_per_007(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, cerrar=True)
        PeriodoFactory(anio=2025, mes=10, estado=EstadoPeriodoChoices.CERRADO)
        PosControlDiario.objects.create(
            fecha=date(2025, 10, 3),
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        with pytest.raises(PeriodoClosedError) as exc:
            PosControlDiarioService.cerrar_dia(user, {"fecha": "2025-10-03"})
        assert exc.value.detail["errors"][0]["code"] == "PER_007"

    def test_cuando_cierra_con_documentos_sin_pagar_no_bloquea_cierre_actual(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, cerrar=True)
        PeriodoFactory(anio=2025, mes=11, estado=EstadoPeriodoChoices.ABIERTO)
        PosControlDiario.objects.create(
            fecha=date(2025, 11, 2),
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        tipo = TipoDocumentoFactory(
            naturaleza=NaturalezaChoices.SALIDA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            es_documento_electronico=False,
        )
        DocumentoFactory(
            tipo_de_documento=tipo,
            prefijo=bodega.prefijo,
            fecha=date(2025, 11, 2),
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
        )
        out = PosControlDiarioService.cerrar_dia(user, {"fecha": "2025-11-02"})
        assert out["esta_aperturado"] is False

    def test_cuando_nc_sin_pagar_no_bloquea_cierre(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, cerrar=True)
        PeriodoFactory(anio=2025, mes=11, estado=EstadoPeriodoChoices.ABIERTO)
        fecha_d = date(2025, 11, 10)
        PosControlDiario.objects.create(
            fecha=fecha_d,
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
            es_documento_electronico=False,
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
            es_documento_electronico=False,
        )
        mesa = _mesa_para_bodega(bodega)
        doc_fv = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            prefijo=bodega.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            mesa=mesa,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        doc_nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            prefijo=bodega.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            factura_origen=doc_fv,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
        )
        _item_en_bodega(doc_fv, bodega)
        _item_en_bodega(doc_nc, bodega)
        out = PosControlDiarioService.cerrar_dia(user, {"fecha": "2025-11-10"})
        assert out["esta_aperturado"] is False

    def test_cuando_fv_facturacion_fecha_distinta_a_cierre_no_bloquea_cierre(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, cerrar=True)
        PeriodoFactory(anio=2025, mes=11, estado=EstadoPeriodoChoices.ABIERTO)
        fecha_d = date(2025, 11, 11)
        PosControlDiario.objects.create(
            fecha=fecha_d,
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            naturaleza=NaturalezaChoices.SALIDA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
            es_documento_electronico=False,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            prefijo=bodega.prefijo,
            fecha=date(2025, 11, 15),
            fecha_cierre=fecha_d,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
        )
        _item_en_bodega(doc, bodega)
        out = PosControlDiarioService.cerrar_dia(user, {"fecha": "2025-11-11"})
        assert out["esta_aperturado"] is False

    def test_cuando_cierra_con_sin_pagar_multiple_entonces_bloquea(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, cerrar=True)
        PeriodoFactory(anio=2025, mes=11, estado=EstadoPeriodoChoices.ABIERTO)
        PosControlDiario.objects.create(
            fecha=date(2025, 11, 3),
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            naturaleza=NaturalezaChoices.SALIDA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
            es_documento_electronico=False,
        )
        mesa = _mesa_para_bodega(bodega)
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            prefijo=bodega.prefijo,
            fecha=date(2025, 11, 3),
            fecha_cierre=date(2025, 11, 3),
            mesa=mesa,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
        )
        _item_en_bodega(doc, bodega)
        with pytest.raises(PosControlDiarioCierreBloqueadoError) as exc:
            PosControlDiarioService.cerrar_dia(user, {"fecha": "2025-11-03"})
        errores = exc.value.detail["errors"]
        assert errores[0]["code"] == "DOCINV_011"
        resumen = errores[0]["documentos"][0]
        assert resumen["es_pos"] is True
        assert resumen["mesa_id"] == mesa.id
        assert resumen["tipo_de_documento_id"] == tipo.id
        assert resumen["id"] == doc.id

    def test_fv_sin_mesa_o_fecha_distinta_marca_es_pos_false(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, cerrar=True)
        ConfiguracionGeneralFactory(
            configuracion="usa_proceso_diario",
            valor_booleano=True,
        )
        PeriodoFactory(anio=2025, mes=11, estado=EstadoPeriodoChoices.ABIERTO)
        fecha_d = date(2025, 11, 5)
        PosControlDiario.objects.create(
            fecha=fecha_d,
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
            es_documento_electronico=False,
        )
        mesa = _mesa_para_bodega(bodega)
        doc_facturacion = DocumentoFactory(
            tipo_de_documento=tipo,
            prefijo=bodega.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
        )
        doc_fecha_distinta = DocumentoFactory(
            tipo_de_documento=tipo,
            prefijo=bodega.prefijo,
            fecha=date(2025, 11, 6),
            fecha_cierre=fecha_d,
            mesa=mesa,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
        )
        _item_en_bodega(doc_facturacion, bodega)
        _item_en_bodega(doc_fecha_distinta, bodega)
        with pytest.raises(PosControlDiarioCierreBloqueadoError) as exc:
            PosControlDiarioService.cerrar_dia(user, {"fecha": "2025-11-05"})
        docs = exc.value.detail["errors"][0]["documentos"]
        por_id = {item["id"]: item for item in docs}
        assert por_id[doc_facturacion.id]["es_pos"] is False
        assert por_id[doc_fecha_distinta.id]["es_pos"] is False
        assert por_id[doc_facturacion.id]["tipo_de_documento_id"] == tipo.id

    def test_cuando_sin_pagar_sin_fecha_cierre_usa_fecha_documento_entonces_bloquea(
        self,
    ):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, cerrar=True)
        PeriodoFactory(anio=2025, mes=11, estado=EstadoPeriodoChoices.ABIERTO)
        fecha_d = date(2025, 11, 4)
        PosControlDiario.objects.create(
            fecha=fecha_d,
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
            es_documento_electronico=False,
        )
        mesa = _mesa_para_bodega(bodega)
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            prefijo=bodega.prefijo,
            fecha=fecha_d,
            fecha_cierre=None,
            mesa=mesa,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
        )
        _item_en_bodega(doc, bodega)
        with pytest.raises(PosControlDiarioCierreBloqueadoError) as exc:
            PosControlDiarioService.validar_cierre_dia(user, {"fecha": "2025-11-04"})
        assert exc.value.detail["errors"][0]["code"] == "DOCINV_011"

    def test_cuando_cierra_con_electronico_no_enviado_no_bloquea_cierre_actual(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, cerrar=True)
        PeriodoFactory(anio=2025, mes=11, estado=EstadoPeriodoChoices.ABIERTO)
        PosControlDiario.objects.create(
            fecha=date(2025, 11, 12),
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        tipo = TipoDocumentoFactory(
            naturaleza=NaturalezaChoices.SALIDA,
            cab_req_forma_pago=CabReqFormaPagoChoices.NO,
            es_documento_electronico=True,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            prefijo=bodega.prefijo,
            fecha=date(2025, 11, 12),
            fecha_cierre=date(2025, 11, 12),
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        DocumentoElectronico.objects.create(
            documento=doc,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
        )
        with patch(
            "ewoa.pos.services.control_diario_services._programar_reenvio_dian_al_cerrar",
            return_value=1,
        ) as mock_reenvio:
            out = PosControlDiarioService.cerrar_dia(user, {"fecha": "2025-11-12"})
        assert out["esta_aperturado"] is False
        assert out["reenvio_dian_programado"] == 1
        assert any(a["code"] == "DOCINV_051" for a in out.get("avisos") or [])
        mock_reenvio.assert_called_once()

    def test_validar_cierre_con_dian_pendiente_devuelve_aviso_sin_bloquear(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, cerrar=True)
        PeriodoFactory(anio=2025, mes=11, estado=EstadoPeriodoChoices.ABIERTO)
        PosControlDiario.objects.create(
            fecha=date(2025, 11, 13),
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        tipo = TipoDocumentoFactory(
            naturaleza=NaturalezaChoices.SALIDA,
            cab_req_forma_pago=CabReqFormaPagoChoices.NO,
            es_documento_electronico=True,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            prefijo=bodega.prefijo,
            fecha=date(2025, 11, 13),
            fecha_cierre=date(2025, 11, 13),
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        DocumentoElectronico.objects.create(
            documento=doc,
            estado_envio=EstadoEnvioChoices.ERROR,
        )
        out = PosControlDiarioService.validar_cierre_dia(user, {"fecha": "2025-11-13"})
        assert out["valido"] is True
        assert out["avisos"][0]["code"] == "DOCINV_051"

    def test_reenvio_dian_background_falla_envia_correo_sin_lanzar(self):
        from ewoa.pos.services import control_diario_services as svc

        with (
            patch(
                "ewoa.inventory.services.reenvio_facturacion_electronica_service."
                "ejecutar_envio_facturacion_electronica",
                side_effect=RuntimeError("faclatam down"),
            ),
            patch(
                "ewoa.common.utils.enviar_correo.EnvioCorreo.enviar_correo_servidor_oceanic"
            ) as mock_mail,
            patch(
                "ewoa.core.services.company_db_resolver.CompanyDbResolver.resolve_company_db",
                return_value="default",
            ),
            patch.object(
                svc,
                "_razon_social_empresa",
                return_value="Empresa Demo SAS",
            ),
        ):
            svc._ejecutar_reenvio_dian_cierre_background(
                empresa_id=1,
                db_name="default",
                fecha_d=date(2025, 11, 14),
                prefijo="01",
                documento_ids=[999999],
            )
        mock_mail.assert_called_once()
        kwargs = mock_mail.call_args.kwargs
        assert kwargs["correos"] == [svc.EMAIL_ALERTA_REENVIO_DIAN_CIERRE]
        assert "Empresa Demo SAS" in kwargs["asunto"]
        assert "14/11/2025" in kwargs["asunto"]
        assert "Empresa Demo SAS" in kwargs["mensaje"]
        assert "14/11/2025" in kwargs["mensaje"]
        assert "Documentos no enviados" in kwargs["mensaje"]
        assert "faclatam down" in kwargs["mensaje"]


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosControlDiarioReapertura:
    def test_cuando_reapertura_sin_permiso_entonces_condia_001(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, view=True, cerrar=True)
        PeriodoFactory(anio=2025, mes=12, estado=EstadoPeriodoChoices.ABIERTO)
        PosControlDiario.objects.create(
            fecha=date(2025, 12, 5),
            bodega=bodega,
            esta_aperturado=False,
            base_inicial=Decimal("0"),
        )
        with pytest.raises(PosControlDiarioPermissionError) as exc:
            PosControlDiarioService.reaperturar_dia(user, {"fecha": "2025-12-05"})
        assert exc.value.detail["errors"][0]["code"] == "CONDIA_001"

    def test_cuando_reapertura_valida_entonces_reabre(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, view=True, reaperturar=True)
        PeriodoFactory(anio=2025, mes=12, estado=EstadoPeriodoChoices.ABIERTO)
        PosControlDiario.objects.create(
            fecha=date(2025, 12, 8),
            bodega=bodega,
            esta_aperturado=False,
            base_inicial=Decimal("0"),
        )
        out = PosControlDiarioService.reaperturar_dia(user, {"fecha": "2025-12-08"})
        assert out["esta_aperturado"] is True
        ctrl = PosControlDiario.objects.get(fecha=date(2025, 12, 8), bodega=bodega)
        assert ctrl.esta_aperturado is True

    def test_cuando_reapertura_sin_fecha_entonces_condia_006(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, reaperturar=True)
        with pytest.raises(PosControlDiarioDatosError) as exc:
            PosControlDiarioService.reaperturar_dia(user, {})
        assert exc.value.detail["errors"][0]["code"] == "CONDIA_006"
        assert "abrir" in exc.value.detail["errors"][0]["message"].lower()

    def test_cuando_reapertura_dia_ya_abierto_entonces_condia_008(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, reaperturar=True)
        PeriodoFactory(anio=2025, mes=12, estado=EstadoPeriodoChoices.ABIERTO)
        PosControlDiario.objects.create(
            fecha=date(2025, 12, 9),
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        with pytest.raises(PosControlDiarioReaperturaYaAperturadoError) as exc:
            PosControlDiarioService.reaperturar_dia(user, {"fecha": "2025-12-09"})
        assert exc.value.detail["errors"][0]["code"] == "CONDIA_008"

    def test_cuando_reapertura_no_es_ultimo_dia_registrado_entonces_condia_006(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, reaperturar=True)
        PeriodoFactory(anio=2025, mes=12, estado=EstadoPeriodoChoices.ABIERTO)
        PosControlDiario.objects.create(
            fecha=date(2025, 12, 10),
            bodega=bodega,
            esta_aperturado=False,
            base_inicial=Decimal("0"),
        )
        PosControlDiario.objects.create(
            fecha=date(2025, 12, 11),
            bodega=bodega,
            esta_aperturado=False,
            base_inicial=Decimal("0"),
        )
        with pytest.raises(PosControlDiarioDatosError) as exc:
            PosControlDiarioService.reaperturar_dia(user, {"fecha": "2025-12-10"})
        assert exc.value.detail["errors"][0]["code"] == "CONDIA_006"
        assert "último" in exc.value.detail["errors"][0]["message"].lower()

    def test_cuando_reapertura_hay_dia_posterior_aperturado_entonces_condia_006(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, reaperturar=True)
        PeriodoFactory(anio=2025, mes=12, estado=EstadoPeriodoChoices.ABIERTO)
        PosControlDiario.objects.create(
            fecha=date(2025, 12, 14),
            bodega=bodega,
            esta_aperturado=False,
            base_inicial=Decimal("0"),
        )
        PosControlDiario.objects.create(
            fecha=date(2025, 12, 15),
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        with pytest.raises(PosControlDiarioDatosError) as exc:
            PosControlDiarioService.reaperturar_dia(user, {"fecha": "2025-12-14"})
        assert exc.value.detail["errors"][0]["code"] == "CONDIA_006"

    def test_cuando_reapertura_periodo_cerrado_entonces_per_007(self):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, reaperturar=True)
        PeriodoFactory(anio=2025, mes=12, estado=EstadoPeriodoChoices.CERRADO)
        PosControlDiario.objects.create(
            fecha=date(2025, 12, 3),
            bodega=bodega,
            esta_aperturado=False,
            base_inicial=Decimal("0"),
        )
        with pytest.raises(PeriodoClosedError) as exc:
            PosControlDiarioService.reaperturar_dia(user, {"fecha": "2025-12-03"})
        assert exc.value.detail["errors"][0]["code"] == "PER_007"

    @patch(
        "ewoa.pos.services.control_diario_services.timezone.localdate",
        return_value=date(2025, 12, 18),
    )
    def test_cuando_reapertura_fecha_futura_permitida_en_regla_actual(self, _mock):
        bodega = BodegaFactory()
        user = _user_with_bodega_y_perms(bodega, reaperturar=True)
        PeriodoFactory(anio=2025, mes=12, estado=EstadoPeriodoChoices.ABIERTO)
        PosControlDiario.objects.create(
            fecha=date(2025, 12, 20),
            bodega=bodega,
            esta_aperturado=False,
            base_inicial=Decimal("0"),
        )
        out = PosControlDiarioService.reaperturar_dia(user, {"fecha": "2025-12-20"})
        assert out["esta_aperturado"] is True
