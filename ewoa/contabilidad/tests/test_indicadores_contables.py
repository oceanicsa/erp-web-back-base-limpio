"""
Tests — dashboard Indicadores contables (HU-IND-001).

Cubre las 8 cartas, fórmulas de período, IVA generado/descontable,
utilidad fiscal/renta, balance (endeudamiento + capital de trabajo) y docs.
"""

from decimal import Decimal

import pytest
from django.core.cache import cache

from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.models.documento_ct import EstadoEdicionDocumentoCtChoices
from ewoa.contabilidad.models.plan_de_cuentas import (
    NaturalezaChoices,
    PlanDeCuentas,
    TipoCuentaChoices,
)
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    DocumentoCtItemFactory,
    PlanDeCuentasFactory,
    SaldoContableFactory,
    TipoComprobanteFactory,
)
from ewoa.users.tests.factories import UserFactory

URL_RESUMEN = "/api/contabilidad/indicadores/resumen/"
URL_PYG = "/api/contabilidad/indicadores/estado-resultados/"
URL_BALANCE = "/api/contabilidad/indicadores/balance-general/"
URL_FLUJO = "/api/contabilidad/indicadores/flujo-caja/"
URL_IMP = "/api/contabilidad/indicadores/proyeccion-impuestos/"
URL_IMP_CUENTAS = "/api/contabilidad/indicadores/proyeccion-impuestos/cuentas/"
URL_CARTERA = "/api/contabilidad/indicadores/cartera/"
URL_CXP = "/api/contabilidad/indicadores/cuentas-por-pagar/"
URL_BANCOS = "/api/contabilidad/indicadores/saldos-bancarios/"
URL_DOCS = "/api/contabilidad/indicadores/documentos-descuadrados/"


@pytest.fixture(autouse=True)
def _limpia_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def periodo_ind():
    return PeriodoFactory(anio=2025, mes=3)


def _saldo(
    anio,
    mes,
    codigo,
    *,
    anterior="0",
    deb="0",
    cred="0",
    naturaleza=NaturalezaChoices.DEBITO,
    cuenta=None,
):
    if cuenta is None:
        cuenta = PlanDeCuentas.objects.filter(cuenta_contable=codigo).first()
    if cuenta is None:
        cuenta = PlanDeCuentasFactory(
            cuenta_contable=codigo,
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            naturaleza=naturaleza,
            activo=True,
        )
    return SaldoContableFactory(
        anio=anio,
        mes=mes,
        cuenta_contable=cuenta,
        saldo_anterior=Decimal(anterior),
        total_debitos=Decimal(deb),
        total_creditos=Decimal(cred),
    )


@pytest.mark.django_db
def test_indicadores_sin_permiso(api_client, periodo_ind):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    response = api_client.get(
        URL_RESUMEN, {"anio": periodo_ind.anio, "mes": periodo_ind.mes}
    )
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "IND_001"


@pytest.mark.django_db
def test_pyg_completo_utilidad_neta(api_client, admin, periodo_ind):
    """
    Ingresos/costos/gastos = movimientos del mes (no saldo_anterior).
    Utilidad neta = UO + 42 − (54+59); el 53 solo entra en gastos operacionales.
    """
    api_client.force_authenticate(user=admin)
    anio, mes = periodo_ind.anio, periodo_ind.mes

    # YTD basura en saldo_anterior NO debe afectar PyG del período
    _saldo(
        anio,
        mes,
        "413501",
        anterior="999999",
        cred="1000000",
        naturaleza=NaturalezaChoices.CREDITO,
    )
    _saldo(anio, mes, "613501", anterior="888888", deb="400000")
    _saldo(anio, mes, "510501", deb="70000")
    _saldo(anio, mes, "530501", deb="30000")  # gasto operacional (53)
    _saldo(
        anio,
        mes,
        "421005",
        cred="50000",
        naturaleza=NaturalezaChoices.CREDITO,
    )
    _saldo(anio, mes, "540505", deb="20000")  # impuesto gasto

    pyg = api_client.get(URL_PYG, {"anio": anio, "mes": mes})
    assert pyg.status_code == 200
    data = pyg.data["data"]

    assert data["ingresos_operacionales"] == 1000000.0
    assert data["costos_de_venta"] == 400000.0
    assert data["gastos_operacionales"] == 100000.0  # 70k + 30k
    assert data["utilidad_bruta"] == 600000.0
    assert data["utilidad_operacional"] == 500000.0
    assert data["otros_ingresos"] == 50000.0
    assert data["impuestos_y_otros_gastos"] == 20000.0
    assert data["utilidad_neta"] == 530000.0  # 500k + 50k − 20k
    assert data["criterio_periodo"] == "movimientos_mes"
    assert len(data["series"]) == 6


