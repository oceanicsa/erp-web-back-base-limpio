"""Reglas de noviembre: intereses, fondo, cotizante 23 y deshacer."""

from datetime import date
from decimal import Decimal
from io import BytesIO
from zipfile import ZipFile

import pytest

from ewoa.nomina.errors.errores_nomina import NominaValidationError
from ewoa.nomina.models import (
    EstadoContratoChoices,
    LiquidacionContrato,
    NominaDetalle,
    NominaEmpresaConfig,
    PilaPlanilla,
    TipoCotizante,
)
from ewoa.nomina.services.informe_nomina_service import _cuerpo_certificado
from ewoa.nomina.services.liquidacion_service import LiquidacionService
from ewoa.nomina.services.pila.archivo import (
    _SPEC_REG01,
    DatosAportante,
    PlanillaArchivo,
    armar_registro_01,
)
from ewoa.nomina.services.pila.generador import PilaGenerador
from ewoa.nomina.services.provision_service import fechas_novedad_intereses
from ewoa.nomina.tests.conftest import (
    crear_contrato,
    crear_empleado,
    grant_nomina_permissions,
)
from ewoa.nomina.tests.factories import RetiroMotivoFactory, TipoNominaFactory
from ewoa.nomina.tests.helpers_liquidacion import seed_catalogos_liquidacion
from ewoa.nomina.tests.test_pila_archivo import _trozo
from ewoa.nomina.views.provisiones import _zip_fondos

SMLV = Decimal("1750905")


@pytest.fixture
def catalogos_mensual(contrato_catalogos):
    contrato_catalogos["tipo_nomina"] = TipoNominaFactory(
        descripcion="Mensual noviembre",
        numero_periodos_mes=1,
    )
    return contrato_catalogos


def _usuario(nomina_user):
    return grant_nomina_permissions(
        nomina_user,
        "liquidar",
        "view_nominaencabezado",
        "view_nominadetalle",
    )


@pytest.mark.django_db
def test_intereses_caen_en_enero_segun_la_nomina(nomina_user, catalogos_mensual):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "231100001", nombre1="Ines", apellido1="Enero")
    contrato = crear_contrato(user, empleado, catalogos_mensual)
    inicio, fin = fechas_novedad_intereses(2025, 2, empleado.pk)
    assert (inicio, fin) == (date(2026, 1, 1), date(2026, 1, 31))

    contrato.tipo_nomina = TipoNominaFactory(
        descripcion="Quincena intereses",
        numero_periodos_mes=2,
    )
    contrato.save(update_fields=["tipo_nomina", "updated_at"])
    assert fechas_novedad_intereses(2025, 1, empleado.pk) == (
        date(2026, 1, 1),
        date(2026, 1, 15),
    )
    assert fechas_novedad_intereses(2025, 2, empleado.pk) == (
        date(2026, 1, 16),
        date(2026, 1, 31),
    )


@pytest.mark.django_db
def test_excel_de_cesantias_trae_un_archivo_por_fondo():
    respuesta = _zip_fondos(
        [
            {
                "tipo_doc": "CC",
                "numero_doc": "1",
                "apellido1": "A",
                "apellido2": "",
                "nombre1": "Ana",
                "nombre2": "",
                "salario_basico": Decimal("100"),
                "dias": Decimal("360"),
                "salario_base": Decimal("100"),
                "aporte": Decimal("100"),
                "codigo_fondo": "230301",
            },
            {
                "tipo_doc": "CC",
                "numero_doc": "2",
                "apellido1": "B",
                "apellido2": "",
                "nombre1": "Beto",
                "nombre2": "",
                "salario_basico": Decimal("100"),
                "dias": Decimal("360"),
                "salario_base": Decimal("100"),
                "aporte": Decimal("100"),
                "codigo_fondo": "",
            },
        ]
    )
    with ZipFile(BytesIO(respuesta.content)) as archivo:
        nombres = set(archivo.namelist())
    assert nombres == {
        "cesantias-fondo-230301.xlsx",
        "cesantias-fondo-sin-codigo.xlsx",
    }


@pytest.mark.django_db
def test_certificado_sustituye_las_marcas():
    config = NominaEmpresaConfig.obtener()
    config.plantilla_certificado = "Certifica a <Nombre>, cédula <Cedula>."
    config.save(update_fields=["plantilla_certificado"])
    cuerpo = _cuerpo_certificado(
        {
            "nombre": "Ana Ruiz",
            "identificacion": "123",
            "fecha_ingreso": "01/01/2026",
            "cargo": "Auxiliar",
            "salario": "1.000,00",
            "tipo_contrato": "Indefinido",
        }
    )
    assert "Ana Ruiz" in cuerpo
    assert "123" in cuerpo
    assert "<Nombre>" not in cuerpo


