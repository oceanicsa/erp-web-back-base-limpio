"""Pruebas informe Estado de Resultados."""

from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path

import pytest
from django.http import QueryDict

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.services.balance_prueba_service import BalancePruebaService
from ewoa.contabilidad.services.estado_resultados_service import EstadoResultadosService
from ewoa.contabilidad.services.informe_contable_saldos_service import (
    InformeContableSaldosService,
)
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    DocumentoCtItemFactory,
    PlanDeCuentasFactory,
)
from ewoa.users.tests.factories import UserFactory

URL_ESTADO = "/api/contabilidad/informe/estado-resultados/"
URL_BALANCE = "/api/contabilidad/informe/balance-prueba/"


def _movimiento(admin, cuenta, anio, mes, *, debito=None, credito=None):
    doc = DocumentoCtFactory(usuario=admin, anio=anio, mes=mes)
    if debito is not None:
        DocumentoCtItemFactory(
            documento=doc,
            cuenta_contable=cuenta,
            debito_credito=DebitoCreditoChoices.DEBITO,
            valor_movimiento=Decimal(str(debito)),
        )
    if credito is not None:
        DocumentoCtItemFactory(
            documento=doc,
            cuenta_contable=cuenta,
            debito_credito=DebitoCreditoChoices.CREDITO,
            valor_movimiento=Decimal(str(credito)),
        )
    return doc


def _fila_por_cuenta(filas, codigo):
    for fila in filas:
        if fila.cuenta == codigo:
            return fila
        encontrada = _fila_por_cuenta(fila.hijos, codigo)
        if encontrada is not None:
            return encontrada
    return None


def _map_saldos_filas(filas):
    saldos: dict[str, float] = {}

    def _visitar(nodo) -> None:
        if getattr(nodo, "es_tercero", False):
            return
        if isinstance(nodo, dict):
            if nodo.get("es_tercero"):
                return
            saldos[nodo["cuenta"]] = float(nodo["saldo_final"])
            for hijo in nodo.get("hijos", []):
                _visitar(hijo)
            return
        saldos[nodo.cuenta] = float(nodo.saldo_final)
        for hijo in nodo.hijos:
            _visitar(hijo)

    for fila in filas:
        _visitar(fila)
    return saldos


def _params_base(**extra):
    base = {
        "periodo_inicial[anio]": 2024,
        "periodo_inicial[mes]": 6,
        "periodo_final[anio]": 2024,
        "periodo_final[mes]": 6,
        "presentacion": "T",
    }
    base.update(extra)
    return base


@pytest.fixture
def periodo_2024_06(db):
    return PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO)


@pytest.fixture
def arbol_estado_resultados(periodo_2024_06, admin):
    ingresos = PlanDeCuentasFactory(
        cuenta_contable="4",
        descripcion="Ingresos",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
    )
    gastos = PlanDeCuentasFactory(
        cuenta_contable="5",
        descripcion="Gastos",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
    )
    costos_ventas = PlanDeCuentasFactory(
        cuenta_contable="6",
        descripcion="Costos de ventas",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
    )
    costos_prod = PlanDeCuentasFactory(
        cuenta_contable="7",
        descripcion="Costos de producción",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
    )
    activo = PlanDeCuentasFactory(
        cuenta_contable="1",
        descripcion="Activo",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
    )
    detalle_ingreso = PlanDeCuentasFactory(
        cuenta_contable="413505",
        descripcion="Ingreso operacional",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=ingresos,
    )
    detalle_gasto = PlanDeCuentasFactory(
        cuenta_contable="519505",
        descripcion="Gasto administrativo",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=gastos,
    )
    detalle_costo_v = PlanDeCuentasFactory(
        cuenta_contable="613505",
        descripcion="Costo mercancía",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=costos_ventas,
    )
    detalle_costo_p = PlanDeCuentasFactory(
        cuenta_contable="710505",
        descripcion="Mano de obra",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=costos_prod,
    )
    detalle_activo = PlanDeCuentasFactory(
        cuenta_contable="110505",
        descripcion="Caja",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=activo,
    )
    _movimiento(admin, detalle_ingreso, 2024, 6, credito="5000")
    _movimiento(admin, detalle_gasto, 2024, 6, debito="1200")
    _movimiento(admin, detalle_costo_v, 2024, 6, debito="800")
    _movimiento(admin, detalle_costo_p, 2024, 6, debito="300")
    _movimiento(admin, detalle_activo, 2024, 6, debito="9999")
    return {
        "ingresos": ingresos,
        "gastos": gastos,
        "costos_ventas": costos_ventas,
        "costos_prod": costos_prod,
    }


