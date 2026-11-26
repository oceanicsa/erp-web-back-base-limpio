"""Archivo plano Anexo Técnico 2 v30, registros 01 y 02."""

from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from ewoa.nomina.models import (
    EstadoNominaChoices,
    NominaConcepto,
    NominaConceptoCalculado,
    NominaDetalle,
    NominaEncabezado,
    PilaPlanilla,
    ValorLey,
)
from ewoa.nomina.services.pila.archivo import (
    _SPEC_REG01,
    _SPEC_REG02,
    _SPEC_TIPO1,
    LARGO_REG_01,
    LARGO_REG_02,
    LARGO_TIPO1,
    DatosAportante,
    LineaCotizante,
    PlanillaArchivo,
    _numero,
    armar_archivo_tipo1,
    armar_archivo_tipo2,
    armar_registro_01,
    armar_registro_02,
    validar_archivo_tipo2,
)
from ewoa.nomina.services.pila.exportar import ExportadorPila, tipo_documento_pila
from ewoa.nomina.services.pila.generador import PilaGenerador
from ewoa.nomina.tests.conftest import (
    crear_contrato,
    crear_empleado,
    grant_nomina_permissions,
)
from ewoa.nomina.tests.helpers_liquidacion import seed_conceptos_d2


def _aportes(detalle, montos: dict[str, str]) -> None:
    seed_conceptos_d2()
    for codigo, valor in montos.items():
        concepto = NominaConcepto.objects.get(codigo=codigo)
        NominaConceptoCalculado.objects.create(
            detalle=detalle,
            concepto=concepto,
            codigo=codigo,
            nombre=concepto.nombre,
            tipo=concepto.tipo,
            clase=concepto.clase,
            valor=valor,
        )


def _linea() -> LineaCotizante:
    return LineaCotizante(
        secuencia=1,
        tipo_documento="CC",
        identificacion="123456789",
        tipo_cotizante="01",
        departamento="11",
        municipio="001",
        apellido1="Ruiz",
        nombre1="Ana",
        dias_pension=30,
        dias_salud=30,
        dias_riesgos=30,
        dias_ccf=30,
        salario_basico=Decimal("2000000"),
        ibc=Decimal("2000000"),
        tarifa_pension=Decimal("16"),
        cotizacion_pension=Decimal("320000"),
        tarifa_salud=Decimal("12.5"),
        cotizacion_salud=Decimal("250000"),
        tarifa_arl=Decimal("0.522"),
        cotizacion_arl=Decimal("10400"),
        tarifa_ccf=Decimal("4"),
        cotizacion_ccf=Decimal("80000"),
        tarifa_sena=Decimal("2"),
        cotizacion_sena=Decimal("40000"),
        tarifa_icbf=Decimal("3"),
        cotizacion_icbf=Decimal("60000"),
        ibc_parafiscales=Decimal("2000000"),
    )


def _trozo(linea: str, spec, campo: int) -> str:
    inicio = sum(largo for largo, _ in spec[: campo - 1])
    largo = spec[campo - 1][0]
    return linea[inicio : inicio + largo]


def test_tipo_documento_dian_se_escribe_como_pila():
    assert tipo_documento_pila("13") == "CC"
    assert tipo_documento_pila("22") == "CE"
    assert tipo_documento_pila("99") == "CC"


def test_periodos_de_pago_separan_salud_del_resto():
    planilla = PlanillaArchivo(
        anio=2026,
        mes=12,
        aportante=DatosAportante("Oceanic SAS", "900123456", "7"),
    )
    fila = armar_registro_01(planilla)
    assert _trozo(fila, _SPEC_REG01, 15) == "2026-12"
    assert _trozo(fila, _SPEC_REG01, 16) == "2027-01"