@pytest.mark.django_db
def test_pyg_neto_negativo_de_egresos_no_infla_con_abs(api_client, admin, periodo_ind):
    """Reversos que dejan neto débito negativo → egreso 0 (clamp), no abs()."""
    api_client.force_authenticate(user=admin)
    anio, mes = periodo_ind.anio, periodo_ind.mes

    _saldo(
        anio,
        mes,
        "413501",
        cred="100000",
        naturaleza=NaturalezaChoices.CREDITO,
    )
    # Costos: créditos > débitos → neto negativo; no debe sumar como costo positivo
    _saldo(anio, mes, "613501", deb="10000", cred="50000")

    data = api_client.get(URL_PYG, {"anio": anio, "mes": mes}).data["data"]
    assert data["costos_de_venta"] == 0.0
    assert data["utilidad_bruta"] == 100000.0


@pytest.mark.django_db
def test_balance_endeudamiento_y_capital_trabajo(api_client, admin, periodo_ind):
    api_client.force_authenticate(user=admin)
    anio, mes = periodo_ind.anio, periodo_ind.mes

    # Activo corriente 110505
    _saldo(anio, mes, "110505", anterior="200000")
    # Pasivo acreedor vía créditos del mes → saldo final negativo → abs
    _saldo(
        anio,
        mes,
        "220505",
        cred="50000",
        naturaleza=NaturalezaChoices.CREDITO,
    )
    # Patrimonio acreedor
    _saldo(
        anio,
        mes,
        "310505",
        cred="150000",
        naturaleza=NaturalezaChoices.CREDITO,
    )
    # Pasivo corriente adicional 21*
    _saldo(
        anio,
        mes,
        "210505",
        cred="20000",
        naturaleza=NaturalezaChoices.CREDITO,
    )

    bal = api_client.get(URL_BALANCE, {"anio": anio, "mes": mes})
    assert bal.status_code == 200
    data = bal.data["data"]

    assert data["activos_totales"] == 200000.0
    assert data["pasivos_totales"] == 70000.0  # 50k + 20k
    assert data["patrimonio"] == 150000.0
    assert data["nivel_endeudamiento_pct"] == 35.0  # 70k/200k*100
    # Capital trabajo: activo corr 200k − pasivo corr (21+22) 70k
    assert data["capital_de_trabajo"] == 130000.0
    assert len(data["pie"]) == 3
    assert data["pie"][0]["clave"] == "activos"


@pytest.mark.django_db
def test_flujo_caja_grupo_11(api_client, admin, periodo_ind):
    api_client.force_authenticate(user=admin)
    anio, mes = periodo_ind.anio, periodo_ind.mes
    _saldo(anio, mes, "110505", deb="300000", cred="100000")
    _saldo(anio, mes, "111005", deb="50000", cred="20000")

    resp = api_client.get(URL_FLUJO, {"anio": anio, "mes": mes})
    assert resp.status_code == 200
    data = resp.data["data"]
    assert data["entradas_efectivo"] == 350000.0
    assert data["salidas_efectivo"] == 120000.0
    assert data["flujo_neto"] == 230000.0
    assert data["criterio"] == "movimientos_grupo_11"
    assert "criterio_descripcion" in data
    assert len(data["flujo"]) == 3
    assert "cache_hit" not in data


