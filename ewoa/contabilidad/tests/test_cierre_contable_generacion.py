from decimal import Decimal
from uuid import uuid4

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.models.cierre_contable_generacion import (
    CierreContableGeneracion,
    CierreContableGeneracionEstado,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_item import (
    DebitoCreditoChoices,
    DocumentoCtItem,
)
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.models.tipo_comprobante import ClaseDocumentoComprobanteChoices
from ewoa.contabilidad.services.cierre_contable_service import CierreContableService
from ewoa.contabilidad.tests.factories import (
    PlanDeCuentasFactory,
    SaldoContableFactory,
    TipoComprobanteConsecutivoFactory,
    TipoComprobanteFactory,
)
from ewoa.contabilidad.tests.test_cierre_contable_create import _payload
from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.users.tests.factories import UserFactory

URL_BASE = "/api/contabilidad/cierre-contable/"


def _error_code(response):
    return response.data["errors"][0]["code"]


def _crear_cierre(admin, **overrides):
    cuenta_cierre = PlanDeCuentasFactory(
        cuenta_contable=f"59{uuid4().hex[:8]}",
        descripcion="Utilidad ejercicio",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_cerrar = PlanDeCuentasFactory(
        cuenta_contable=f"41{uuid4().hex[:8]}",
        descripcion="Ingresos operacionales",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    tipo = overrides.pop(
        "tipo_comprobante",
        TipoComprobanteFactory(
            codigo=f"C{uuid4().hex[:8]}",
            descripcion=f"Cierre anual {uuid4().hex[:6]}",
            clase_documento=ClaseDocumentoComprobanteChoices.CIERRE_ANIO,
            activo=True,
        ),
    )
    payload = _payload(
        descripcion=overrides.pop("descripcion", "Cierre ingresos"),
        cuenta_contable_cierre=cuenta_cierre.id,
        cuentas_contables_cerrar=overrides.pop(
            "cuentas_contables_cerrar",
            [cuenta_cerrar.id],
        ),
        tipo_comprobante_cierre=tipo.id,
        **overrides,
    )
    cierre = CierreContableService.adicionar(
        user=admin,
        payload=payload,
        validar_permiso=False,
    )
    return cierre, cuenta_cierre, cuenta_cerrar, tipo


def _preparar_periodos_y_consecutivo(admin, tipo, anio=2024):
    Periodo.objects.get_or_create(
        anio=anio,
        mes=12,
        defaults={"estado": EstadoPeriodoChoices.ABIERTO},
    )
    bodega = BodegaFactory(prefijo=f"B{uuid4().hex[:8]}"[:5])
    TipoComprobanteConsecutivoFactory(
        tipo_comprobante=tipo,
        bodega=bodega,
        consecutivo=1,
    )
    return bodega


@pytest.mark.django_db
def test_generacion_sin_saldos_retorna_ciecon_022(api_client, admin):
    api_client.force_authenticate(user=admin)
    cierre, _, _, tipo = _crear_cierre(admin)
    _preparar_periodos_y_consecutivo(admin, tipo)
    # Sin SaldoContableFactory: no hay saldos pendientes por cerrar.

    response = api_client.post(
        f"{URL_BASE}{cierre.id}/generacion/",
        {"anio": 2024, "cierre_contable": cierre.id},
        format="json",
    )

    assert response.status_code == 202
    assert response.data["data"]["estado"] == CierreContableGeneracionEstado.ERROR
    assert response.data["data"]["error_codigo"] == "CIECON_022"
    assert (
        "no tienen saldo pendiente por cerrar" in response.data["data"]["error_mensaje"]
    )


@pytest.mark.django_db
def test_generacion_lanza_tarea_y_retorna_202(api_client, admin):
    api_client.force_authenticate(user=admin)
    cierre, _, cuenta_cerrar, tipo = _crear_cierre(admin)
    _preparar_periodos_y_consecutivo(admin, tipo)
    SaldoContableFactory(
        anio=2024,
        mes=13,
        cuenta_contable=cuenta_cerrar,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("100"),
        total_creditos=Decimal("0"),
    )

    response = api_client.post(
        f"{URL_BASE}{cierre.id}/generacion/",
        {"anio": 2024, "cierre_contable": cierre.id},
        format="json",
    )

    assert response.status_code == 202
    assert response.data["message"] == "Generación de cierre contable iniciada"
    assert response.data["data"]["estado"] == CierreContableGeneracionEstado.COMPLETADO
    tarea = CierreContableGeneracion.objects.get(pk=response.data["data"]["id"])
    assert tarea.documento_ct_id is not None
    assert DocumentoCt.objects.filter(pk=tarea.documento_ct_id).exists()


@pytest.mark.django_db
def test_generacion_consultar_estado(api_client, admin):
    api_client.force_authenticate(user=admin)
    cierre, _, cuenta_cerrar, tipo = _crear_cierre(admin)
    _preparar_periodos_y_consecutivo(admin, tipo)
    SaldoContableFactory(
        anio=2024,
        mes=13,
        cuenta_contable=cuenta_cerrar,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("50"),
        total_creditos=Decimal("0"),
    )

    lanzamiento = api_client.post(
        f"{URL_BASE}{cierre.id}/generacion/",
        {"anio": 2024, "cierre_contable": cierre.id},
        format="json",
    )
    tarea_id = lanzamiento.data["data"]["id"]

    response = api_client.get(f"{URL_BASE}{cierre.id}/generacion/{tarea_id}/")

    assert response.status_code == 200
    assert response.data["message"] == "Estado generación cierre contable"
    assert response.data["data"]["id"] == tarea_id
    assert response.data["data"]["estado"] == CierreContableGeneracionEstado.COMPLETADO
    assert response.data["data"]["documento_prefijo"]
    assert response.data["data"]["documento_numero"]


@pytest.mark.django_db
def test_generacion_sin_periodo_12_retorna_per_006(api_client, admin):
    api_client.force_authenticate(user=admin)
    cierre, _, _, tipo = _crear_cierre(admin)
    _preparar_periodos_y_consecutivo(admin, tipo)
    Periodo.objects.filter(anio=2024, mes=12).delete()

    response = api_client.post(
        f"{URL_BASE}{cierre.id}/generacion/",
        {"anio": 2024, "cierre_contable": cierre.id},
        format="json",
    )

    assert response.status_code == 400
    assert _error_code(response) == "PER_006"


@pytest.mark.django_db
def test_generacion_sin_permiso(api_client, admin):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    cierre, _, _, _ = _crear_cierre(admin)

    response = api_client.post(
        f"{URL_BASE}{cierre.id}/generacion/",
        {"anio": 2024, "cierre_contable": cierre.id},
        format="json",
    )

    assert response.status_code == 403
    assert _error_code(response) == "CIECON_001"


@pytest.mark.django_db
def test_generacion_crea_periodo_13_si_no_existe(api_client, admin):
    api_client.force_authenticate(user=admin)
    cierre, _, cuenta_cerrar, tipo = _crear_cierre(admin)
    _preparar_periodos_y_consecutivo(admin, tipo)
    assert not Periodo.objects.filter(anio=2024, mes=13).exists()
    SaldoContableFactory(
        anio=2024,
        mes=13,
        cuenta_contable=cuenta_cerrar,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("25"),
        total_creditos=Decimal("0"),
    )

    response = api_client.post(
        f"{URL_BASE}{cierre.id}/generacion/",
        {"anio": 2024, "cierre_contable": cierre.id},
        format="json",
    )

    assert response.status_code == 202
    assert Periodo.objects.filter(anio=2024, mes=13).exists()


def _crear_cierre_sin_tipo(admin, **overrides):
    cuenta_cierre = PlanDeCuentasFactory(
        cuenta_contable=f"59{uuid4().hex[:8]}",
        descripcion="Utilidad ejercicio",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_cerrar = PlanDeCuentasFactory(
        cuenta_contable=f"41{uuid4().hex[:8]}",
        descripcion="Ingresos operacionales",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    tipo_unico = TipoComprobanteFactory(
        codigo=f"C{uuid4().hex[:8]}",
        descripcion="Cierre único",
        clase_documento=ClaseDocumentoComprobanteChoices.CIERRE_ANIO,
        activo=True,
    )
    payload = _payload(
        descripcion=overrides.pop("descripcion", "Cierre sin tipo"),
        cuenta_contable_cierre=cuenta_cierre.id,
        cuentas_contables_cerrar=[cuenta_cerrar.id],
        tipo_comprobante_cierre=tipo_unico.id,
        **overrides,
    )
    cierre = CierreContableService.adicionar(
        user=admin,
        payload=payload,
        validar_permiso=False,
    )
    cierre.tipo_comprobante = None
    cierre.save(update_fields=["tipo_comprobante", "updated_at"])
    return cierre, cuenta_cierre, cuenta_cerrar


@pytest.mark.django_db
def test_generacion_sin_tipo_comprobante_definido_ciecon_020(api_client, admin):
    """Más de un tipo comprobante de clase cierre y ninguno definido -> CIECON_020."""
    api_client.force_authenticate(user=admin)
    cierre, _, _ = _crear_cierre_sin_tipo(admin)
    _preparar_periodos_y_consecutivo(
        admin,
        TipoComprobanteFactory(
            clase_documento=ClaseDocumentoComprobanteChoices.CIERRE_ANIO,
            activo=True,
        ),
    )
    for _ in range(2):
        TipoComprobanteFactory(
            codigo=f"C{uuid4().hex[:8]}",
            descripcion=f"Cierre {uuid4().hex[:4]}",
            clase_documento=ClaseDocumentoComprobanteChoices.CIERRE_ANIO,
            activo=True,
        )

    response = api_client.post(
        f"{URL_BASE}{cierre.id}/generacion/",
        {"anio": 2024, "cierre_contable": cierre.id},
        format="json",
    )

    assert response.status_code == 400
    assert _error_code(response) == "CIECON_020"


@pytest.mark.django_db
def test_generacion_tipo_comprobante_no_permitido_ciecon_021(api_client, admin):
    """Tipo comprobante definido pero no de clase cierre -> CIECON_021 en definición."""
    api_client.force_authenticate(user=admin)
    cuenta_cierre, cuenta_cerrar = PlanDeCuentasFactory(
        cuenta_contable=f"59{uuid4().hex[:8]}",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    ), PlanDeCuentasFactory(
        cuenta_contable=f"41{uuid4().hex[:8]}",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    tipo_no_cierre = TipoComprobanteFactory(
        codigo=f"N{uuid4().hex[:8]}",
        descripcion="Nota contable",
        clase_documento=ClaseDocumentoComprobanteChoices.NOTA_CONTABLE,
        activo=True,
    )

    response = api_client.post(
        "/api/contabilidad/cierre-contable-definir/",
        _payload(
            descripcion="Cierre tipo inválido",
            cuenta_contable_cierre=cuenta_cierre.id,
            cuentas_contables_cerrar=[cuenta_cerrar.id],
            tipo_comprobante_cierre=tipo_no_cierre.id,
        ),
        format="json",
    )

    assert response.status_code == 400
    assert _error_code(response) == "CIECON_021"


@pytest.mark.django_db
def test_generacion_registra_contrapartida_a_cuenta_cierre(api_client, admin):
    """Movimiento contrario por saldo + contrapartida a la cuenta de cierre."""
    api_client.force_authenticate(user=admin)
    cierre, cuenta_cierre, cuenta_cerrar, tipo = _crear_cierre(admin)
    _preparar_periodos_y_consecutivo(admin, tipo)
    SaldoContableFactory(
        anio=2024,
        mes=13,
        cuenta_contable=cuenta_cerrar,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("0"),
        total_creditos=Decimal("100"),
    )

    response = api_client.post(
        f"{URL_BASE}{cierre.id}/generacion/",
        {"anio": 2024, "cierre_contable": cierre.id},
        format="json",
    )

    assert response.status_code == 202
    tarea = CierreContableGeneracion.objects.get(pk=response.data["data"]["id"])
    items = list(DocumentoCtItem.objects.filter(documento_id=tarea.documento_ct_id))
    assert len(items) == 2

    item_saldo = next(i for i in items if i.cuenta_contable_id == cuenta_cerrar.id)
    item_cp = next(i for i in items if i.cuenta_contable_id == cuenta_cierre.id)

    assert item_saldo.debito_credito == DebitoCreditoChoices.DEBITO
    assert item_saldo.valor_movimiento == Decimal("100")
    assert item_cp.debito_credito == DebitoCreditoChoices.CREDITO
    assert item_cp.valor_movimiento == Decimal("100")


@pytest.mark.django_db
def test_generacion_cuenta_cierre_requiere_nit_itemdct_020(api_client, admin):
    """Contrapartida a cuenta de cierre que requiere nit sin tercero -> ITEMDCT_020."""
    api_client.force_authenticate(user=admin)
    cuenta_cierre = PlanDeCuentasFactory(
        cuenta_contable=f"59{uuid4().hex[:8]}",
        descripcion="Utilidad ejercicio",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        requiere_nit=True,
        activo=True,
    )
    cuenta_cerrar = PlanDeCuentasFactory(
        cuenta_contable=f"41{uuid4().hex[:8]}",
        descripcion="Ingresos operacionales",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    tipo = TipoComprobanteFactory(
        codigo=f"C{uuid4().hex[:8]}",
        descripcion="Cierre anual nit",
        clase_documento=ClaseDocumentoComprobanteChoices.CIERRE_ANIO,
        activo=True,
    )
    payload = _payload(
        descripcion="Cierre requiere nit",
        cuenta_contable_cierre=cuenta_cierre.id,
        cuentas_contables_cerrar=[cuenta_cerrar.id],
        tipo_comprobante_cierre=tipo.id,
    )
    cierre = CierreContableService.adicionar(
        user=admin, payload=payload, validar_permiso=False
    )
    _preparar_periodos_y_consecutivo(admin, tipo)
    SaldoContableFactory(
        anio=2024,
        mes=13,
        cuenta_contable=cuenta_cerrar,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("0"),
        total_creditos=Decimal("100"),
    )

    response = api_client.post(
        f"{URL_BASE}{cierre.id}/generacion/",
        {"anio": 2024, "cierre_contable": cierre.id},
        format="json",
    )

    assert response.status_code == 202
    tarea = CierreContableGeneracion.objects.get(pk=response.data["data"]["id"])
    assert tarea.estado == CierreContableGeneracionEstado.ERROR
    assert tarea.error_codigo == "ITEMDCT_020"


@pytest.mark.django_db
def test_generacion_duplicada_mismo_anio_ciecon_005(api_client, admin):
    api_client.force_authenticate(user=admin)
    cierre, _, cuenta_cerrar, tipo = _crear_cierre(admin)
    _preparar_periodos_y_consecutivo(admin, tipo)
    SaldoContableFactory(
        anio=2024,
        mes=13,
        cuenta_contable=cuenta_cerrar,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("10"),
        total_creditos=Decimal("0"),
    )
    payload = {"anio": 2024, "cierre_contable": cierre.id}

    first = api_client.post(
        f"{URL_BASE}{cierre.id}/generacion/",
        payload,
        format="json",
    )
    assert first.status_code == 202

    second = api_client.post(
        f"{URL_BASE}{cierre.id}/generacion/",
        payload,
        format="json",
    )

    assert second.status_code == 400
    assert _error_code(second) == "CIECON_005"
    assert (
        CierreContableGeneracion.objects.filter(
            cierre_contable=cierre,
            anio=2024,
            estado=CierreContableGeneracionEstado.COMPLETADO,
        ).count()
        == 1
    )


@pytest.mark.django_db
def test_generacion_consulta_rechaza_tarea_de_otro_cierre(api_client, admin):
    api_client.force_authenticate(user=admin)
    cierre_a, _, cuenta_cerrar_a, tipo_a = _crear_cierre(admin)
    cierre_b, _, _, tipo_b = _crear_cierre(admin, descripcion="Otro cierre")
    _preparar_periodos_y_consecutivo(admin, tipo_a)
    _preparar_periodos_y_consecutivo(admin, tipo_b)
    SaldoContableFactory(
        anio=2024,
        mes=13,
        cuenta_contable=cuenta_cerrar_a,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("5"),
        total_creditos=Decimal("0"),
    )

    lanzamiento = api_client.post(
        f"{URL_BASE}{cierre_a.id}/generacion/",
        {"anio": 2024, "cierre_contable": cierre_a.id},
        format="json",
    )
    tarea_id = lanzamiento.data["data"]["id"]

    response = api_client.get(f"{URL_BASE}{cierre_b.id}/generacion/{tarea_id}/")

    assert response.status_code == 404
    assert _error_code(response) == "CIECON_019"


@pytest.mark.django_db
def test_generacion_ajuste_global_con_tercero_y_centro(api_client, admin):
    """
    Con tercero + centro de cierre definidos, la contrapartida es un ajuste global
    (no por cada saldo). No debe fallar por recalcular_totales_documento → None.
    """
    from ewoa.common.tests.factories import TerceroFactory
    from ewoa.core.tests.factories import CentroDeCostoFactory

    api_client.force_authenticate(user=admin)
    tercero = TerceroFactory(activo=True, descripcion="Tercero cierre global")
    centro = CentroDeCostoFactory(descripcion="CC cierre", activo=True)

    cierre, cuenta_cierre, cuenta_cerrar, tipo = _crear_cierre(
        admin,
        tercero_cierre=tercero.id,
        centro_costo_cierre=centro.id,
    )
    _preparar_periodos_y_consecutivo(admin, tipo)
    SaldoContableFactory(
        anio=2024,
        mes=13,
        cuenta_contable=cuenta_cerrar,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("0"),
        total_creditos=Decimal("250"),
    )

    response = api_client.post(
        f"{URL_BASE}{cierre.id}/generacion/",
        {"anio": 2024, "cierre_contable": cierre.id},
        format="json",
    )

    assert response.status_code == 202, response.data
    assert response.data["data"]["estado"] == CierreContableGeneracionEstado.COMPLETADO
    tarea = CierreContableGeneracion.objects.get(pk=response.data["data"]["id"])
    assert tarea.documento_ct_id is not None

    items = list(DocumentoCtItem.objects.filter(documento_id=tarea.documento_ct_id))
    assert len(items) == 2
    item_saldo = next(i for i in items if i.cuenta_contable_id == cuenta_cerrar.id)
    item_cp = next(i for i in items if i.cuenta_contable_id == cuenta_cierre.id)
    assert item_saldo.valor_movimiento == Decimal("250")
    assert item_cp.valor_movimiento == Decimal("250")
    assert item_cp.tercero_id == tercero.id
    assert item_cp.centro_costo_id == centro.id
    assert item_saldo.debito_credito != item_cp.debito_credito

    doc = DocumentoCt.objects.get(pk=tarea.documento_ct_id)
    assert doc.total_debitos == doc.total_creditos