def test_archivo_tipo2_solo_trae_01_y_02_con_el_ancho_del_anexo():
    aportante = DatosAportante("Oceanic SAS", "900123456", "7")
    planilla = PlanillaArchivo(
        anio=2026, mes=10, aportante=aportante, lineas=[_linea(), _linea()]
    )
    planilla.lineas[1].secuencia = 2

    tipo1 = armar_archivo_tipo1(aportante)
    tipo2 = armar_archivo_tipo2(planilla)
    filas = tipo2.splitlines()

    assert len(tipo1) == LARGO_TIPO1
    assert _trozo(tipo1, _SPEC_TIPO1, 10) == "U"
    assert _trozo(tipo1, _SPEC_TIPO1, 7) == "B"
    assert _trozo(tipo1, _SPEC_TIPO1, 11).strip() == ""
    assert _trozo(filas[0], _SPEC_REG01, 15) == "2026-10"
    assert _trozo(filas[0], _SPEC_REG01, 16) == "2026-11"
    assert _trozo(filas[1], _SPEC_REG02, 3) == "CC"
    assert _trozo(filas[1], _SPEC_REG02, 50) == _trozo(filas[1], _SPEC_REG02, 47)
    assert filas[0].startswith("01")
    assert len(filas[0]) == LARGO_REG_01
    assert all(fila.startswith("02") for fila in filas[1:])
    assert all(len(fila) == LARGO_REG_02 for fila in filas[1:])
    assert not any(fila.startswith("03") for fila in filas)
    assert validar_archivo_tipo2(tipo2) == []
    assert armar_registro_02(_linea())[505] == "N"


def test_campo_30_escribe_los_dias_de_incapacidad_laboral():
    laboral = _linea()
    laboral.dias_irp = 5
    comun = _linea()
    comun.incapacidad = True

    assert _trozo(armar_registro_02(laboral), _SPEC_REG02, 30) == "05"
    assert _trozo(armar_registro_02(laboral), _SPEC_REG02, 25).strip() == ""
    assert _trozo(armar_registro_02(comun), _SPEC_REG02, 25) == "X"
    assert _trozo(armar_registro_02(comun), _SPEC_REG02, 30) == "00"


def test_campo_27_escribe_x_o_l():
    vacaciones = _linea()
    vacaciones.marca_vac_lr = "X"
    remunerada = _linea()
    remunerada.marca_vac_lr = "L"

    assert _trozo(armar_registro_02(vacaciones), _SPEC_REG02, 27) == "X"
    assert _trozo(armar_registro_02(remunerada), _SPEC_REG02, 27) == "L"
    assert _trozo(armar_registro_02(_linea()), _SPEC_REG02, 27).strip() == ""


def test_validador_rechaza_un_total_del_operador():
    fila = "03" + ("0" * (LARGO_REG_02 - 2))
    errores = validar_archivo_tipo2("01" + (" " * (LARGO_REG_01 - 2)) + "\n" + fila)
    assert any("03" in error for error in errores)


@pytest.mark.django_db
def test_exportar_planilla_liquidada(nomina_user, contrato_catalogos, monkeypatch):
    user = grant_nomina_permissions(nomina_user, "liquidar")
    empleado = crear_empleado(user, "1212121212")
    empleado.tipo_identificacion.codigo_dian = "13"
    empleado.tipo_identificacion.save(update_fields=["codigo_dian"])
    crear_contrato(user, empleado, contrato_catalogos, fecha_ingreso=date(2026, 1, 1))
    encabezado = NominaEncabezado.objects.create(
        tipo_nomina=contrato_catalogos["tipo_nomina"],
        nombre="Octubre",
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 30),
        estado=EstadoNominaChoices.LIQUIDADA,
    )
    detalle = NominaDetalle.objects.create(
        encabezado=encabezado,
        empleado=empleado,
        estado=EstadoNominaChoices.LIQUIDADA,
        dias_netos=Decimal("30"),
        devengado_salarial=Decimal("2000000"),
        ibc_empleado=Decimal("2000000"),
        bases_liquidacion={"aportes": {"fsp": "0"}, "exonerado": False},
    )
    _aportes(
        detalle,
        {
            "SALUD_EMP": "80000",
            "PENSION_EMP": "80000",
            "SALUD_PAT": "170000",
            "PENSION_PAT": "240000",
            "ARL": "10440",
            "SENA": "40000",
            "ICBF": "60000",
            "CCF": "80000",
        },
    )
    for codigo, valor in (
        (ValorLey.Codigo.SMLV, "1423500"),
        (ValorLey.Codigo.PCT_PENSION_EMPLEADO, "4"),
        (ValorLey.Codigo.PCT_PENSION_EMPLEADOR, "12"),
        (ValorLey.Codigo.PCT_SALUD_EMPLEADO, "4"),
        (ValorLey.Codigo.PCT_SALUD_EMPLEADOR, "8.5"),
        (ValorLey.Codigo.PCT_CCF, "4"),
        (ValorLey.Codigo.PCT_SENA, "2"),
        (ValorLey.Codigo.PCT_ICBF, "3"),
    ):
        ValorLey.objects.update_or_create(
            codigo=codigo,
            fecha=date(2026, 1, 1),
            defaults={"valor": valor, "activo": True},
        )
    monkeypatch.setattr(
        "ewoa.nomina.services.pila.exportar.get_current_empresa",
        lambda: SimpleNamespace(nit="900123456-7", razon_social="Oceanic SAS"),
    )

    planilla = PilaGenerador.generar(user, anio=2026, mes=10)
    planilla = PilaGenerador.liquidar(user, planilla.pk)
    tipo1, tipo2 = ExportadorPila.archivos(planilla)
    filas = tipo2.splitlines()

    assert len(tipo1) == LARGO_TIPO1
    assert _trozo(tipo1, _SPEC_TIPO1, 10) == "U"
    assert _trozo(filas[0], _SPEC_REG01, 15) == "2026-10"
    assert _trozo(filas[0], _SPEC_REG01, 16) == "2026-11"
    assert _trozo(filas[1], _SPEC_REG02, 3) == "CC"
    assert filas[0].startswith("01")
    assert all(fila.startswith("02") for fila in filas[1:])
    assert not any(fila.startswith("03") for fila in filas)
    assert filas[1][505] == "N"
    assert PilaPlanilla.objects.get(pk=planilla.pk).detalles.get(
        es_linea_base=True
    ).ibc_calculado == Decimal("2000000")