@pytest.mark.django_db
def test_proyeccion_impuestos_iva_renta_retefuente(api_client, admin, periodo_ind):
    """
    IVA = generado (240805) − descontable (240810).
    Renta = max(utilidad fiscal 4−5−6−7, 0) × 0.35.
    """
    api_client.force_authenticate(user=admin)
    anio, mes = periodo_ind.anio, periodo_ind.mes

    _saldo(
        anio,
        mes,
        "24080502",
        cred="190000",
        naturaleza=NaturalezaChoices.CREDITO,
    )
    _saldo(anio, mes, "24081001", deb="90000")
    # Rete fuente saldo acreedor
    _saldo(
        anio,
        mes,
        "236505",
        cred="15000",
        naturaleza=NaturalezaChoices.CREDITO,
    )
    # Base fiscal: ingreso 4* 1_000_000 − gasto 5* 200_000 − costo 6* 300_000
    _saldo(
        anio,
        mes,
        "413501",
        cred="1000000",
        naturaleza=NaturalezaChoices.CREDITO,
    )
    _saldo(anio, mes, "510501", deb="200000")
    _saldo(anio, mes, "613501", deb="300000")

    resp = api_client.get(URL_IMP, {"anio": anio, "mes": mes})
    assert resp.status_code == 200
    data = resp.data["data"]

    assert data["iva_generado"] == 190000.0
    assert data["iva_descontable"] == 90000.0
    assert data["iva_proyectado_a_pagar"] == -100000.0
    assert data["iva_saldo_a_favor"] == 0.0
    assert data["retencion_fuente_por_pagar"] == -15000.0
    assert data["utilidad_fiscal"] == 500000.0  # 1M − 200k − 300k
    assert data["base_renta"] == 500000.0
    assert data["tarifa_renta"] == 0.35
    assert data["tarifa_origen"] == "default"
    assert data["impuesto_renta_estimado"] is True
    assert data["impuesto_renta_proyectado"] == 175000.0
    assert data["proyeccion_ica"] is None
    assert data["proyeccion_ica_pendiente"] is True


@pytest.mark.django_db
def test_iva_a_favor_cuando_descontable_mayor(api_client, admin, periodo_ind):
    api_client.force_authenticate(user=admin)
    anio, mes = periodo_ind.anio, periodo_ind.mes
    _saldo(
        anio,
        mes,
        "24080502",
        cred="50000",
        naturaleza=NaturalezaChoices.CREDITO,
    )
    _saldo(anio, mes, "24081501", deb="80000")

    data = api_client.get(URL_IMP, {"anio": anio, "mes": mes}).data["data"]
    assert data["iva_proyectado_a_pagar"] == 0.0
    assert data["iva_saldo_a_favor"] == 30000.0


@pytest.mark.django_db
def test_cartera_cxp_bancos(api_client, admin, periodo_ind):
    api_client.force_authenticate(user=admin)
    anio, mes = periodo_ind.anio, periodo_ind.mes

    _saldo(anio, mes, "130505", anterior="250000")
    _saldo(
        anio,
        mes,
        "220505",
        cred="80000",
        naturaleza=NaturalezaChoices.CREDITO,
    )
    _saldo(anio, mes, "11100501", anterior="120000", deb="10000", cred="5000")
    _saldo(anio, mes, "11200501", anterior="30000", deb="5000", cred="2000")

    cartera = api_client.get(URL_CARTERA, {"anio": anio, "mes": mes}).data["data"]
    cxp = api_client.get(URL_CXP, {"anio": anio, "mes": mes}).data["data"]
    bancos = api_client.get(URL_BANCOS, {"anio": anio, "mes": mes}).data["data"]

    assert cartera["cartera_total"] == 250000.0
    assert cartera["origen"] == "saldo_contable_grupo_13"
    assert cartera["limite"] == "solo_puc"
    assert cxp["saldo_proveedores"] == 80000.0
    assert cxp["limite"] == "solo_puc"
    # 1110: 120k + 10k − 5k = 125k; 1120: 30k + 5k − 2k = 33k
    assert bancos["saldo_contable_bancos"] == 158000.0
    assert bancos["origen_bancos"] == "saldo_contable_1110_1120"
    assert bancos["saldo_disponible_grupo_11"] == 158000.0


