"""Query IA alineado al PDF y mensajes sin detalle técnico."""

import pytest

from ewoa.ia.errors.errores_ia import (
    IaInformeAnalisisInvalidoError,
    IaMicroservicioError,
    MENSAJE_ANALISIS_MOTOR,
    MENSAJE_ANALISIS_SIN_DATOS,
)
from ewoa.ia.services.informe_ia_resolver.contexto_datos import contexto_a_datos_ia
from ewoa.ia.services.informe_ia_resolver.handlers import INFORME_IA_HANDLERS
from ewoa.ia.services.informe_ia_resolver.request_adapter import (
    filtros_a_querydict,
)
from ewoa.utils.request_parsers import parse_bodegas_ids_param
from ewoa.ia.services.informe_ia_resolver.resolver import InformeIaDatosResolver


def test_querydict_aplana_periodo_y_alias():
    query = filtros_a_querydict(
        {
            "periodoInicial": {"anio": 2026, "mes": 3, "title": "Mar"},
            "periodo_final": {"anio": 2026, "mes": 10},
            "bodegaIds": [1, 2],
            "cuentaContableIds": [9],
            "tipoDocumentoIds": [4],
            "condicionValor": {"condicional": "entre", "valorMinimo": 10},
        }
    )
    assert query["periodo_inicial[anio]"] == "2026"
    assert query["periodo_inicial[mes]"] == "3"
    assert "periodo_inicial[title]" not in query
    assert query["periodo_final[anio]"] == "2026"
    assert query["bodegas"] == "1,2"
    assert parse_bodegas_ids_param(query) == [1, 2]
    assert query["cuenta_contable"] == "9"
    assert query["tipo_documento"] == "4"
    assert query["condicion_valor[condicional]"] == "entre"
    assert query["condicion_valor[valor_minimo]"] == "10"


def test_contexto_kardex_periodos_y_saldos():
    datos = contexto_a_datos_ia(
        {
            "producto": {"codigo": "GAS-PER-400", "descripcion": "Gaseosa"},
            "saldo_inicial": -2,
            "saldo_final": -2,
            "total_entradas": 0,
            "total_salidas": 0,
            "total_transacciones": 0,
            "periodos": [],
        }
    )
    assert datos["totales"]["saldo_inicial"] == -2
    assert "GAS-PER-400" in datos["texto_resumen"]

    con_movs = contexto_a_datos_ia(
        {
            "saldo_inicial": 0,
            "total_entradas": 0,
            "total_salidas": 2,
            "periodos": [
                {
                    "anio": 2026,
                    "mes": 9,
                    "movimientos": [{"fecha": "2026/09/29", "salida": 1}],
                }
            ],
        }
    )
    assert con_movs["total_filas"] == 1
    assert con_movs["filas"][0][0] == 2026


def test_contexto_tirillas_ctx_y_grupos():
    tirillas = contexto_a_datos_ia({"tirillas": [{"fecha": "2026-01-01"}]})
    assert tirillas["filas"]
    assert tirillas["total_filas"] == 1

    clientes = contexto_a_datos_ia(
        {
            "ctx": {
                "clientes": [
                    {"tercero": "Ana", "facturas": [{"saldo": 12}]},
                ]
            },
            "filename_pdf": "x.pdf",
        }
    )
    assert clientes["filas"]

    grupos = contexto_a_datos_ia(
        {
            "por_grupo": [
                {
                    "grupo_descripcion": "Cocina",
                    "productos": [{"producto": "Sopa"}],
                }
            ],
            "totales_generales": {"ordenes": 2},
        }
    )
    assert grupos["filas"]
    assert grupos["totales"]["ordenes"] == 2


def test_resolver_oculta_excepcion(monkeypatch):
    def _boom(_request, _user, _filtros):
        raise ValueError("periodo_inicial[anio] secret-stack")

    monkeypatch.setitem(
        INFORME_IA_HANDLERS,
        "ctb_estado_resultados",
        _boom,
    )
    with pytest.raises(IaInformeAnalisisInvalidoError) as exc:
        InformeIaDatosResolver.resolver(
            request=None,
            user=None,
            informe_codigo="ctb_estado_resultados",
            filtros={},
        )
    mensaje = exc.value.detail["errors"][0]["message"]
    assert mensaje == MENSAJE_ANALISIS_SIN_DATOS
    assert "secret-stack" not in mensaje
    assert "ValueError" not in mensaje


def test_ia_005_no_expone_motivo_tecnico():
    error = IaMicroservicioError(motivo="HTTPSConnectionPool timeout 10.1.1.1")
    mensaje = error.detail["errors"][0]["message"]
    assert mensaje == MENSAJE_ANALISIS_MOTOR
    assert "10.1.1.1" not in mensaje