@pytest.mark.django_db
def test_no_se_puede_elegir_el_cotizante_12(nomina_user, catalogos_mensual):
    user = _usuario(nomina_user)
    cotizante, _ = TipoCotizante.objects.get_or_create(
        codigo="12",
        defaults={"descripcion": "Aprendiz lectivo", "activo": False},
    )
    empleado = crear_empleado(user, "231100012", nombre1="Leo", apellido1="Lectivo")
    propios = {**catalogos_mensual, "tipo_cotizante": cotizante}
    with pytest.raises(NominaValidationError):
        crear_contrato(user, empleado, propios)


@pytest.mark.django_db
def test_estudiante_23_solo_arl_y_planilla_k(nomina_user, catalogos_mensual):
    seed_catalogos_liquidacion(smlv=SMLV, auxilio=Decimal("249095"))
    user = _usuario(nomina_user)
    cotizante, _ = TipoCotizante.objects.get_or_create(
        codigo="23",
        defaults={
            "descripcion": "Estudiante solo riesgo laboral",
            "activo": True,
        },
    )
    tipo = TipoNominaFactory(descripcion="Mes estudiante", numero_periodos_mes=1)
    propios = {
        **catalogos_mensual,
        "tipo_nomina": tipo,
        "tipo_cotizante": cotizante,
    }
    empleado = crear_empleado(user, "231100023", nombre1="Eva", apellido1="Riesgo")
    contrato = crear_contrato(
        user,
        empleado,
        propios,
        salario_basico=Decimal("2000000"),
        fecha_ingreso=date(2026, 10, 1),
    )
    detalle = LiquidacionService.liquidar_empleado(
        user,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 31),
        tipo_nomina_id=tipo.pk,
    )
    lineas = {
        fila.codigo: Decimal(fila.valor) for fila in detalle.conceptos_calculados.all()
    }
    assert "SALUD_EMP" not in lineas
    assert "PENSION_EMP" not in lineas
    assert lineas["SALUD_PAT"] == 0
    assert lineas["PENSION_PAT"] == 0
    assert lineas["CCF"] == 0
    assert lineas["SENA"] == 0
    assert lineas["ICBF"] == 0
    assert lineas["ARL"] == SMLV * Decimal(contrato.riesgo_arl.porcentaje) / Decimal(
        "100"
    )
    planilla = PilaGenerador.generar(user, anio=2026, mes=10)
    assert planilla.tipo_planilla == "K"
    base = planilla.detalles.get(es_linea_base=True)
    assert base.dias_salud == 0
    assert base.dias_pension == 0
    assert base.dias_ccf == 0
    assert base.dias_riesgos == 30
    fila = armar_registro_01(
        PlanillaArchivo(
            anio=2026,
            mes=10,
            aportante=DatosAportante("Oceanic", "900", "1"),
            tipo=planilla.tipo_planilla,
        )
    )
    assert _trozo(fila, _SPEC_REG01, 8).strip() == "K"
    assert PilaPlanilla.objects.filter(tipo_planilla="E").exists()


@pytest.mark.django_db
def test_deshacer_cierre_deja_el_contrato_vigente(
    api_client, nomina_user, catalogos_mensual
):
    seed_catalogos_liquidacion()
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "231100099", nombre1="Omar", apellido1="Cierre")
    crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2000000.00"),
        fecha_ingreso=date(2026, 10, 1),
    )
    motivo = RetiroMotivoFactory(descripcion="Deshacer cierre")
    api_client.force_authenticate(user=user)
    respuesta = api_client.post(
        "/api/nomina/liquidacion-contrato/",
        {
            "empleado": empleado.pk,
            "fecha_retiro": "2026-10-31",
            "retiro_motivo": motivo.pk,
            "liquidar_indemnizacion": False,
        },
        format="json",
    )
    assert respuesta.status_code == 201, respuesta.data
    liquidacion = LiquidacionContrato.objects.get(empleado=empleado)
    assert liquidacion.detalles_generados
    deshecho = api_client.post(
        f"/api/nomina/liquidacion-contrato/{liquidacion.pk}/deshacer/"
    )
    assert deshecho.status_code == 200, deshecho.data
    contrato = empleado.contratos.get()
    assert contrato.estado_contrato == EstadoContratoChoices.ACTIVO
    assert contrato.fecha_retiro is None
    assert contrato.retiro_motivo_id is None
    assert not LiquidacionContrato.objects.filter(pk=liquidacion.pk).exists()
    assert not NominaDetalle.objects.filter(empleado=empleado).exists()