@pytest.mark.django_db
def test_documentos_descuadrados_usa_totales_items_no_solo_cabecera(
    api_client, admin, periodo_ind
):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory()
    documento = DocumentoCtFactory(
        tipo_comprobante=tipo,
        anio=periodo_ind.anio,
        mes=periodo_ind.mes,
        total_debitos=Decimal("1000"),
        total_creditos=Decimal("0"),
        anulado=False,
        estado_edicion=EstadoEdicionDocumentoCtChoices.EN_EDICION,
    )
    DocumentoCtItemFactory(
        documento=documento,
        numero_item=1,
        valor_movimiento=Decimal("1000"),
        debito_credito="D",
    )
    DocumentoCtItemFactory(
        documento=documento,
        numero_item=2,
        valor_movimiento=Decimal("1000"),
        debito_credito="C",
    )

    response = api_client.get(
        URL_DOCS, {"anio": periodo_ind.anio, "mes": periodo_ind.mes}
    )
    assert response.status_code == 200
    data = response.data["data"]
    assert data["cantidad_documentos_descuadrados"] == 0
    assert data["muestra"] == []


@pytest.mark.django_db
def test_documentos_descuadrados_ignora_anulados_y_cuadrados(
    api_client, admin, periodo_ind
):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory()
    doc_descuadrado = DocumentoCtFactory(
        tipo_comprobante=tipo,
        anio=periodo_ind.anio,
        mes=periodo_ind.mes,
        total_debitos=Decimal("100"),
        total_creditos=Decimal("80"),
        anulado=False,
        estado_edicion=EstadoEdicionDocumentoCtChoices.EN_EDICION,
    )
    DocumentoCtItemFactory(
        documento=doc_descuadrado,
        numero_item=1,
        valor_movimiento=Decimal("100"),
        debito_credito="D",
    )
    DocumentoCtItemFactory(
        documento=doc_descuadrado,
        numero_item=2,
        valor_movimiento=Decimal("80"),
        debito_credito="C",
    )
    doc_cuadrado = DocumentoCtFactory(
        tipo_comprobante=tipo,
        anio=periodo_ind.anio,
        mes=periodo_ind.mes,
        total_debitos=Decimal("50"),
        total_creditos=Decimal("50"),
        anulado=False,
    )
    DocumentoCtItemFactory(
        documento=doc_cuadrado,
        numero_item=1,
        valor_movimiento=Decimal("50"),
        debito_credito="D",
    )
    DocumentoCtItemFactory(
        documento=doc_cuadrado,
        numero_item=2,
        valor_movimiento=Decimal("50"),
        debito_credito="C",
    )
    doc_anulado = DocumentoCtFactory(
        tipo_comprobante=tipo,
        anio=periodo_ind.anio,
        mes=periodo_ind.mes,
        total_debitos=Decimal("200"),
        total_creditos=Decimal("1"),
        anulado=True,  # no cuenta
    )
    DocumentoCtItemFactory(
        documento=doc_anulado,
        numero_item=1,
        valor_movimiento=Decimal("200"),
        debito_credito="D",
    )
    DocumentoCtItemFactory(
        documento=doc_anulado,
        numero_item=2,
        valor_movimiento=Decimal("1"),
        debito_credito="C",
    )

    response = api_client.get(
        URL_DOCS, {"anio": periodo_ind.anio, "mes": periodo_ind.mes}
    )
    assert response.status_code == 200
    data = response.data["data"]
    assert data["cantidad_documentos_descuadrados"] == 1
    assert len(data["muestra"]) == 1
    assert data["muestra"][0]["diferencia"] == 20.0
    assert data["muestra"][0]["tipo_de_documento_desc"] == tipo.descripcion


