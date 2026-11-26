"""Tests — parametrización asiento depreciación + CC estricto."""

from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.errors.errores_depreciacion import (
    DepreciacionCentroCostoRequeridoError,
    DepreciacionConfigVigenteError,
    DepreciacionSinCompraError,
)
from ewoa.contabilidad.errors.errores_parametrizacion_asiento_depreciacion import (
    ParamAsientoDepAsientoDescuadradoError,
)
from ewoa.contabilidad.models.activo_fijo import ActivoFijo
from ewoa.contabilidad.models.activo_fijo_depreciacion import ActivoFijoDepreciacion
from ewoa.contabilidad.models.activo_fijo_documento import ActivoFijoDocumento
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_item import DocumentoCtItem
from ewoa.contabilidad.models.parametrizacion_asiento_depreciacion import (
    ParametrizacionAsientoDepreciacion,
)
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.models.tipo_comprobante import ClaseDocumentoComprobanteChoices
from ewoa.contabilidad.services.depreciacion_contabilizar_service import (
    DepreciacionContabilizarService,
)
from ewoa.contabilidad.services.depreciacion_service import (
    ActivoFijoDepreciacionService,
    DepreciacionPeriodoService,
)
from ewoa.contabilidad.services.parametrizacion_asiento_depreciacion_service import (
    ParametrizacionAsientoDepreciacionService,
)
from ewoa.contabilidad.tests.factories import (
    ActivoFijoDepreciacionFactory,
    PlanDeCuentasFactory,
    ReglaDepreciacionActivoFijoFactory,
    TipoComprobanteConsecutivoFactory,
    TipoComprobanteFactory,
)
from ewoa.core.tests.factories import CentroDeCostoFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    TipoDocumentoFactory,
)

User = get_user_model()
pytestmark = pytest.mark.django_db


def _user_con_perms(*codenames):
    suffix = User.objects.count() + 1
    user = User.objects.create_user(
        username=f"u_param_dep_{suffix}",
        email=f"u_param_{suffix}@test.com",
        password="test",
    )
    cts = ContentType.objects.filter(
        app_label="contabilidad",
        model__in=[
            "parametrizacionasientodepreciacion",
            "activofijodepreciacion",
            "documentoct",
            "documentoctitem",
        ],
    )
    perms = Permission.objects.filter(codename__in=codenames, content_type__in=cts)
    user.user_permissions.set(perms)
    user.is_staff = True
    user.save()
    return user


def test_parametrizacion_rechaza_asiento_descuadrado():
    user = _user_con_perms(
        "add_parametrizacionasientodepreciacion",
        "view_parametrizacionasientodepreciacion",
    )
    c1 = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE)
    c2 = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE)
    with pytest.raises(ParamAsientoDepAsientoDescuadradoError):
        ParametrizacionAsientoDepreciacionService.adicionar(
            user,
            {
                "nombre": "Descuadrado",
                "lineas": [
                    {
                        "orden": 1,
                        "cuenta_contable": c1.id,
                        "naturaleza": "D",
                        "tipo_valor": "PORCENTAJE",
                        "porcentaje": "60",
                    },
                    {
                        "orden": 2,
                        "cuenta_contable": c2.id,
                        "naturaleza": "C",
                        "tipo_valor": "PORCENTAJE",
                        "porcentaje": "40",
                    },
                ],
            },
        )


def test_parametrizacion_global_ok_y_contabiliza_con_lineas():
    user = _user_con_perms(
        "add_parametrizacionasientodepreciacion",
        "view_parametrizacionasientodepreciacion",
        "depreciacionperiodo_generate",
        "depreciacionperiodo_account",
        "add_documentoct",
        "change_documentoct",
        "add_documentoctitem",
    )
    c_gasto = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE)
    c_acum = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE)
    ParametrizacionAsientoDepreciacionService.adicionar(
        user,
        {
            "nombre": "Estándar global",
            "lineas": [
                {
                    "orden": 1,
                    "cuenta_contable": c_gasto.id,
                    "naturaleza": "D",
                    "tipo_valor": "CUOTA",
                },
                {
                    "orden": 2,
                    "cuenta_contable": c_acum.id,
                    "naturaleza": "C",
                    "tipo_valor": "CUOTA",
                },
            ],
        },
    )
    assert ParametrizacionAsientoDepreciacion.objects.filter(activo=True).count() == 1

    PeriodoFactory(anio=2025, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(prefijo="DP2")
    tipo = TipoComprobanteFactory(
        codigo="DP",
        activo=True,
        clase_documento=ClaseDocumentoComprobanteChoices.DEPRECIACION,
    )
    TipoComprobanteConsecutivoFactory(
        tipo_comprobante=tipo, bodega=bodega, consecutivo=1
    )
    activo = ActivoFijoDepreciacionFactory(
        valor_inicial=Decimal("120000"),
        valor_residual=Decimal("0"),
        vida_util_meses=12,
        valor_libros=Decimal("120000"),
        cuenta_gasto=c_gasto,
        cuenta_acumulada=c_acum,
    )
    DepreciacionPeriodoService.guardar_periodo(
        user, anio=2025, mes=4, activo_ids=[activo.id]
    )
    resultado = DepreciacionContabilizarService.contabilizar_periodo(
        user, anio=2025, mes=4, prefijo=bodega.prefijo
    )
    assert resultado["cantidad"] == 1
    doc_id = resultado["documentos"][0]["documento_ct_id"]
    assert DocumentoCtItem.objects.filter(documento_id=doc_id).count() == 2


def test_crear_depreciacion_exige_activo_con_compra():
    user = _user_con_perms("add_activofijodepreciacion")
    tipo = ReglaDepreciacionActivoFijoFactory(activo=True)
    maestro = ActivoFijo.objects.create(
        codigo="AF000099",
        descripcion="Sin compra",
        regla_depreciacion=tipo,
        vida_util=60,
        activo=True,
        created_by=user,
        updated_by=user,
    )
    c_gasto = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE)
    c_acum = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE)
    with pytest.raises(DepreciacionSinCompraError):
        ActivoFijoDepreciacionService.crear(
            user,
            {
                "activo_fijo_id": maestro.id,
                "valor_residual": "0",
                "metodo_depreciacion": 1,
                "cuenta_gasto_id": c_gasto.id,
                "cuenta_acumulada_id": c_acum.id,
            },
        )


