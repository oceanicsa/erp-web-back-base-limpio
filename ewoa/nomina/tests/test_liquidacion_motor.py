"""Pruebas de LiquidacionMotorV1 y API técnica D2."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from ewoa.contabilidad.models.uvt import Uvt
from ewoa.nomina.errors.errores_nomina import (
    NominaNotFoundError,
    NominaValidationError,
    NominaValorLeyFaltanteError,
)
from ewoa.nomina.models import (
    EstadoContratoChoices,
    EstadoNominaChoices,
    NominaConcepto,
    NominaConceptoCalculado,
    NominaDetalle,
    NominaEmpresaConfig,
    NominaNovedad,
    NominaNovedadPila,
    SueldoEmpleado,
    TablaRangoLey,
    TipoNovedadPila,
    ValorLey,
)
from ewoa.nomina.models.contrato import TipoSalarioChoices
from ewoa.nomina.services.liquidacion_service import LiquidacionService
from ewoa.nomina.services.motor.selector import TablaRangoSelector
from ewoa.nomina.tests.conftest import (
    crear_contrato,
    crear_empleado,
    grant_nomina_permissions,
)
from ewoa.nomina.tests.factories import TipoNominaFactory
from ewoa.nomina.tests.helpers_liquidacion import (
    seed_catalogos_liquidacion,
    seed_conceptos_novedades_d3,
    seed_festivo,
    seed_retencion,
)
from ewoa.users.tests.factories import UserFactory

PERIODO = (date(2026, 9, 1), date(2026, 9, 30))
URL_LIQUIDAR = "/api/nomina/liquidaciones/empleado/"


def _grant_liquidar(user):
    grant_nomina_permissions(
        user,
        "liquidar",
        "reabrir",
        "view_nominaencabezado",
        "view_nominadetalle",
        "add_nominaconcepto",
        "view_nominaconcepto",
    )
    return user


def _concepto_devengo(codigo: str, nombre: str, *, salarial: bool = True):
    concepto, _ = NominaConcepto.objects.update_or_create(
        codigo=codigo,
        defaults={
            "nombre": nombre,
            "descripcion": nombre,
            "tipo": NominaConcepto.Tipo.DEVENGO,
            "clase": NominaConcepto.Clase.EMPLEADO,
            "salarial": salarial,
            "afecta_ibc": salarial,
            "tipo_valor": NominaConcepto.TipoValor.CANTIDAD,
            "es_sistema": True,
            "emite_d2": False,
            "activo": True,
        },
    )
    return concepto


def _lineas_por_codigo(detalle: NominaDetalle) -> dict[str, Decimal]:
    return {
        row.codigo: Decimal(row.valor) for row in detalle.conceptos_calculados.all()
    }


def _selects(captura, tabla: str) -> list[str]:
    return [
        consulta["sql"]
        for consulta in captura.captured_queries
        if tabla in consulta["sql"]
        and consulta["sql"].lstrip().upper().startswith("SELECT")
    ]


def _selects_exactos(captura, tabla: str) -> list[str]:
    marca = f'FROM "{tabla}"'
    return [sql for sql in _selects(captura, tabla) if marca in sql]


@pytest.fixture
def catalogos_mensual(contrato_catalogos):
    contrato_catalogos["tipo_nomina"] = TipoNominaFactory(
        descripcion="Administración test",
        numero_periodos_mes=1,
    )
    return contrato_catalogos


@pytest.fixture
def usuario_liquida(nomina_user):
    return _grant_liquidar(nomina_user)


@pytest.mark.django_db
class TestLiquidacionMotorV1:
    def test_mensual_con_auxilio_e_ibc(self, usuario_liquida, catalogos_mensual):
        seed_catalogos_liquidacion()
        empleado = crear_empleado(usuario_liquida, "100200300")
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1500000.00"),
        )

        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=PERIODO[0],
            fecha_fin=PERIODO[1],
        )

        lineas = _lineas_por_codigo(detalle)
        assert detalle.dias_netos == Decimal("30")
        assert lineas["SALARIO"] == Decimal("1500000.00")
        assert lineas["AUX_TRANSPORTE"] == Decimal("200000")
        assert detalle.ibc_empleado == Decimal("1500000.00")
        assert lineas["SALUD_EMP"] == Decimal("60000.00")
        assert lineas["PENSION_EMP"] == Decimal("60000.00")
        assert "FSP" not in lineas
        assert "RETEFUENTE" not in lineas
        assert detalle.neto == Decimal("1580000.00")
        assert detalle.bases_liquidacion["exoneracion_114_1"] is False
        assert detalle.estado == EstadoNominaChoices.LIQUIDADA

    def test_quincena_completa_prorratea_sobre_30(
        self, usuario_liquida, contrato_catalogos
    ):
        seed_catalogos_liquidacion()
        tipo = TipoNominaFactory(
            descripcion="Operativa quincenal test",
            numero_periodos_mes=2,
        )
        catalogos = {**contrato_catalogos, "tipo_nomina": tipo}
        empleado = crear_empleado(usuario_liquida, "900100200")
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos,
            salario_basico=Decimal("2000000.00"),
        )
        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=date(2026, 10, 1),
            fecha_fin=date(2026, 10, 15),
            tipo_nomina_id=tipo.pk,
        )
        lineas = _lineas_por_codigo(detalle)
        assert detalle.dias_netos == Decimal("15")
        assert lineas["SALARIO"] == Decimal("1000000.00")
        assert lineas["AUX_TRANSPORTE"] == Decimal("100000.00")
        assert detalle.ibc_empleado == Decimal("1000000.00")
        assert lineas["SALUD_EMP"] == Decimal("40000.00")
        assert lineas["PENSION_EMP"] == Decimal("40000.00")

    def test_festivo_no_resta_dias_netos(self, usuario_liquida, contrato_catalogos):
        seed_catalogos_liquidacion()
        seed_festivo(date(2026, 10, 12), "Día de la Raza")
        mensual = TipoNominaFactory(
            descripcion="Mensual festivo",
            numero_periodos_mes=1,
        )
        quincenal = TipoNominaFactory(
            descripcion="Quincenal festivo",
            numero_periodos_mes=2,
        )
        mes = {**contrato_catalogos, "tipo_nomina": mensual}
        quincena = {**contrato_catalogos, "tipo_nomina": quincenal}
        empleado_mes = crear_empleado(
            usuario_liquida, "900100280", nombre1="Marta", apellido1="Festivo"
        )
        empleado_q = crear_empleado(
            usuario_liquida, "900100281", nombre1="Nora", apellido1="Quincena"
        )
        crear_contrato(
            usuario_liquida,
            empleado_mes,
            mes,
            salario_basico=Decimal("1500000.00"),
        )
        crear_contrato(
            usuario_liquida,
            empleado_q,
            quincena,
            salario_basico=Decimal("1500000.00"),
        )

        detalle_mes = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado_mes.pk,
            fecha_inicio=date(2026, 10, 1),
            fecha_fin=date(2026, 10, 31),
            tipo_nomina_id=mensual.pk,
        )
        detalle_q = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado_q.pk,
            fecha_inicio=date(2026, 10, 1),
            fecha_fin=date(2026, 10, 15),
            tipo_nomina_id=quincenal.pk,
        )

        assert detalle_mes.dias_netos == Decimal("30")
        assert detalle_q.dias_netos == Decimal("15")

    def test_incapacidad_pila_parte_el_salario_y_no_los_dias_netos(
        self, usuario_liquida, catalogos_mensual
    ):
        seed_catalogos_liquidacion()
        seed_festivo(date(2026, 10, 12), "Raza en incapacidad")
        _concepto_devengo("INCAPACIDAD_COMUN", "Incapacidad común")
        _concepto_devengo("INCAPACIDAD_LABORAL", "Incapacidad laboral")
        empleado = crear_empleado(
            usuario_liquida, "900100290", nombre1="Iris", apellido1="Incapaz"
        )
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("3000000.00"),
        )
        tipo = TipoNovedadPila.objects.create(codigo="INC", descripcion="Incapacidad")
        NominaNovedadPila.objects.create(
            tipo=tipo,
            empleado=empleado,
            anio=2026,
            mes=10,
            fecha_inicio=date(2026, 10, 1),
            fecha_fin=date(2026, 10, 10),
            dias=10,
        )

        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=date(2026, 10, 1),
            fecha_fin=date(2026, 10, 31),
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
        )

        lineas = _lineas_por_codigo(detalle)
        assert detalle.dias_netos == Decimal("30")
        assert lineas["SALARIO"] == Decimal("2000000")
        assert lineas["INCAPACIDAD_COMUN"] == Decimal("666700")

    def test_febrero_completo_de_incapacidad_no_paga_salario(
        self, usuario_liquida, catalogos_mensual
    ):
        seed_catalogos_liquidacion()
        _concepto_devengo("INCAPACIDAD_COMUN", "Incapacidad febrero")
        empleado = crear_empleado(
            usuario_liquida, "900100294", nombre1="Febe", apellido1="Febrero"
        )
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("3000000.00"),
        )
        tipo = TipoNovedadPila.objects.create(codigo="INC", descripcion="Febrero")
        NominaNovedadPila.objects.create(
            tipo=tipo,
            empleado=empleado,
            anio=2026,
            mes=2,
            fecha_inicio=date(2026, 2, 1),
            fecha_fin=date(2026, 2, 28),
            dias=28,
        )
        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=date(2026, 2, 1),
            fecha_fin=date(2026, 2, 28),
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
        )
        lineas = _lineas_por_codigo(detalle)
        assert detalle.dias_netos == Decimal("30")
        assert lineas["SALARIO"] == Decimal("0")
        assert lineas["INCAPACIDAD_COMUN"] == Decimal("2000100")

    def test_febrero_sin_el_ultimo_dia_deja_la_cola_comercial(
        self, usuario_liquida, catalogos_mensual
    ):
        seed_catalogos_liquidacion()
        _concepto_devengo("INCAPACIDAD_COMUN", "Incapacidad hasta el 27")
        empleado = crear_empleado(
            usuario_liquida, "900100295", nombre1="Felipe", apellido1="Cola"
        )
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("3000000.00"),
        )
        tipo = TipoNovedadPila.objects.create(codigo="INC", descripcion="Cola")
        NominaNovedadPila.objects.create(
            tipo=tipo,
            empleado=empleado,
            anio=2026,
            mes=2,
            fecha_inicio=date(2026, 2, 1),
            fecha_fin=date(2026, 2, 27),
            dias=27,
        )
        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=date(2026, 2, 1),
            fecha_fin=date(2026, 2, 28),
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
        )
        lineas = _lineas_por_codigo(detalle)
        assert lineas["SALARIO"] == Decimal("300000")
        assert lineas["INCAPACIDAD_COMUN"] == Decimal("1800090")

    def test_segunda_quincena_de_febrero_completa_no_paga_salario(
        self, usuario_liquida, contrato_catalogos
    ):
        seed_catalogos_liquidacion()
        _concepto_devengo("INCAPACIDAD_COMUN", "Incapacidad quincena")
        quincenal = TipoNominaFactory(
            descripcion="Quincenal febrero",
            numero_periodos_mes=2,
        )
        catalogos = {**contrato_catalogos, "tipo_nomina": quincenal}
        empleado = crear_empleado(
            usuario_liquida, "900100296", nombre1="Quira", apellido1="Quincena"
        )
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos,
            salario_basico=Decimal("3000000.00"),
        )
        tipo = TipoNovedadPila.objects.create(
            codigo="INC", descripcion="Quincena febrero"
        )
        NominaNovedadPila.objects.create(
            tipo=tipo,
            empleado=empleado,
            anio=2026,
            mes=2,
            fecha_inicio=date(2026, 2, 16),
            fecha_fin=date(2026, 2, 28),
            dias=13,
        )
        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=date(2026, 2, 16),
            fecha_fin=date(2026, 2, 28),
            tipo_nomina_id=quincenal.pk,
        )
        lineas = _lineas_por_codigo(detalle)
        assert detalle.dias_netos == Decimal("15")
        assert lineas["SALARIO"] == Decimal("0")
        assert lineas["INCAPACIDAD_COMUN"] == Decimal("1000050")

    def test_incapacidad_de_minimo_se_paga_al_piso(
        self, usuario_liquida, catalogos_mensual
    ):
        seed_catalogos_liquidacion()
        _concepto_devengo("INCAPACIDAD_COMUN", "Incapacidad común mínimo")
        empleado = crear_empleado(
            usuario_liquida, "900100291", nombre1="Omar", apellido1="Minimo"
        )
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1423500.00"),
        )
        tipo = TipoNovedadPila.objects.create(codigo="INC", descripcion="Común")
        NominaNovedadPila.objects.create(
            tipo=tipo,
            empleado=empleado,
            anio=2026,
            mes=10,
            fecha_inicio=date(2026, 10, 1),
            fecha_fin=date(2026, 10, 10),
            dias=10,
        )
        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=date(2026, 10, 1),
            fecha_fin=date(2026, 10, 31),
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
        )
        lineas = _lineas_por_codigo(detalle)
        assert lineas["INCAPACIDAD_COMUN"] == Decimal("474500")

    def test_licencia_no_remunerada_baja_salario_sin_devengo(
        self, usuario_liquida, catalogos_mensual
    ):
        seed_catalogos_liquidacion()
        concepto = _concepto_devengo(
            "LICENCIA_NO_REMUNERADA", "Licencia no remunerada", salarial=False
        )
        empleado = crear_empleado(
            usuario_liquida, "900100292", nombre1="Lina", apellido1="Licencia"
        )
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1500000.00"),
        )
        NominaNovedad.objects.create(
            empleado=empleado,
            concepto=concepto,
            fecha_inicio=date(2026, 10, 1),
            fecha_fin=date(2026, 10, 10),
            cantidad=Decimal("10"),
        )
        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=date(2026, 10, 1),
            fecha_fin=date(2026, 10, 31),
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
        )
        lineas = _lineas_por_codigo(detalle)
        assert detalle.dias_netos == Decimal("30")
        assert lineas["SALARIO"] == Decimal("1000000")
        assert "LICENCIA_NO_REMUNERADA" not in lineas

    def test_hedo_sigue_pagandose_como_horas(self, usuario_liquida, catalogos_mensual):
        seed_catalogos_liquidacion()
        seed_conceptos_novedades_d3()
        empleado = crear_empleado(
            usuario_liquida, "900100293", nombre1="Hugo", apellido1="Horas"
        )
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1500000.00"),
        )
        hedo = NominaConcepto.objects.get(codigo="HEDO")
        NominaNovedad.objects.create(
            empleado=empleado,
            concepto=hedo,
            fecha_inicio=date(2026, 10, 5),
            fecha_fin=date(2026, 10, 5),
            cantidad=Decimal("2"),
        )
        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=date(2026, 10, 1),
            fecha_fin=date(2026, 10, 31),
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
        )
        lineas = _lineas_por_codigo(detalle)
        assert detalle.dias_netos == Decimal("30")
        assert lineas["SALARIO"] == Decimal("1500000")
        assert lineas["HEDO"] > 0

    def test_sin_auxilio_por_tope(self, usuario_liquida, catalogos_mensual):
        seed_catalogos_liquidacion()
        empleado = crear_empleado(usuario_liquida, "100200301")
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("3000000.00"),
        )

        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=PERIODO[0],
            fecha_fin=PERIODO[1],
        )
        assert "AUX_TRANSPORTE" not in _lineas_por_codigo(detalle)

    def test_sin_auxilio_integral(self, usuario_liquida, catalogos_mensual):
        seed_catalogos_liquidacion()
        empleado = crear_empleado(usuario_liquida, "100200302")
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("5000000.00"),
            tipo_salario=TipoSalarioChoices.INTEGRAL,
        )

        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=PERIODO[0],
            fecha_fin=PERIODO[1],
        )
        lineas = _lineas_por_codigo(detalle)
        assert "AUX_TRANSPORTE" not in lineas
        assert detalle.ibc_empleado == Decimal("3500000.00")
        assert detalle.bases_liquidacion["salario_integral"] is True

    def test_ingreso_mid_period_prorratea(self, usuario_liquida, catalogos_mensual):
        seed_catalogos_liquidacion()
        empleado = crear_empleado(usuario_liquida, "100200303")
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1500000.00"),
            fecha_ingreso=date(2026, 9, 10),
        )

        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=PERIODO[0],
            fecha_fin=PERIODO[1],
        )
        lineas = _lineas_por_codigo(detalle)
        assert detalle.dias_netos == Decimal("21")
        assert lineas["SALARIO"] == Decimal("1050000.00")
        assert lineas["AUX_TRANSPORTE"] == Decimal("140000")
        assert detalle.ibc_empleado == Decimal("1050000.00")
        assert lineas["SALUD_EMP"] == Decimal("42000.00")
        assert lineas["PENSION_EMP"] == Decimal("42000.00")
        assert detalle.neto == Decimal("1106000.00")

    def test_ingreso_el_31_paga_un_dia_comercial(
        self, usuario_liquida, catalogos_mensual
    ):
        seed_catalogos_liquidacion()
        empleado = crear_empleado(usuario_liquida, "100200314")
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1500000.00"),
            fecha_ingreso=date(2026, 10, 31),
        )

        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=date(2026, 10, 1),
            fecha_fin=date(2026, 10, 31),
        )
        lineas = _lineas_por_codigo(detalle)
        assert detalle.dias_netos == Decimal("1")
        assert lineas["SALARIO"] == Decimal("50000.00")

    def test_ingreso_el_28_de_febrero_conserva_la_cola(
        self, usuario_liquida, catalogos_mensual
    ):
        seed_catalogos_liquidacion()
        empleado = crear_empleado(usuario_liquida, "100200315")
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1500000.00"),
            fecha_ingreso=date(2026, 2, 28),
        )

        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=date(2026, 2, 1),
            fecha_fin=date(2026, 2, 28),
        )
        assert detalle.dias_netos == Decimal("3")

    def test_luto_y_vacaciones_en_dinero_se_pagan_por_dia(
        self, usuario_liquida, catalogos_mensual
    ):
        seed_catalogos_liquidacion()
        empleado = crear_empleado(usuario_liquida, "100200316")
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1500000.00"),
            fecha_ingreso=date(2026, 9, 1),
        )
        for codigo, nombre in (
            ("LICENCIA_LUTO", "Licencia por luto"),
            ("VACACIONES_DINERO", "Vacaciones en dinero"),
        ):
            concepto, _ = NominaConcepto.objects.update_or_create(
                codigo=codigo,
                defaults={
                    "nombre": nombre,
                    "tipo": NominaConcepto.Tipo.DEVENGO,
                    "clase": NominaConcepto.Clase.EMPLEADO,
                    "salarial": True,
                    "afecta_ibc": True,
                    "tipo_valor": NominaConcepto.TipoValor.CANTIDAD,
                    "recargo_pct": None,
                    "es_sistema": True,
                    "activo": True,
                },
            )
            NominaNovedad.objects.create(
                empleado=empleado,
                concepto=concepto,
                fecha_inicio=PERIODO[0],
                fecha_fin=PERIODO[1],
                cantidad=Decimal("5"),
            )

        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=PERIODO[0],
            fecha_fin=PERIODO[1],
        )
        lineas = _lineas_por_codigo(detalle)
        assert lineas["LICENCIA_LUTO"] == Decimal("250000.00")
        assert lineas["VACACIONES_DINERO"] == Decimal("250000.00")

    def test_retiro_mid_period_prorratea(self, usuario_liquida, catalogos_mensual):
        seed_catalogos_liquidacion()
        empleado = crear_empleado(usuario_liquida, "100200312")
        contrato = crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1500000.00"),
            fecha_ingreso=date(2026, 1, 15),
        )
        # Retiro 21-sep → dias_despues=9 → dias_netos=21 (simétrico a ingreso 10-sep).
        contrato.fecha_retiro = date(2026, 9, 21)
        contrato.save(update_fields=["fecha_retiro"])

        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=PERIODO[0],
            fecha_fin=PERIODO[1],
        )
        lineas = _lineas_por_codigo(detalle)
        assert detalle.dias_netos == Decimal("21")
        assert lineas["SALARIO"] == Decimal("1050000.00")
        assert lineas["AUX_TRANSPORTE"] == Decimal("140000")
        assert detalle.ibc_empleado == Decimal("1050000.00")
        assert lineas["SALUD_EMP"] == Decimal("42000.00")
        assert lineas["PENSION_EMP"] == Decimal("42000.00")
        assert detalle.neto == Decimal("1106000.00")

    def test_retiro_en_mes_de_31_dias_usa_mes_comercial(
        self, usuario_liquida, catalogos_mensual
    ):
        seed_catalogos_liquidacion()
        empleado = crear_empleado(usuario_liquida, "100200313")
        contrato = crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1500000.00"),
            fecha_ingreso=date(2026, 1, 15),
        )
        contrato.fecha_retiro = date(2026, 10, 15)
        contrato.save(update_fields=["fecha_retiro"])

        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=date(2026, 10, 1),
            fecha_fin=date(2026, 10, 31),
        )

        assert detalle.dias_netos == Decimal("15")

    def test_estado_retirado_con_dias_en_periodo_liquida(
        self, usuario_liquida, catalogos_mensual
    ):
        seed_catalogos_liquidacion()
        empleado = crear_empleado(usuario_liquida, "12341234")
        contrato = crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1500000.00"),
            fecha_ingreso=date(2026, 1, 15),
        )
        contrato.fecha_retiro = date(2026, 10, 5)
        contrato.estado_contrato = EstadoContratoChoices.RETIRADO
        contrato.save(update_fields=["fecha_retiro", "estado_contrato"])

        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=PERIODO[0],
            fecha_fin=PERIODO[1],
        )
        assert detalle.dias_netos == Decimal("30")
        assert detalle.neto == Decimal("1580000.00")
        assert detalle.estado == EstadoNominaChoices.LIQUIDADA

    def test_estado_retirado_sin_dias_en_periodo_rechaza(
        self, usuario_liquida, catalogos_mensual
    ):
        seed_catalogos_liquidacion()
        empleado = crear_empleado(usuario_liquida, "12341235")
        contrato = crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1500000.00"),
            fecha_ingreso=date(2026, 1, 15),
        )
        contrato.fecha_retiro = date(2026, 8, 31)
        contrato.estado_contrato = EstadoContratoChoices.RETIRADO
        contrato.save(update_fields=["fecha_retiro", "estado_contrato"])

        with pytest.raises(NominaNotFoundError) as exc:
            LiquidacionService.liquidar_empleado(
                usuario_liquida,
                empleado_id=empleado.pk,
                fecha_inicio=PERIODO[0],
                fecha_fin=PERIODO[1],
            )
        assert (
            "días" in str(exc.value.detail).lower()
            or "periodo" in str(exc.value.detail).lower()
        )

    def test_pocos_dias_no_infla_ibc_ni_neto_negativo(
        self, usuario_liquida, catalogos_mensual
    ):
        seed_catalogos_liquidacion()
        empleado = crear_empleado(usuario_liquida, "100200313")
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1500000.00"),
            fecha_ingreso=date(2026, 9, 30),
        )

        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=PERIODO[0],
            fecha_fin=PERIODO[1],
        )
        lineas = _lineas_por_codigo(detalle)
        assert detalle.dias_netos == Decimal("1")
        assert lineas["SALARIO"] == Decimal("50000.00")
        assert detalle.ibc_empleado == Decimal("50000.00")
        assert lineas["SALUD_EMP"] == Decimal("2000.00")
        assert lineas["PENSION_EMP"] == Decimal("2000.00")
        assert detalle.neto >= Decimal("0")
        auxilio_esperado = Decimal("200000") / Decimal("30")
        assert detalle.neto == (
            Decimal("50000") + auxilio_esperado - Decimal("2000") - Decimal("2000")
        )

    def test_fsp_cp029_un_por_ciento(self, usuario_liquida, catalogos_mensual):
        seed_catalogos_liquidacion(smlv=Decimal("1750905"))
        empleado = crear_empleado(usuario_liquida, "100200304")
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("10505430.00"),
        )

        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=PERIODO[0],
            fecha_fin=PERIODO[1],
        )
        lineas = _lineas_por_codigo(detalle)
        assert detalle.ibc_empleado == Decimal("10505430.00")
        assert lineas["FSP"] == Decimal("105054.30")
        assert Decimal(
            detalle.bases_liquidacion["aportes"]["fsp_porcentaje"]
        ) == Decimal("1")

    def test_fsp_sigue_el_porcentaje_de_la_tabla(
        self, usuario_liquida, catalogos_mensual
    ):
        seed_catalogos_liquidacion()
        TablaRangoLey.objects.filter(
            codigo=TablaRangoLey.Codigo.FSP, cant_smmlv=4
        ).update(porcentaje=Decimal("4"))
        empleado = crear_empleado(usuario_liquida, "100200320")
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("6500000.00"),
        )

        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=PERIODO[0],
            fecha_fin=PERIODO[1],
        )
        lineas = _lineas_por_codigo(detalle)
        assert detalle.ibc_empleado.quantize(Decimal("0.01")) == Decimal("6500000.00")
        assert lineas["FSP"] == Decimal("260000.00")
        assert Decimal(
            detalle.bases_liquidacion["aportes"]["fsp_porcentaje"]
        ) == Decimal("4")

    def test_fsp_primer_rango_2026_es_uno_por_ciento(
        self, usuario_liquida, catalogos_mensual
    ):
        seed_catalogos_liquidacion()
        empleado = crear_empleado(usuario_liquida, "100200321")
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("6500000.00"),
        )

        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=PERIODO[0],
            fecha_fin=PERIODO[1],
        )
        lineas = _lineas_por_codigo(detalle)
        assert detalle.ibc_empleado.quantize(Decimal("0.01")) == Decimal("6500000.00")
        assert lineas["FSP"] == Decimal("65000.00")
        assert Decimal(
            detalle.bases_liquidacion["aportes"]["fsp_porcentaje"]
        ) == Decimal("1")

    def test_fsp_en_17_y_20_usa_el_rango_cerrado(
        self, usuario_liquida, catalogos_mensual
    ):
        seed_catalogos_liquidacion(smlv=Decimal("1000000"))
        casos = (
            ("100200330", Decimal("17000000.00"), Decimal("1.2"), Decimal("204000.00")),
            ("100200331", Decimal("20000000.00"), Decimal("1.8"), Decimal("360000.00")),
            ("100200332", Decimal("20010000.00"), Decimal("2"), Decimal("400200.00")),
        )
        for cedula, salario, porcentaje, fsp in casos:
            empleado = crear_empleado(
                usuario_liquida,
                cedula,
                nombre1=f"Fsp{cedula[-2:]}",
                apellido1="Rango",
            )
            crear_contrato(
                usuario_liquida,
                empleado,
                catalogos_mensual,
                salario_basico=salario,
            )
            detalle = LiquidacionService.liquidar_empleado(
                usuario_liquida,
                empleado_id=empleado.pk,
                fecha_inicio=PERIODO[0],
                fecha_fin=PERIODO[1],
            )
            lineas = _lineas_por_codigo(detalle)
            assert lineas["FSP"] == fsp
            assert Decimal(
                detalle.bases_liquidacion["aportes"]["fsp_porcentaje"]
            ) == porcentaje

    def test_ca014_sin_smlv(self, usuario_liquida, catalogos_mensual):
        seed_catalogos_liquidacion()
        ValorLey.objects.filter(codigo=ValorLey.Codigo.SMLV).delete()
        empleado = crear_empleado(usuario_liquida, "100200305")
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1500000.00"),
        )

        with pytest.raises(NominaValorLeyFaltanteError) as exc:
            LiquidacionService.liquidar_empleado(
                usuario_liquida,
                empleado_id=empleado.pk,
                fecha_inicio=PERIODO[0],
                fecha_fin=PERIODO[1],
            )
        assert exc.value.detail["errors"][0]["code"] == "NOM_014"
        assert "SMLV" in exc.value.detail["message"]
        assert "Contacte a soporte" in exc.value.detail["message"]

    def test_reliquidar_borrador_reemplaza_lineas(
        self, usuario_liquida, catalogos_mensual
    ):
        seed_catalogos_liquidacion()
        empleado = crear_empleado(usuario_liquida, "100200306")
        contrato = crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1500000.00"),
        )
        primero = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=PERIODO[0],
            fecha_fin=PERIODO[1],
        )
        ids_antes = list(
            NominaConceptoCalculado.objects.filter(detalle=primero).values_list(
                "id", flat=True
            )
        )
        LiquidacionService.devolver_borrador(usuario_liquida, primero.encabezado_id)
        SueldoEmpleado.objects.filter(contrato=contrato).update(
            basico=Decimal("1600000.00")
        )
        contrato.salario_basico = Decimal("1600000.00")
        contrato.save(update_fields=["salario_basico"])
        segundo = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=PERIODO[0],
            fecha_fin=PERIODO[1],
        )
        ids_despues = list(
            NominaConceptoCalculado.objects.filter(detalle=segundo).values_list(
                "id", flat=True
            )
        )
        assert segundo.pk == primero.pk
        assert ids_antes
        assert set(ids_antes).isdisjoint(set(ids_despues))
        assert _lineas_por_codigo(segundo)["SALARIO"] == Decimal("1600000.00")

    def test_liquidada_exige_borrador(self, usuario_liquida, catalogos_mensual):
        seed_catalogos_liquidacion()
        empleado = crear_empleado(usuario_liquida, "100200307")
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1500000.00"),
        )
        LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=PERIODO[0],
            fecha_fin=PERIODO[1],
        )
        with pytest.raises(Exception) as exc:
            LiquidacionService.liquidar_empleado(
                usuario_liquida,
                empleado_id=empleado.pk,
                fecha_inicio=PERIODO[0],
                fecha_fin=PERIODO[1],
            )
        assert exc.value.detail["errors"][0]["code"] == "NOM_016"

    def test_remoto_emite_auxilio_y_snapshot(self, usuario_liquida, catalogos_mensual):
        seed_catalogos_liquidacion()
        empleado = crear_empleado(usuario_liquida, "100200308")
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1500000.00"),
            modalidad_remoto=True,
        )
        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=PERIODO[0],
            fecha_fin=PERIODO[1],
        )
        lineas = _lineas_por_codigo(detalle)
        assert "AUX_TRANSPORTE" in lineas
        assert lineas["AUX_TRANSPORTE"] == Decimal("200000.00")
        auxilio = detalle.conceptos_calculados.get(codigo="AUX_TRANSPORTE")
        assert auxilio.nombre == "Auxilio de conectividad"
        assert detalle.bases_liquidacion["modalidad_remoto"] is True

    def test_concepto_custom_no_se_evalua(self, usuario_liquida, catalogos_mensual):
        seed_catalogos_liquidacion()
        NominaConcepto.objects.create(
            codigo="BONO_CUSTOM",
            nombre="Bono custom",
            tipo=NominaConcepto.Tipo.DEVENGO,
            clase=NominaConcepto.Clase.EMPLEADO,
            tipo_valor=NominaConcepto.TipoValor.MANUAL,
            es_sistema=False,
            emite_d2=False,
            activo=True,
        )
        empleado = crear_empleado(usuario_liquida, "100200309")
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1500000.00"),
        )
        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=PERIODO[0],
            fecha_fin=PERIODO[1],
        )
        assert "BONO_CUSTOM" not in _lineas_por_codigo(detalle)

    def test_costo_empleador_sobre_ibc(self, usuario_liquida, catalogos_mensual):
        seed_catalogos_liquidacion()
        empleado = crear_empleado(usuario_liquida, "100200320")
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("2000000.00"),
        )

        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=PERIODO[0],
            fecha_fin=PERIODO[1],
        )
        lineas = _lineas_por_codigo(detalle)
        assert detalle.ibc_empleado == Decimal("2000000.00")
        assert detalle.ibc_empleador == Decimal("2000000.00")
        assert detalle.bases_liquidacion["exonerado"] is False
        assert lineas["SALUD_PAT"] == Decimal("170000.00")
        assert lineas["PENSION_PAT"] == Decimal("240000.00")
        assert lineas["ARL"] == Decimal("10440.00")
        assert lineas["SENA"] == Decimal("40000.00")
        assert lineas["ICBF"] == Decimal("60000.00")
        assert lineas["CCF"] == Decimal("80000.00")
        assert lineas["SALUD_EMP"] == Decimal("80000.00")
        assert lineas["PENSION_EMP"] == Decimal("80000.00")
        assert detalle.neto == Decimal("2040000.00")

    def test_exoneracion_apaga_salud_sena_e_icbf(
        self, usuario_liquida, catalogos_mensual
    ):
        seed_catalogos_liquidacion()
        config = NominaEmpresaConfig.obtener()
        config.exoneracion_114_1 = True
        config.save(update_fields=["exoneracion_114_1"])
        empleado = crear_empleado(usuario_liquida, "100200321")
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("2000000.00"),
        )

        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=PERIODO[0],
            fecha_fin=PERIODO[1],
        )
        lineas = _lineas_por_codigo(detalle)
        assert detalle.bases_liquidacion["exonerado"] is True
        assert lineas["SALUD_PAT"] == Decimal("0")
        assert lineas["SENA"] == Decimal("0")
        assert lineas["ICBF"] == Decimal("0")
        assert lineas["PENSION_PAT"] == Decimal("240000.00")
        assert lineas["ARL"] == Decimal("10440.00")
        assert lineas["CCF"] == Decimal("80000.00")
        assert lineas["SALUD_EMP"] == Decimal("80000.00")
        assert lineas["PENSION_EMP"] == Decimal("80000.00")

    def test_exoneracion_no_aplica_desde_10_smmlv(
        self, usuario_liquida, catalogos_mensual
    ):
        seed_catalogos_liquidacion()
        config = NominaEmpresaConfig.obtener()
        config.exoneracion_114_1 = True
        config.save(update_fields=["exoneracion_114_1"])
        empleado = crear_empleado(usuario_liquida, "100200322")
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("14235000.00"),
        )

        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=PERIODO[0],
            fecha_fin=PERIODO[1],
        )
        assert detalle.bases_liquidacion["exonerado"] is False
        assert _lineas_por_codigo(detalle)["SALUD_PAT"] == Decimal("1209975.00")

    def test_retencion_en_95_uvt_es_cero(self, usuario_liquida, catalogos_mensual):
        seed_catalogos_liquidacion()
        seed_retencion()
        uvt = Decimal("52374")
        salario = (uvt * 95) / Decimal("0.92")
        empleado = crear_empleado(usuario_liquida, "100200330")
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=salario,
        )

        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=PERIODO[0],
            fecha_fin=PERIODO[1],
        )

        base = Decimal(detalle.bases_liquidacion["retencion_base"])
        assert "RETEFUENTE" not in _lineas_por_codigo(detalle)
        assert base <= uvt * 95
        assert abs(base - uvt * 95) < Decimal("0.01")

    def test_retencion_marginal_del_19(self, usuario_liquida, catalogos_mensual):
        seed_catalogos_liquidacion()
        seed_retencion()
        uvt = Decimal("52374")
        salario = (uvt * 96) / Decimal("0.92")
        empleado = crear_empleado(usuario_liquida, "100200331")
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=salario,
        )

        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=PERIODO[0],
            fecha_fin=PERIODO[1],
        )
        esperado = (uvt * Decimal("0.19")).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )

        assert _lineas_por_codigo(detalle)["RETEFUENTE"] == esperado

    def test_retencion_sin_uvt_solo_falla_sobre_el_tramo_exento(
        self, usuario_liquida, catalogos_mensual
    ):
        seed_catalogos_liquidacion()
        seed_retencion()
        Uvt.objects.filter(anio=2026).delete()
        uvt = Decimal("52374")
        casos = (
            (Decimal("1500000.00"), False),
            (Decimal("3000000.00"), False),
            ((uvt * 95) / Decimal("0.92"), False),
            ((uvt * 96) / Decimal("0.92"), True),
            (Decimal("5500000.00"), True),
        )
        empleados = []
        for indice, (salario, supera) in enumerate(casos):
            empleado = crear_empleado(
                usuario_liquida,
                f"10020033{indice}",
                nombre1=f"Reten{indice}",
                apellido1="Guia",
            )
            crear_contrato(
                usuario_liquida,
                empleado,
                catalogos_mensual,
                salario_basico=salario,
            )
            empleados.append((empleado, supera))
        encabezado = LiquidacionService.crear_borrador(
            usuario_liquida,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
            nombre="Nomina prueba",
        )

        LiquidacionService.liquidar_lote(usuario_liquida, encabezado.pk)
        encabezado.refresh_from_db()

        for empleado, supera in empleados:
            detalle = encabezado.detalles.get(empleado=empleado)
            detalle.refresh_from_db()
            assert "RETEFUENTE" not in _lineas_por_codigo(detalle)
            if supera:
                assert detalle.estado == EstadoNominaChoices.BORRADOR
                assert detalle.error_liquidacion == "No hay UVT para 2026."
                continue
            assert detalle.estado == EstadoNominaChoices.LIQUIDADA
            assert not detalle.error_liquidacion
        assert encabezado.estado == EstadoNominaChoices.LIQUIDADA_PARCIAL

    def test_retencion_sin_rangos_deja_el_empleado_en_borrador(
        self, usuario_liquida, catalogos_mensual, monkeypatch
    ):
        seed_catalogos_liquidacion()
        seed_retencion()
        real_rangos = TablaRangoSelector.rangos

        def rangos_sin_retencion(codigo, fecha_proceso):
            if codigo == TablaRangoLey.Codigo.RETENCION:
                return []
            return real_rangos(codigo, fecha_proceso)

        monkeypatch.setattr(
            "ewoa.nomina.services.motor.etapas.TablaRangoSelector.rangos",
            rangos_sin_retencion,
        )
        alto = crear_empleado(usuario_liquida, "100200339")
        crear_contrato(
            usuario_liquida,
            alto,
            catalogos_mensual,
            salario_basico=Decimal("5500000.00"),
        )
        sin_base = crear_empleado(
            usuario_liquida, "100200341", nombre1="Cero", apellido1="Base"
        )
        crear_contrato(
            usuario_liquida,
            sin_base,
            catalogos_mensual,
            salario_basico=Decimal("1500000.00"),
        )
        concepto = _concepto_devengo(
            "LICENCIA_NO_REMUNERADA", "Licencia no remunerada", salarial=False
        )
        NominaNovedad.objects.create(
            empleado=sin_base,
            concepto=concepto,
            fecha_inicio=PERIODO[0],
            fecha_fin=PERIODO[1],
            cantidad=Decimal("30"),
        )
        encabezado = LiquidacionService.crear_borrador(
            usuario_liquida,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
            nombre="Nomina prueba",
        )
        assert encabezado.detalles.filter(empleado=alto).exists()
        assert encabezado.detalles.filter(empleado=sin_base).exists()

        LiquidacionService.liquidar_lote(usuario_liquida, encabezado.pk)
        encabezado.refresh_from_db()
        alto_det = encabezado.detalles.get(empleado=alto)
        cero_det = encabezado.detalles.get(empleado=sin_base)

        assert alto_det.estado == EstadoNominaChoices.BORRADOR
        assert alto_det.error_liquidacion == "No hay tabla de retención."
        assert "RETEFUENTE" not in _lineas_por_codigo(alto_det)
        assert cero_det.estado == EstadoNominaChoices.LIQUIDADA
        assert not cero_det.error_liquidacion
        assert "RETEFUENTE" not in _lineas_por_codigo(cero_det)
        assert encabezado.estado == EstadoNominaChoices.LIQUIDADA_PARCIAL

    def test_retencion_sin_uvt_de_otro_anio_no_reutiliza_2026(
        self, usuario_liquida, catalogos_mensual
    ):
        seed_catalogos_liquidacion()
        seed_retencion()
        empleado = crear_empleado(usuario_liquida, "100200340")
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1500000.00"),
        )
        encabezado = LiquidacionService.crear_borrador(
            usuario_liquida,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2027,
            mes=1,
            quincena=None,
            nombre="Nomina prueba",
        )

        LiquidacionService.liquidar_lote(usuario_liquida, encabezado.pk)
        detalle = encabezado.detalles.get(empleado=empleado)
        detalle.refresh_from_db()

        assert detalle.estado == EstadoNominaChoices.BORRADOR
        assert detalle.error_liquidacion == "No hay UVT para 2027."

    def test_lote_lee_las_ausencias_pila_una_vez(
        self, usuario_liquida, catalogos_mensual
    ):
        seed_catalogos_liquidacion()
        _concepto_devengo("INCAPACIDAD_COMUN", "Incapacidad común")
        tipo = TipoNovedadPila.objects.create(codigo="INC", descripcion="Común")
        empleados = []
        for indice, identificacion in enumerate(("100200351", "100200352")):
            empleado = crear_empleado(
                usuario_liquida,
                identificacion,
                nombre1=f"Aus{indice}",
                apellido1="Pila",
            )
            crear_contrato(
                usuario_liquida,
                empleado,
                catalogos_mensual,
                salario_basico=Decimal("3000000.00"),
            )
            NominaNovedadPila.objects.create(
                tipo=tipo,
                empleado=empleado,
                anio=2026,
                mes=9,
                fecha_inicio=date(2026, 9, 1),
                fecha_fin=date(2026, 9, 10),
                dias=10,
            )
            empleados.append(empleado)
        encabezado = LiquidacionService.crear_borrador(
            usuario_liquida,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
            nombre="Nomina prueba",
        )

        with CaptureQueriesContext(connection) as captura:
            LiquidacionService.liquidar_lote(usuario_liquida, encabezado.pk)

        selects = _selects(captura, "nomina_novedad_pila")
        assert len(selects) == 1
        assert len(_selects(captura, "nop_valor_ley")) == 1
        assert len(_selects_exactos(captura, "nomina_concepto")) == 1
        assert len(_selects_exactos(captura, "nomina_novedad")) == 2
        for empleado in empleados:
            detalle = encabezado.detalles.get(empleado=empleado)
            lineas = _lineas_por_codigo(detalle)
            assert lineas["INCAPACIDAD_COMUN"] == Decimal("666700")
            assert lineas["SALARIO"] == Decimal("2000000")

    def test_quincenas_suman_fsp_y_retencion_del_mes(
        self, usuario_liquida, contrato_catalogos
    ):
        seed_catalogos_liquidacion()
        salario = Decimal("8541000.00")
        tipo = TipoNominaFactory(
            descripcion="Quincenal FSP",
            numero_periodos_mes=2,
        )
        mensual = TipoNominaFactory(
            descripcion="Mensual FSP",
            numero_periodos_mes=1,
        )
        catalogos_q = {**contrato_catalogos, "tipo_nomina": tipo}
        catalogos_m = {**contrato_catalogos, "tipo_nomina": mensual}
        por_quincena = crear_empleado(
            usuario_liquida, "100200401", nombre1="Nora", apellido1="Quincena"
        )
        crear_contrato(
            usuario_liquida, por_quincena, catalogos_q, salario_basico=salario
        )
        de_un_mes = crear_empleado(
            usuario_liquida, "100200402", nombre1="Olga", apellido1="Mensual"
        )
        crear_contrato(usuario_liquida, de_un_mes, catalogos_m, salario_basico=salario)
        primera = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=por_quincena.pk,
            fecha_inicio=date(2026, 10, 1),
            fecha_fin=date(2026, 10, 15),
            tipo_nomina_id=tipo.pk,
        )
        segunda = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=por_quincena.pk,
            fecha_inicio=date(2026, 10, 16),
            fecha_fin=date(2026, 10, 31),
            tipo_nomina_id=tipo.pk,
        )
        mes = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=de_un_mes.pk,
            fecha_inicio=date(2026, 10, 1),
            fecha_fin=date(2026, 10, 31),
            tipo_nomina_id=mensual.pk,
        )
        lineas_q = _lineas_por_codigo(primera)
        lineas_q2 = _lineas_por_codigo(segunda)
        lineas_m = _lineas_por_codigo(mes)
        assert lineas_q["FSP"] + lineas_q2["FSP"] == lineas_m["FSP"]
        rete_q = lineas_q.get("RETEFUENTE", Decimal("0"))
        rete_q2 = lineas_q2.get("RETEFUENTE", Decimal("0"))
        assert rete_q + rete_q2 == lineas_m["RETEFUENTE"]

    def test_liquidar_empleado_no_cambia_nomina_enviada(
        self, usuario_liquida, catalogos_mensual
    ):
        seed_catalogos_liquidacion()
        empleado = crear_empleado(usuario_liquida, "100200403")
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1500000.00"),
        )
        detalle = LiquidacionService.liquidar_empleado(
            usuario_liquida,
            empleado_id=empleado.pk,
            fecha_inicio=date(2026, 9, 1),
            fecha_fin=date(2026, 9, 30),
        )
        encabezado = detalle.encabezado
        neto = detalle.neto
        encabezado.estado = EstadoNominaChoices.ENVIADA_DIAN
        encabezado.save(update_fields=["estado", "updated_at"])

        with pytest.raises(NominaValidationError):
            LiquidacionService.liquidar_empleado(
                usuario_liquida,
                empleado_id=empleado.pk,
                fecha_inicio=date(2026, 9, 1),
                fecha_fin=date(2026, 9, 30),
            )

        encabezado.refresh_from_db()
        detalle.refresh_from_db()
        assert encabezado.estado == EstadoNominaChoices.ENVIADA_DIAN
        assert detalle.neto == neto


@pytest.mark.django_db
class TestLiquidacionAPI:
    def test_post_sin_permiso_liquidar_403(
        self, api_client, nomina_user, catalogos_mensual
    ):
        seed_catalogos_liquidacion()
        empleado = crear_empleado(nomina_user, "100200310")
        crear_contrato(
            nomina_user,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1500000.00"),
        )
        api_client.force_authenticate(user=nomina_user)
        response = api_client.post(
            URL_LIQUIDAR,
            {
                "empleado_id": empleado.pk,
                "fecha_inicio": "2026-09-01",
                "fecha_fin": "2026-09-30",
            },
            format="json",
        )
        assert response.status_code == 403

    def test_post_liquidar_ok(self, api_client, usuario_liquida, catalogos_mensual):
        seed_catalogos_liquidacion()
        empleado = crear_empleado(usuario_liquida, "100200311")
        crear_contrato(
            usuario_liquida,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1500000.00"),
        )
        api_client.force_authenticate(user=usuario_liquida)
        response = api_client.post(
            URL_LIQUIDAR,
            {
                "empleado_id": empleado.pk,
                "fecha_inicio": "2026-09-01",
                "fecha_fin": "2026-09-30",
            },
            format="json",
        )
        assert response.status_code == 200, response.data
        assert Decimal(str(response.data["neto"])) == Decimal("1580000")
        codigos = {item["codigo"] for item in response.data["conceptos_calculados"]}
        assert {"SALARIO", "AUX_TRANSPORTE", "SALUD_EMP", "PENSION_EMP"} <= codigos

    def test_post_sin_autenticacion_anonimo(self, api_client):
        user = UserFactory()
        api_client.force_authenticate(user=user)
        response = api_client.post(
            URL_LIQUIDAR,
            {
                "empleado_id": 1,
                "fecha_inicio": "2026-09-01",
                "fecha_fin": "2026-09-30",
            },
            format="json",
        )
        assert response.status_code == 403