@pytest.mark.django_db
def test_resumen_consolida_ocho_tarjetas(api_client, admin, periodo_ind):
    api_client.force_authenticate(user=admin)
    anio, mes = periodo_ind.anio, periodo_ind.mes
    _saldo(
        anio,
        mes,
        "413501",
        cred="1000000",
        naturaleza=NaturalezaChoices.CREDITO,
    )
    _saldo(anio, mes, "613501", deb="400000")
    _saldo(anio, mes, "510501", deb="100000")
    _saldo(anio, mes, "110505", anterior="200000")
    _saldo(
        anio,
        mes,
        "220505",
        cred="50000",
        naturaleza=NaturalezaChoices.CREDITO,
    )

    resumen = api_client.get(URL_RESUMEN, {"anio": anio, "mes": mes})
    assert resumen.status_code == 200
    tarjetas = resumen.data["data"]["tarjetas"]
    assert set(tarjetas.keys()) == {
        "estado_resultados",
        "balance_general",
        "flujo_caja",
        "proyeccion_impuestos",
        "cartera",
        "cuentas_por_pagar",
        "saldos_bancarios",
        "documentos_descuadrados",
    }
    assert tarjetas["estado_resultados"]["utilidad_operacional"] == 500000.0
    assert tarjetas["estado_resultados"]["utilidad_neta"] == 500000.0
    assert tarjetas["balance_general"]["nivel_endeudamiento_pct"] == 25.0
    assert tarjetas["cuentas_por_pagar"]["saldo_proveedores"] == 50000.0


@pytest.mark.django_db
def test_periodo_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(URL_RESUMEN, {"anio": 2099, "mes": 1})
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "IND_004"


@pytest.mark.django_db
def test_periodo_parcial_invalido(api_client, admin, periodo_ind):
    api_client.force_authenticate(user=admin)
    response = api_client.get(URL_RESUMEN, {"anio": periodo_ind.anio})
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "IND_002"
    assert response.data["errors"][0]["field"] == "mes"


@pytest.mark.django_db
def test_agregacion_omite_cuentas_mayor(api_client, admin, periodo_ind):
    """Prefijo startswith no debe sumar mayor + detalle (doble conteo)."""
    api_client.force_authenticate(user=admin)
    anio, mes = periodo_ind.anio, periodo_ind.mes

    mayor = PlanDeCuentasFactory(
        cuenta_contable="11",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        naturaleza=NaturalezaChoices.DEBITO,
        activo=True,
    )
    SaldoContableFactory(
        anio=anio,
        mes=mes,
        cuenta_contable=mayor,
        saldo_anterior=Decimal("999999"),
        total_debitos=Decimal("0"),
        total_creditos=Decimal("0"),
    )
    _saldo(anio, mes, "110505", anterior="200000")

    bal = api_client.get(URL_BALANCE, {"anio": anio, "mes": mes}).data["data"]
    assert bal["activos_totales"] == 200000.0


@pytest.mark.django_db
def test_cache_aislado_por_tenant(api_client, admin, periodo_ind, monkeypatch):
    """Clave Redis incluye alias de BD: tenant B no lee el payload de A."""
    from ewoa.contabilidad.services import indicadores_contables_service as svc_mod

    api_client.force_authenticate(user=admin)
    anio, mes = periodo_ind.anio, periodo_ind.mes
    _saldo(anio, mes, "110505", anterior="200000")

    monkeypatch.setattr(
        svc_mod, "resolve_tenant_db_alias", lambda user=None: "empresa_a"
    )
    data_a = api_client.get(URL_BALANCE, {"anio": anio, "mes": mes}).data["data"]
    assert data_a["activos_totales"] == 200000.0

    key_a = svc_mod.IndicadoresContablesService._cache_key(
        "balance_general", anio, mes, user=admin
    )
    assert "empresa_a" in key_a
    # Corrompe el cache de A: si B leyera esta clave, vería 1.0
    corrupt = dict(cache.get(key_a))
    corrupt["activos_totales"] = 1.0
    cache.set(key_a, corrupt, 90)

    monkeypatch.setattr(
        svc_mod, "resolve_tenant_db_alias", lambda user=None: "empresa_b"
    )
    key_b = svc_mod.IndicadoresContablesService._cache_key(
        "balance_general", anio, mes, user=admin
    )
    assert key_a != key_b
    assert "empresa_b" in key_b

    data_b = api_client.get(URL_BALANCE, {"anio": anio, "mes": mes}).data["data"]
    assert data_b["activos_totales"] == 200000.0
    assert "cache_hit" not in data_b

    # A sigue leyendo su clave corrupta (aislamiento por clave)
    monkeypatch.setattr(
        svc_mod, "resolve_tenant_db_alias", lambda user=None: "empresa_a"
    )
    data_a2 = api_client.get(URL_BALANCE, {"anio": anio, "mes": mes}).data["data"]
    assert data_a2["activos_totales"] == 1.0