@pytest.mark.django_db
def test_archivo_marca_al_exonerado(nomina_user, contrato_catalogos, monkeypatch):
    user = grant_nomina_permissions(nomina_user, "liquidar")
    empleado = crear_empleado(user, "1313131313")
    crear_contrato(user, empleado, contrato_catalogos, fecha_ingreso=date(2026, 1, 1))
    encabezado = NominaEncabezado.objects.create(
        tipo_nomina=contrato_catalogos["tipo_nomina"],
        nombre="Octubre exonerado",
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 30),
        estado=EstadoNominaChoices.LIQUIDADA,
    )
    detalle = NominaDetalle.objects.create(
        encabezado=encabezado,
        empleado=empleado,
        estado=EstadoNominaChoices.LIQUIDADA,
        dias_netos=Decimal("30"),
        devengado_salarial=Decimal("2000000"),
        ibc_empleado=Decimal("2000000"),
        bases_liquidacion={"exonerado": True},
    )
    _aportes(
        detalle,
        {
            "SALUD_EMP": "80000",
            "PENSION_EMP": "80000",
            "SALUD_PAT": "0",
            "PENSION_PAT": "240000",
            "ARL": "10440",
            "SENA": "0",
            "ICBF": "0",
            "CCF": "80000",
        },
    )
    for codigo, valor in (
        (ValorLey.Codigo.SMLV, "1423500"),
        (ValorLey.Codigo.PCT_PENSION_EMPLEADO, "4"),
        (ValorLey.Codigo.PCT_PENSION_EMPLEADOR, "12"),
        (ValorLey.Codigo.PCT_SALUD_EMPLEADO, "4"),
        (ValorLey.Codigo.PCT_SALUD_EMPLEADOR, "8.5"),
        (ValorLey.Codigo.PCT_CCF, "4"),
        (ValorLey.Codigo.PCT_SENA, "2"),
        (ValorLey.Codigo.PCT_ICBF, "3"),
    ):
        ValorLey.objects.update_or_create(
            codigo=codigo,
            fecha=date(2026, 1, 1),
            defaults={"valor": valor, "activo": True},
        )
    monkeypatch.setattr(
        "ewoa.nomina.services.pila.exportar.get_current_empresa",
        lambda: SimpleNamespace(nit="900123456-7", razon_social="Oceanic SAS"),
    )

    planilla = PilaGenerador.liquidar(
        user, PilaGenerador.generar(user, anio=2026, mes=10).pk
    )
    _, tipo2 = ExportadorPila.archivos(planilla)
    fila = tipo2.splitlines()[1]
    assert fila[505] == "S"


def test_numero_no_recorta_un_valor_que_no_cabe():
    with pytest.raises(ValueError):
        _numero("12345678901", 9)