@pytest.mark.django_db
def test_estado_resultados_json_basico(api_client, admin, arbol_estado_resultados):
    api_client.force_authenticate(user=admin)
    resp = api_client.get(URL_ESTADO, _params_base())
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert "filas" in data
    assert len(data["filas"]) == 4
    cuentas = {f["cuenta"] for f in data["filas"]}
    assert cuentas == {"4", "5", "6", "7"}
    assert "1" not in cuentas
    assert data["grafica"]["ingresos"] == -5000.0
    assert data["grafica"]["gastos"] == 1200.0
    # UTILIDAD = ingresos − gastos − costos (clases 4−5−6−7)
    assert data["utilidad"] == float(
        Decimal("5000") - Decimal("1200") - Decimal("800") - Decimal("300")
    )


@pytest.mark.django_db
def test_estado_resultados_utilidad_clases_4_menos_5_6_7(
    api_client, admin, periodo_2024_06
):
    """Utilidad = clase 4 − 5 − 6 − 7 (saldo acumulado por mayor, no débitos−créditos)."""
    ingresos = PlanDeCuentasFactory(
        cuenta_contable="4",
        descripcion="Ingresos",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
    )
    gastos = PlanDeCuentasFactory(
        cuenta_contable="5",
        descripcion="Gastos",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
    )
    costos = PlanDeCuentasFactory(
        cuenta_contable="6",
        descripcion="Costos",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
    )
    det_ing = PlanDeCuentasFactory(
        cuenta_contable="413505",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=ingresos,
    )
    det_gas = PlanDeCuentasFactory(
        cuenta_contable="519505",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=gastos,
    )
    det_cos = PlanDeCuentasFactory(
        cuenta_contable="613505",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=costos,
    )
    _movimiento(admin, det_ing, 2024, 6, credito="2800000")
    _movimiento(admin, det_gas, 2024, 6, debito="100000")
    _movimiento(admin, det_cos, 2024, 6, debito="521000")

    api_client.force_authenticate(user=admin)
    resp = api_client.get(URL_ESTADO, _params_base())
    data = resp.json()["data"]

    assert data["grafica"]["ingresos"] == -2800000.0
    assert data["grafica"]["gastos"] == 100000.0
    assert data["grafica"]["costos_ventas"] == 521000.0
    assert data["utilidad"] == 2179000.0


@pytest.mark.django_db
def test_estado_resultados_oculta_saldos_cero(api_client, admin, periodo_2024_06):
    api_client.force_authenticate(user=admin)
    ingresos = PlanDeCuentasFactory(
        cuenta_contable="4",
        descripcion="Ingresos",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
    )
    detalle = PlanDeCuentasFactory(
        cuenta_contable="413505",
        descripcion="Sin saldo",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=ingresos,
    )
    resp = api_client.get(URL_ESTADO, _params_base(mostrar_saldos_cero="false"))
    assert resp.status_code == 200
    assert resp.json()["data"]["filas"] == []