@pytest.mark.django_db
def test_staff_sin_permiso_indicadores_denegado(api_client, periodo_ind):
    staff = UserFactory(is_staff=True, is_superuser=False)
    api_client.force_authenticate(user=staff)
    response = api_client.get(
        URL_RESUMEN, {"anio": periodo_ind.anio, "mes": periodo_ind.mes}
    )
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "IND_001"


@pytest.mark.django_db
def test_usuario_con_permiso_indicadores_ok(api_client, periodo_ind):
    from django.contrib.auth.models import Permission

    user = UserFactory(is_staff=False, is_superuser=False)
    perm = Permission.objects.get(
        codename="view_indicadorescontables",
        content_type__app_label="contabilidad",
    )
    user.user_permissions.add(perm)
    api_client.force_authenticate(user=user)

    response = api_client.get(
        URL_RESUMEN, {"anio": periodo_ind.anio, "mes": periodo_ind.mes}
    )
    assert response.status_code == 200
    assert response.data["data"]["cache_ttl_segundos"] == 90
    assert "cache_nota" in response.data["data"]
    assert "cache_hit" not in response.data["data"]


@pytest.mark.django_db
def test_proyeccion_impuestos_cuentas_put_requiere_permiso_cambio(api_client):
    from django.contrib.auth.models import Permission

    user = UserFactory(is_staff=False, is_superuser=False)
    perm = Permission.objects.get(
        codename="view_indicadorescontables",
        content_type__app_label="contabilidad",
    )
    user.user_permissions.add(perm)
    api_client.force_authenticate(user=user)

    response = api_client.put(
        URL_IMP_CUENTAS,
        {"clave": "retefuente", "cuenta_ids": []},
        format="json",
    )
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "IND_001"


@pytest.mark.django_db
def test_proyeccion_impuestos_cuentas_get_sugeridas(api_client, admin):
    api_client.force_authenticate(user=admin)
    PlanDeCuentasFactory(
        cuenta_contable="236505",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        naturaleza=NaturalezaChoices.CREDITO,
        activo=True,
    )

    response = api_client.get(URL_IMP_CUENTAS)
    assert response.status_code == 200
    items = response.data["data"]["items"]
    assert len(items) == 3
    rete = next(item for item in items if item["clave"] == "retefuente")
    assert rete["usa_personalizado"] is False
    assert len(rete["cuentas_sugeridas"]) >= 1
    assert rete["cuenta_ids"] == [c["id"] for c in rete["cuentas_sugeridas"]]


@pytest.mark.django_db
def test_proyeccion_impuestos_cuentas_custom_recalcula(api_client, admin, periodo_ind):
    api_client.force_authenticate(user=admin)
    anio, mes = periodo_ind.anio, periodo_ind.mes

    cuenta_incluida = PlanDeCuentasFactory(
        cuenta_contable="236505",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        naturaleza=NaturalezaChoices.CREDITO,
        activo=True,
    )
    PlanDeCuentasFactory(
        cuenta_contable="236510",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        naturaleza=NaturalezaChoices.CREDITO,
        activo=True,
    )
    _saldo(
        anio,
        mes,
        "236505",
        cred="10000",
        naturaleza=NaturalezaChoices.CREDITO,
    )
    _saldo(
        anio,
        mes,
        "236510",
        cred="50000",
        naturaleza=NaturalezaChoices.CREDITO,
    )

    data_default = api_client.get(URL_IMP, {"anio": anio, "mes": mes}).data["data"]
    assert data_default["retencion_fuente_por_pagar"] == -60000.0

    save_resp = api_client.put(
        URL_IMP_CUENTAS,
        {"clave": "retefuente", "cuenta_ids": [cuenta_incluida.id]},
        format="json",
    )
    assert save_resp.status_code == 200
    assert save_resp.data["data"]["usa_personalizado"] is True

    data_custom = api_client.get(URL_IMP, {"anio": anio, "mes": mes}).data["data"]
    assert data_custom["retencion_fuente_por_pagar"] == -10000.0