def test_crear_depreciacion_rechaza_config_vigente_duplicada():
    user = _user_con_perms("add_activofijodepreciacion")
    tipo = ReglaDepreciacionActivoFijoFactory(activo=True)
    maestro = ActivoFijo.objects.create(
        codigo="AF000098",
        descripcion="Con compra y depreciación",
        regla_depreciacion=tipo,
        vida_util=60,
        activo=True,
        created_by=user,
        updated_by=user,
    )
    tipo_fc = TipoDocumentoFactory(
        codigo="FCP2",
        activo=True,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    )
    PeriodoFactory(anio=2024, mes=2, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory()
    fc = DocumentoFactory(
        tipo_de_documento=tipo_fc,
        fecha=__import__("datetime").date(2024, 2, 10),
        estado_edicion=0,
        anulado=False,
    )
    ActivoFijoDocumento.objects.create(
        documento=fc,
        activo_fijo=maestro,
        bodega=bodega,
        cantidad=Decimal("1"),
        valor_unitario=Decimal("500000"),
        porcentaje_iva=Decimal("0"),
        valor_iva=Decimal("0"),
        descuento_total=Decimal("0"),
        valor_total=Decimal("500000"),
        activo=True,
    )
    c_gasto = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE)
    c_acum = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE)
    payload = {
        "activo_fijo_id": maestro.id,
        "valor_residual": "0",
        "metodo_depreciacion": 1,
        "cuenta_gasto_id": c_gasto.id,
        "cuenta_acumulada_id": c_acum.id,
    }
    ActivoFijoDepreciacionService.crear(user, payload)
    with pytest.raises(DepreciacionConfigVigenteError):
        ActivoFijoDepreciacionService.crear(user, payload)


def test_centro_costo_requerido_sin_bodega_cc_falla():
    user = _user_con_perms(
        "depreciacionperiodo_generate",
        "depreciacionperiodo_account",
        "add_documentoct",
        "change_documentoct",
        "add_documentoctitem",
    )
    PeriodoFactory(anio=2025, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    centro = CentroDeCostoFactory(activo=True)
    bodega_doc = BodegaFactory(prefijo="DP3", centro_costo=None)
    bodega_compra = BodegaFactory(centro_costo=None)
    tipo_dp = TipoComprobanteFactory(
        codigo="DP",
        activo=True,
        clase_documento=ClaseDocumentoComprobanteChoices.DEPRECIACION,
    )
    TipoComprobanteConsecutivoFactory(
        tipo_comprobante=tipo_dp, bodega=bodega_doc, consecutivo=1
    )

    tipo_af = ReglaDepreciacionActivoFijoFactory(activo=True)
    maestro = ActivoFijo.objects.create(
        codigo="AF000100",
        descripcion="Con compra sin CC",
        regla_depreciacion=tipo_af,
        vida_util=12,
        activo=True,
        created_by=user,
        updated_by=user,
    )
    tipo_fc = TipoDocumentoFactory(
        codigo="FCP",
        activo=True,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    )
    PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
    fc = DocumentoFactory(
        tipo_de_documento=tipo_fc,
        fecha=__import__("datetime").date(2024, 1, 15),
        estado_edicion=0,
        anulado=False,
    )
    ActivoFijoDocumento.objects.create(
        documento=fc,
        activo_fijo=maestro,
        bodega=bodega_compra,
        cantidad=Decimal("1"),
        valor_unitario=Decimal("120000"),
        porcentaje_iva=Decimal("0"),
        valor_iva=Decimal("0"),
        descuento_total=Decimal("0"),
        valor_total=Decimal("120000"),
        activo=True,
    )
    c_gasto = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        requiere_centro_costo=True,
    )
    c_acum = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE)
    activo = ActivoFijoDepreciacionFactory(
        activo_fijo=maestro,
        regla_depreciacion=tipo_af,
        descripcion=maestro.descripcion,
        valor_inicial=Decimal("120000"),
        valor_residual=Decimal("0"),
        vida_util_meses=12,
        valor_libros=Decimal("120000"),
        cuenta_gasto=c_gasto,
        cuenta_acumulada=c_acum,
    )
    DepreciacionPeriodoService.guardar_periodo(
        user, anio=2025, mes=5, activo_ids=[activo.id]
    )
    with pytest.raises(DepreciacionCentroCostoRequeridoError):
        DepreciacionContabilizarService.contabilizar_periodo(
            user, anio=2025, mes=5, prefijo=bodega_doc.prefijo
        )

    # Con CC en bodega de compra debe pasar
    bodega_compra.centro_costo = centro
    bodega_compra.save(update_fields=["centro_costo"])
    resultado = DepreciacionContabilizarService.contabilizar_periodo(
        user, anio=2025, mes=5, prefijo=bodega_doc.prefijo
    )
    assert resultado["cantidad"] == 1
    assert DocumentoCt.objects.filter(
        pk=resultado["documentos"][0]["documento_ct_id"]
    ).exists()