@pytest.mark.django_db
def test_estado_resultados_mayor_con_hijas_opuestas_se_muestra(
    api_client, admin, periodo_2024_06
):
    api_client.force_authenticate(user=admin)
    gastos = PlanDeCuentasFactory(
        cuenta_contable="5",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
    )
    grupo = PlanDeCuentasFactory(
        cuenta_contable="51",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=gastos,
    )
    detalle_a = PlanDeCuentasFactory(
        cuenta_contable="519505",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=grupo,
    )
    detalle_b = PlanDeCuentasFactory(
        cuenta_contable="519506",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=grupo,
    )
    _movimiento(admin, detalle_a, 2024, 6, debito="100")
    _movimiento(admin, detalle_b, 2024, 6, credito="100")

    resp = api_client.get(URL_ESTADO, _params_base(mostrar_saldos_cero="false"))
    raiz = next(f for f in resp.json()["data"]["filas"] if f["cuenta"] == "5")
    cuentas_hijas = {h["cuenta"] for h in raiz["hijos"]}
    assert "51" in cuentas_hijas


@pytest.mark.django_db
@pytest.mark.parametrize("clase", ["4", "5", "6", "7"])
def test_estado_resultados_saldos_coinciden_balance_prueba_por_clase(
    api_client, admin, periodo_2024_06, clase
):
    """Todas las cuentas visibles de clases 4-7 deben coincidir entre ER y balance de prueba."""
    PeriodoFactory(anio=2024, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    arbol = {
        "4": ("413505", "creditos"),
        "5": ("519505", "debitos"),
        "6": ("613505", "debitos"),
        "7": ("710505", "debitos"),
    }
    codigo_detalle, tipo_mov = arbol[clase]
    raiz = PlanDeCuentasFactory(
        cuenta_contable=clase,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
    )
    detalle = PlanDeCuentasFactory(
        cuenta_contable=codigo_detalle,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=raiz,
    )
    if tipo_mov == "creditos":
        _movimiento(admin, detalle, 2024, 5, credito="2950000")
        _movimiento(admin, detalle, 2024, 6, credito="5895000")
    else:
        _movimiento(admin, detalle, 2024, 5, debito="1200000")
        _movimiento(admin, detalle, 2024, 6, debito="800000")

    params = _params_base(clase=clase, mostrar_saldos_cero="true")
    api_client.force_authenticate(user=admin)
    er = api_client.get(URL_ESTADO, params)
    bp = api_client.get(URL_BALANCE, params)
    assert er.status_code == 200
    assert bp.status_code == 200

    er_saldos = _map_saldos_filas(er.json()["data"]["filas"])
    bp_saldos = _map_saldos_filas(bp.json()["data"]["filas"])
    assert er_saldos == bp_saldos

    qd = QueryDict(mutable=True)
    for key, value in params.items():
        qd[key] = str(value)
    er_params = EstadoResultadosService.params_desde_query(qd)
    filas, grafica, _ = InformeContableSaldosService.calcular_estado_resultados(
        er_params
    )
    bp_datos = BalancePruebaService.calcular_datos(
        BalancePruebaService._parse_params(qd)
    )
    assert _map_saldos_filas(filas) == _map_saldos_filas(bp_datos["filas"])

    saldo_raiz = float(_fila_por_cuenta(filas, clase).saldo_final)
    claves_grafica = {
        "4": "ingresos",
        "5": "gastos",
        "6": "costos_ventas",
        "7": "costos_produccion",
    }
    assert float(grafica[claves_grafica[clase]]) == saldo_raiz


@pytest.mark.django_db
def test_estado_resultados_filtro_clase_solo_gastos(
    api_client, admin, arbol_estado_resultados
):
    api_client.force_authenticate(user=admin)
    resp = api_client.get(URL_ESTADO, _params_base(clase="5"))
    assert resp.status_code == 200
    data = resp.json()["data"]
    cuentas = {f["cuenta"] for f in data["filas"]}
    assert cuentas == {"5"}
    assert data["filtros"]["clase"] == "Gastos"
    assert data["grafica"]["ingresos"] == 0.0
    assert data["grafica"]["gastos"] == 1200.0


@pytest.mark.django_db
def test_estado_resultados_clase_invalida(api_client, admin, arbol_estado_resultados):
    api_client.force_authenticate(user=admin)
    resp = api_client.get(URL_ESTADO, _params_base(clase="1"))
    assert resp.status_code == 400
    assert resp.json()["errors"][0]["field"] == "clase"


@pytest.mark.django_db
def test_estado_resultados_sin_permiso(api_client, arbol_estado_resultados):
    usuario = UserFactory()
    api_client.force_authenticate(user=usuario)
    resp = api_client.get(URL_ESTADO, _params_base())
    assert resp.status_code == 403
    assert resp.json()["errors"][0]["code"] == "INFCTFINAN_001"


@pytest.mark.django_db
def test_estado_resultados_pdf_y_excel(api_client, admin, arbol_estado_resultados):
    api_client.force_authenticate(user=admin)
    pdf = api_client.get(URL_ESTADO, _params_base(formato="pdf"))
    assert pdf.status_code == 200
    assert pdf["Content-Type"] == "application/pdf"
    contenido_pdf = b"".join(pdf.streaming_content)
    assert len(contenido_pdf) > 500

    xlsx = api_client.get(URL_ESTADO, _params_base(formato="excel"))
    assert xlsx.status_code == 200
    assert "spreadsheetml" in xlsx["Content-Type"]
    assert len(xlsx.content) > 500


@pytest.mark.django_db
def test_estado_resultados_pdf_incluye_firmas_configuradas(
    api_client, admin, arbol_estado_resultados
):
    from django.template.loader import render_to_string

    from ewoa.core.models.configuracion_general import ConfiguracionGeneral

    ConfiguracionGeneral.objects.update_or_create(
        configuracion="representante_legal_nombre",
        defaults={"valor_texto": "Ana Estado Resultados"},
    )
    ConfiguracionGeneral.objects.update_or_create(
        configuracion="contador_nombre",
        defaults={"valor_texto": "Luis Contador ER"},
    )

    api_client.force_authenticate(user=admin)
    from ewoa.contabilidad.services.estado_resultados_service import (
        EstadoResultadosService,
    )

    contexto = EstadoResultadosService.build_report_context(
        admin,
        _params_base(incluir_firmas="true"),
    )
    html = render_to_string("pdf_templates/estado_resultados.html", contexto)

    assert contexto["incluir_firmas"] is True
    assert (
        contexto["firmas"]["representante_legal"]["nombre"] == "Ana Estado Resultados"
    )
    assert "Ana Estado Resultados" in html
    assert "Luis Contador ER" in html
    assert "Representante legal" in html


@pytest.mark.skipif(
    os.environ.get("GUARDAR_INFORMES_MUESTRA") != "1",
    reason="Solo genera muestras con GUARDAR_INFORMES_MUESTRA=1",
)
@pytest.mark.django_db
def test_estado_resultados_export_muestra(api_client, admin, arbol_estado_resultados):
    api_client.force_authenticate(user=admin)
    destino = Path("tmp/informes_muestra/estado_resultados")
    destino.mkdir(parents=True, exist_ok=True)

    for presentacion in ("T", "D"):
        pdf = api_client.get(
            URL_ESTADO,
            _params_base(
                formato="pdf", presentacion=presentacion, incluir_firmas="true"
            ),
        )
        (destino / f"estado_resultados_{presentacion}.pdf").write_bytes(
            b"".join(pdf.streaming_content)
        )

        xlsx = api_client.get(
            URL_ESTADO,
            _params_base(
                formato="excel", presentacion=presentacion, incluir_firmas="true"
            ),
        )
        (destino / f"estado_resultados_{presentacion}.xlsx").write_bytes(xlsx.content)

    assert (destino / "estado_resultados_T.pdf").stat().st_size > 0
