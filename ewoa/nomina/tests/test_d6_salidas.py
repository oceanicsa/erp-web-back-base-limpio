# pylint: disable=redefined-outer-name
"""Salidas D6: desprendible, banco, certificado, dotación y retiro."""

import logging
import zipfile
from calendar import monthrange
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.contrib.auth.models import Permission
from django.db import connection
from django.db.models import Sum
from django.template.loader import render_to_string
from django.test.utils import CaptureQueriesContext

from ewoa.common.services.aws_ses_email_service import AwsSesEmailError
from ewoa.cxc.models.banco_caja import BancoCaja
from ewoa.nomina.errors.errores_nomina import NominaValidationError
from ewoa.nomina.models import (
    DotacionEntrega,
    EstadoContratoChoices,
    EstadoNominaChoices,
    LiquidacionContrato,
    NominaConceptoCalculado,
    NominaDetalle,
    NominaEmpresaConfig,
    NominaEncabezado,
    ProvisionMovimiento,
    TipoContrato,
    TipoProvisionMovimiento,
)
from ewoa.nomina.services.archivo_bancario_service import (
    MOTIVO_NETO,
    MOTIVO_OTRO_BANCO,
    MOTIVO_SIN_BANCO,
    MOTIVO_SIN_CUENTA,
    MOTIVO_SIN_FORMATO,
)
from ewoa.nomina.services.contrato_empleado_service import ContratoEmpleadoService
from ewoa.nomina.services.desprendible_email import DesprendibleEmailService
from ewoa.nomina.services.informe_nomina_service import InformeNominaService
from ewoa.nomina.services.liquidacion_contrato_service import LiquidacionContratoService
from ewoa.nomina.services.liquidacion_service import LiquidacionService
from ewoa.nomina.services.planos_banco import (
    cabecera_pab1,
    detalle_bbva,
    detalle_bogota,
    detalle_caja_social,
    detalle_colpatria,
    detalle_pab1,
    detalle_pab2,
    detalle_pab3,
    detalle_sap,
    linea_davivienda,
)
from ewoa.nomina.services.provision_service import ProvisionService
from ewoa.nomina.tests.conftest import (
    crear_contrato,
    crear_empleado,
    grant_nomina_permissions,
)
from ewoa.nomina.tests.factories import (
    CargoFactory,
    RetiroMotivoFactory,
    TipoNominaFactory,
)
from ewoa.nomina.tests.helpers_liquidacion import (
    seed_catalogos_liquidacion,
    seed_conceptos_vacaciones,
    seed_retencion,
    seed_uvt,
    seed_valores_ley,
)
from ewoa.nomina.views.informes import _respuesta_descarga

URL_DESPRENDIBLE = "/api/nomina/informes/desprendible/"
URL_PLANILLA = "/api/nomina/informes/planilla/"
URL_CERTIFICADO = "/api/nomina/informes/certificado/"
URL_BANCO = "/api/nomina/archivo-bancario/"
URL_DOTACION = "/api/nomina/dotacion/"
URL_LIQUIDACION = "/api/nomina/liquidacion-contrato/"


@pytest.fixture
def catalogos_mensual(contrato_catalogos):
    contrato_catalogos["tipo_nomina"] = TipoNominaFactory(
        descripcion="Mensual D6",
        numero_periodos_mes=1,
    )
    return contrato_catalogos


def _selects(captura, tabla: str) -> list[str]:
    return [
        consulta["sql"]
        for consulta in captura.captured_queries
        if tabla in consulta["sql"]
        and consulta["sql"].lstrip().upper().startswith("SELECT")
    ]


def _usuario(nomina_user):
    return grant_nomina_permissions(nomina_user, "liquidar")


def _liquidar_mes(user, empleado, anio, mes):
    fin = date(anio, mes, monthrange(anio, mes)[1])
    return LiquidacionService.liquidar_empleado(
        user,
        empleado_id=empleado.pk,
        fecha_inicio=date(anio, mes, 1),
        fecha_fin=fin,
    )


@pytest.mark.django_db
def test_desprendible_solo_usa_lineas_de_empleado(
    api_client, nomina_user, catalogos_mensual, monkeypatch
):
    seed_catalogos_liquidacion()
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "610100201", nombre1="Ana", apellido1="López")
    crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2000000.00"),
        fecha_ingreso=date(2026, 9, 1),
    )
    contrato = empleado.contratos.order_by("-id").first()
    contrato.cuenta_bancaria = "0011223344"
    contrato.save(update_fields=["cuenta_bancaria", "updated_at"])
    detalle = _liquidar_mes(user, empleado, 2026, 9)
    salario = detalle.conceptos_calculados.get(codigo="SALARIO")
    salario.cantidad = Decimal("30")
    salario.save(update_fields=["cantidad"])
    monkeypatch.setattr(
        "ewoa.nomina.services.informe_nomina_service.get_current_empresa",
        lambda: SimpleNamespace(
            nit="900123456",
            razon_social="Oceanic SAS",
            telefono="3001112233",
            email="nomina@oceanic.test",
            direccion="Calle 10",
        ),
    )
    filas = InformeNominaService.contexto_desprendibles(
        user, encabezado_id=detalle.encabezado_id, empleado_id=empleado.pk
    )
    codigos = {linea["codigo"] for linea in filas[0]["lineas"]}
    assert "SALARIO" in codigos
    assert "SALUD_EMP" in codigos
    assert "SALUD_PAT" not in codigos
    assert "CESANTIAS" not in codigos
    assert "ARL" not in codigos
    html = render_to_string("nomina/desprendible.html", filas[0])
    assert "Salud empleador" not in html
    assert "Cesantías" not in html
    assert filas[0]["nombre"] in html
    assert filas[0]["neto"] in html
    assert "900.123.456" in html or "900123456" in html
    assert "0011223344" in html
    assert "30,00" in html
    assert filas[0]["total_devengos"] in html
    assert filas[0]["total_deducidos"] in html
    planilla = InformeNominaService.contexto_planilla(
        user, encabezado_id=detalle.encabezado_id
    )
    assert planilla["total_neto"] == filas[0]["neto"]
    assert planilla["empleados"][0]["lineas"] == filas[0]["lineas"]

    api_client.force_authenticate(user=user)
    pdf = api_client.get(
        URL_DESPRENDIBLE,
        {"encabezado": detalle.encabezado_id, "empleado": empleado.pk},
    )
    assert pdf.status_code == 200
    assert pdf["Content-Type"] == "application/pdf"
    paquete = api_client.get(
        URL_DESPRENDIBLE,
        {"encabezado": detalle.encabezado_id},
        HTTP_ACCEPT="application/pdf",
    )
    assert paquete.status_code == 200
    assert paquete["Content-Type"] == "application/pdf"
    contenido = b"".join(paquete.streaming_content)
    assert contenido.startswith(b"%PDF")
    reporte = api_client.get(
        URL_PLANILLA,
        {"encabezado": detalle.encabezado_id},
        HTTP_ACCEPT="application/pdf",
    )
    assert reporte.status_code == 200
    assert reporte["Content-Type"] == "application/pdf"
    assert b"".join(reporte.streaming_content).startswith(b"%PDF")


@pytest.mark.django_db
def test_nomina_sin_liquidar_rechaza_el_informe(
    api_client, nomina_user, catalogos_mensual
):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "610100202")
    crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000"),
        fecha_ingreso=date(2026, 9, 1),
    )
    encabezado = LiquidacionService.crear_borrador(
        user,
        tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
        anio=2026,
        mes=9,
        quincena=None,
        nombre="Nomina prueba",
    )
    with pytest.raises(NominaValidationError) as exc:
        InformeNominaService.contexto_desprendibles(user, encabezado_id=encabezado.pk)
    assert "no está liquidada" in exc.value.detail["message"]
    api_client.force_authenticate(user=user)
    respuesta = api_client.get(URL_DESPRENDIBLE, {"encabezado": encabezado.pk})
    assert respuesta.status_code == 400
    assert "no está liquidada" in respuesta.data["message"]


@pytest.mark.django_db
def test_certificado_usa_contrato_activo_o_el_ultimo(
    api_client, nomina_user, catalogos_mensual
):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "610100203", nombre1="Luis", apellido1="Díaz")
    antiguo = crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1000000.00"),
        fecha_ingreso=date(2026, 1, 15),
    )
    antiguo.cargo = CargoFactory(descripcion="Auxiliar")
    antiguo.save(update_fields=["cargo", "updated_at"])
    motivo = RetiroMotivoFactory()
    ContratoEmpleadoService.retirar(
        user,
        antiguo.pk,
        {"fecha_retiro": date(2026, 3, 1), "retiro_motivo": motivo},
    )
    ultimo = InformeNominaService.contexto_certificado(user, empleado_id=empleado.pk)
    assert ultimo["cargo"] == "Auxiliar"
    assert ultimo["salario"] == "1.000.000,00"
    assert ultimo["fecha_ingreso"] == "15/01/2026"
    assert ultimo["identificacion"] == empleado.identificacion

    vigente = crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2500000.00"),
        fecha_ingreso=date(2026, 4, 1),
    )
    vigente.cargo = CargoFactory(descripcion="Analista")
    vigente.save(update_fields=["cargo", "updated_at"])
    actual = InformeNominaService.contexto_certificado(user, empleado_id=empleado.pk)
    assert actual["nombre"] == empleado.nombre_completo
    assert actual["cargo"] == "Analista"
    assert actual["salario"] == "2.500.000,00"
    assert actual["fecha_ingreso"] == "01/04/2026"
    html = render_to_string("nomina/certificado_laboral.html", actual)
    assert actual["nombre"] in html
    assert actual["identificacion"] in html
    assert "Analista" in html
    assert "2.500.000,00" in html
    assert "01/04/2026" in html
    assert "Auxiliar" not in html

    api_client.force_authenticate(user=user)
    pdf = api_client.get(
        URL_CERTIFICADO,
        {"empleado": empleado.pk},
        HTTP_ACCEPT="application/pdf",
    )
    assert pdf.status_code == 200
    assert pdf["Content-Type"] == "application/pdf"
    assert b"".join(pdf.streaming_content).startswith(b"%PDF")


@pytest.mark.django_db
def test_archivo_bancario_omite_contrato_sin_cuenta(  # pylint: disable=too-many-locals
    api_client, nomina_user, catalogos_mensual
):
    seed_catalogos_liquidacion()
    user = _usuario(nomina_user)
    banco = BancoCaja.objects.create(descripcion="Banco D6 prueba")
    con_cuenta = crear_empleado(user, "610100301", nombre1="Ana", apellido1="Paga")
    sin_cuenta = crear_empleado(user, "610100302", nombre1="Luis", apellido1="Caja")
    sin_banco = crear_empleado(user, "610100303", nombre1="Mara", apellido1="Efectivo")
    contrato_ok = crear_contrato(
        user,
        con_cuenta,
        catalogos_mensual,
        salario_basico=Decimal("2000000.00"),
        fecha_ingreso=date(2026, 9, 1),
    )
    contrato_sin_cuenta = crear_contrato(
        user,
        sin_cuenta,
        catalogos_mensual,
        salario_basico=Decimal("2000000.00"),
        fecha_ingreso=date(2026, 9, 1),
    )
    contrato_sin_banco = crear_contrato(
        user,
        sin_banco,
        catalogos_mensual,
        salario_basico=Decimal("2000000.00"),
        fecha_ingreso=date(2026, 9, 1),
    )
    contrato_ok.banco = banco
    contrato_ok.cuenta_bancaria = "0011223344"
    contrato_ok.tipo_cuenta = "A"
    contrato_ok.save(
        update_fields=["banco", "cuenta_bancaria", "tipo_cuenta", "updated_at"]
    )
    contrato_sin_cuenta.banco = banco
    contrato_sin_cuenta.cuenta_bancaria = ""
    contrato_sin_cuenta.save(update_fields=["banco", "cuenta_bancaria", "updated_at"])
    contrato_sin_banco.cuenta_bancaria = "999"
    contrato_sin_banco.save(update_fields=["cuenta_bancaria", "updated_at"])
    assert contrato_ok.forma_pago_id is None
    for empleado in (con_cuenta, sin_cuenta, sin_banco):
        _liquidar_mes(user, empleado, 2026, 9)
    encabezado_id = NominaDetalle.objects.get(empleado=con_cuenta).encabezado_id

    con_cuenta.nombre_completo = "=Ana Paga"
    con_cuenta.save(update_fields=["nombre_completo", "updated_at"])

    api_client.force_authenticate(user=user)
    respuesta = api_client.get(URL_BANCO, {"encabezado": encabezado_id})
    assert respuesta.status_code == 200
    motivos = {fila["motivo"] for fila in respuesta.data["excluidos"]}
    assert motivos == {MOTIVO_SIN_CUENTA, MOTIVO_SIN_BANCO, MOTIVO_OTRO_BANCO}
    excluidos = {fila["identificacion"] for fila in respuesta.data["excluidos"]}
    assert excluidos == {
        con_cuenta.identificacion,
        sin_cuenta.identificacion,
        sin_banco.identificacion,
    }
    assert respuesta.data["incluidos"] == []
    assert respuesta.data["contenido"] == ""

    descarga = api_client.get(
        URL_BANCO, {"encabezado": encabezado_id, "descargar": "1"}
    )
    assert descarga.status_code == 400


def _muestra(nombre: str) -> str:
    ruta = Path(__file__).parent / "fixtures" / "bancos" / nombre
    return ruta.read_text(encoding="latin-1").splitlines()[0]


def test_bogota_respeta_la_fila_de_muestra():
    detalle = _muestra("bogota-detalle.txt")
    generado = detalle_bogota(
        tipo_cuenta="C",
        cuenta="01093536815",
        nombre="BLANDON GARCIA ANDRES FELIPE",
        identificacion="1093536815",
        centavos=90000100,
    )
    assert len(generado) == 250
    assert generado[0:13] == detalle[0:13]
    assert generado[13:53] == detalle[13:53]
    assert generado[53:72] == detalle[53:72]
    assert generado[72:107] == detalle[72:107]


def test_bbva_respeta_la_fila_de_muestra():
    detalle = _muestra("bbva-detalle.txt")
    generado = detalle_bbva(
        identificacion="1093536815",
        cuenta="01093536815",
        nombre="ANDRES FELIPE BLANDON GARCIA",
        centavos=90000100,
        fecha=date(2026, 11, 5),
    )
    assert len(generado) == 281
    assert generado[0:8] == detalle[0:8]
    assert generado[8:62] == detalle[8:62]
    assert generado[62:85] == detalle[62:85]
    assert generado[85:115] == detalle[85:115]
    assert generado[240:251] == detalle[240:251]


def test_caja_social_respeta_la_fila_de_muestra():
    detalle = _muestra("caja-social-detalle.txt")
    generado = detalle_caja_social(
        tipo_cuenta="3",
        identificacion="1093536815",
        cuenta="1093536815",
        nombre="ANDRES FELIPE BLANDON V",
        centavos=90000100,
        fecha=date(2026, 10, 15),
    )
    assert len(generado) == 160
    assert generado[0:56] == detalle[0:56]
    assert generado[56:91] == detalle[56:91]
    assert generado[93:111] == detalle[93:111]


def test_colpatria_respeta_la_fila_de_muestra():
    detalle = _muestra("colpatria-detalle.txt")
    generado = detalle_colpatria(
        identificacion="10888271023",
        cuenta="1088271023",
        nombre="BUENO ANDICA DIDIER FERNANDO",
        centavos=100000100,
        fecha=date(2026, 11, 5),
    )
    assert len(generado) == 280
    assert generado[0:90] == detalle[0:90]
    assert generado[136:144] == detalle[136:144]


def test_davivienda_escribe_el_neto_en_centavos():
    linea = linea_davivienda(
        identificacion="42012046",
        cuenta="070300020000",
        centavos=710026,
    )
    assert linea == "42012046,02,070300020000,CA,51,710026"


def test_pab1_respeta_la_fila_de_muestra():
    detalle = _muestra("pab1-detalle.txt")
    generado = detalle_pab1(
        identificacion="42012046",
        nombre="ADRIANA MARIA SOTO RAMIREZ",
        cuenta="070300020000",
        centavos=710026,
    )
    assert len(generado) == 121
    assert generado[1:16] == detalle[1:16]
    assert generado[16:46] == detalle[16:46]
    assert generado[46:66] == detalle[46:66]
    assert generado[73:90] == detalle[73:90]
    assert generado[109:121] == detalle[109:121]
    cabecera = _muestra("pab1-cabecera.txt")
    armada = cabecera_pab1("891400819", date(2026, 9, 15), 408, 458340563)
    assert len(armada) == 115
    assert armada[0:17] == cabecera[0:17]
    assert armada[32:69] == cabecera[32:69]
    assert armada[86:115] == cabecera[86:115]


def test_pab2_respeta_la_fila_de_muestra():
    detalle = _muestra("pab2-detalle.txt")
    generado = detalle_pab2(
        identificacion="42012046",
        nombre="ADRIANA MARIA SOTO RAMIREZ",
        cuenta="070300020000",
        centavos=710026,
        fecha=date(2026, 9, 15),
    )
    assert len(generado) == 264
    assert generado[0:1] == detalle[0:1]
    assert generado[1:16] == detalle[1:16]
    assert generado[16:46] == detalle[16:46]
    assert generado[46:67] == detalle[46:67]
    assert generado[72:73] == detalle[72:73] == "S"
    assert generado[73:75] == detalle[73:75]
    assert generado[77:92] == detalle[77:92]
    assert generado[92:100] == detalle[92:100]
    assert generado[100:115] == detalle[100:115]


def test_pab3_respeta_la_fila_de_muestra():
    detalle = _muestra("pab3-detalle.txt")
    generado = detalle_pab3(
        identificacion="42012046",
        nombre="ADRIANA MARIA SOTO RAMIREZ",
        cuenta="070300020000",
        centavos=710026,
        fecha=date(2026, 9, 15),
    )
    assert len(generado) == 270
    assert generado[0:1] == detalle[0:1]
    assert generado[1:16] == detalle[1:16]
    assert generado[16:46] == detalle[16:46]
    assert generado[46:67] == detalle[46:67]
    assert generado[72:73] == detalle[72:73] == "S"
    assert generado[73:75] == detalle[73:75]
    assert generado[75:90] == detalle[75:90]
    assert generado[92:100] == detalle[92:100]


def test_sap_respeta_la_fila_de_muestra():
    detalle = _muestra("sap-detalle.txt")
    generado = detalle_sap(
        identificacion="42012046",
        nombre="ADRIANA MARIA SOTO RAMIREZ",
        cuenta="070300020000",
        centavos=710026,
    )
    assert len(generado) == 95
    assert generado[0:16] == detalle[0:16]
    assert generado[16:34] == detalle[16:34]
    assert generado[34:56] == detalle[34:56]
    assert generado[60:61] == detalle[60:61] == "S"
    assert generado[61:63] == detalle[61:63]
    assert generado[63:73] == detalle[63:73]
    assert generado[86:95] == detalle[86:95]


def test_plano_fijo_sale_en_un_byte_por_caracter():
    linea = detalle_pab1(
        identificacion="42012046",
        nombre="MUÑOZ PEÑA",
        cuenta="070300020000",
        centavos=710026,
    )
    datos = {
        "nombre_archivo": "pab-1.0.txt",
        "archivos": [{"nombre": "pab-1.0.txt", "contenido": linea + "\n"}],
    }
    respuesta = _respuesta_descarga(datos)
    cuerpo = respuesta.content
    assert respuesta["Content-Type"] == "text/plain; charset=iso-8859-1"
    assert len(cuerpo) == len(linea) + 1
    assert cuerpo[75:90] == b"000000000710026"
    rara = detalle_pab1(
        identificacion="42012046",
        nombre="PEÑA\u20ac",
        cuenta="070300020000",
        centavos=710026,
    )
    rara_datos = {
        "nombre_archivo": "pab-1.0.txt",
        "archivos": [{"nombre": "pab-1.0.txt", "contenido": rara + "\n"}],
    }
    rara_cuerpo = _respuesta_descarga(rara_datos).content
    assert len(rara_cuerpo) == len(rara) + 1
    assert rara_cuerpo[75:90] == b"000000000710026"
    assert b"?" in rara_cuerpo
    zip_datos = {
        "nombre_archivo": "archivo-bancario.zip",
        "archivos": [
            {"nombre": "pab-1.0.txt", "contenido": linea + "\n"},
            {
                "nombre": "davivienda.csv",
                "contenido": "42012046,02,070300020000,CA,51,710026\n",
            },
        ],
    }
    paquete = _respuesta_descarga(zip_datos)
    assert paquete["Content-Type"] == "application/zip"
    archivo = zipfile.ZipFile(BytesIO(paquete.content))
    plano = archivo.read("pab-1.0.txt")
    assert len(plano) == len(linea) + 1
    assert plano[75:90] == b"000000000710026"
    csv = archivo.read("davivienda.csv").decode("utf-8")
    assert csv.startswith("42012046,02,")


@pytest.mark.django_db
def test_bancolombia_sin_formato_queda_excluido(  # pylint: disable=too-many-locals
    api_client, nomina_user, catalogos_mensual
):
    seed_catalogos_liquidacion()
    user = _usuario(nomina_user)
    banco = BancoCaja.objects.create(descripcion="Bancolombia")
    empleado = crear_empleado(user, "42012046", nombre1="Adriana", apellido1="Soto")
    contrato = crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("3000000.00"),
        fecha_ingreso=date(2026, 9, 1),
    )
    contrato.banco = banco
    contrato.cuenta_bancaria = "070300020000"
    contrato.save(update_fields=["banco", "cuenta_bancaria", "updated_at"])
    _liquidar_mes(user, empleado, 2026, 9)
    encabezado_id = NominaDetalle.objects.get(empleado=empleado).encabezado_id
    config = NominaEmpresaConfig.obtener()
    config.formato_bancolombia = ""
    config.save(update_fields=["formato_bancolombia", "updated_at"])

    api_client.force_authenticate(user=user)
    respuesta = api_client.get(URL_BANCO, {"encabezado": encabezado_id})
    assert respuesta.status_code == 200
    assert respuesta.data["incluidos"] == []
    assert respuesta.data["excluidos"][0]["motivo"] == MOTIVO_SIN_FORMATO
    assert respuesta.data["excluidos"][0]["identificacion"] == "42012046"


@pytest.mark.django_db
# pylint: disable=too-many-locals
def test_formato_bancolombia_desconocido_no_arma_archivo(
    api_client, nomina_user, catalogos_mensual
):
    seed_catalogos_liquidacion()
    user = _usuario(nomina_user)
    banco = BancoCaja.objects.create(descripcion="Bancolombia")
    empleado = crear_empleado(user, "42012049", nombre1="Pablo", apellido1="Forma")
    contrato = crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("3000000.00"),
        fecha_ingreso=date(2026, 9, 1),
    )
    contrato.banco = banco
    contrato.cuenta_bancaria = "070300020000"
    contrato.save(update_fields=["banco", "cuenta_bancaria", "updated_at"])
    _liquidar_mes(user, empleado, 2026, 9)
    encabezado_id = NominaDetalle.objects.get(empleado=empleado).encabezado_id
    config = NominaEmpresaConfig.obtener()
    config.formato_bancolombia = "pab 1"
    config.save(update_fields=["formato_bancolombia", "updated_at"])

    api_client.force_authenticate(user=user)
    respuesta = api_client.get(URL_BANCO, {"encabezado": encabezado_id})
    assert respuesta.status_code == 400
    assert respuesta.data["message"] == "Formato Bancolombia no válido."
    assert respuesta.data["errors"][0]["field"] == "formato_bancolombia"

    config.formato_bancolombia = "PAB1"
    config.save(update_fields=["formato_bancolombia", "updated_at"])
    aceptado = api_client.get(URL_BANCO, {"encabezado": encabezado_id})
    assert aceptado.status_code == 200
    assert aceptado.data["incluidos"][0]["identificacion"] == "42012049"
    descarga = api_client.get(
        URL_BANCO,
        {"encabezado": encabezado_id, "descargar": "1"},
        HTTP_ACCEPT="text/plain, application/zip",
    )
    assert descarga.status_code == 200
    assert "attachment" in descarga["Content-Disposition"]
    assert descarga.content


@pytest.mark.django_db
# pylint: disable=too-many-locals
def test_config_guarda_formato_y_cuenta_sin_escribirla_en_el_plano(
    api_client, nomina_user, catalogos_mensual
):
    seed_catalogos_liquidacion()
    user = grant_nomina_permissions(
        nomina_user,
        "liquidar",
        "view_nominaempresaconfig",
        "change_nominaempresaconfig",
    )
    banco = BancoCaja.objects.create(descripcion="Bancolombia")
    empleado = crear_empleado(user, "42012050", nombre1="Celia", apellido1="Cuenta")
    contrato = crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("3000000.00"),
        fecha_ingreso=date(2026, 9, 1),
    )
    contrato.banco = banco
    contrato.cuenta_bancaria = "070300020000"
    contrato.save(update_fields=["banco", "cuenta_bancaria", "updated_at"])
    _liquidar_mes(user, empleado, 2026, 9)
    encabezado_id = NominaDetalle.objects.get(empleado=empleado).encabezado_id
    cuenta = "999000111222"

    api_client.force_authenticate(user=user)
    guardado = api_client.patch(
        "/api/nomina/config-empresa/1/",
        {
            "formato_bancolombia": "pab1",
            "cuenta_pagadora": cuenta,
            "tipo_cuenta_pagadora": "A",
        },
        format="json",
    )
    assert guardado.status_code == 200
    assert guardado.data["formato_bancolombia"] == "pab1"
    assert guardado.data["cuenta_pagadora"] == cuenta

    lectura = api_client.get("/api/nomina/config-empresa/")
    assert lectura.data["formato_bancolombia"] == "pab1"
    assert lectura.data["cuenta_pagadora"] == cuenta

    archivo = api_client.get(URL_BANCO, {"encabezado": encabezado_id})
    assert archivo.status_code == 200
    assert archivo.data["incluidos"][0]["identificacion"] == "42012050"
    assert cuenta not in archivo.data["contenido"]

    rechazo = api_client.patch(
        "/api/nomina/config-empresa/1/",
        {"formato_bancolombia": "otro"},
        format="json",
    )
    assert rechazo.status_code == 400
    assert rechazo.data["errors"][0]["field"] == "formato_bancolombia"
    assert NominaEmpresaConfig.obtener().formato_bancolombia == "pab1"


@pytest.mark.django_db
def test_neto_no_positivo_queda_fuera_del_plano(  # pylint: disable=too-many-locals
    api_client, nomina_user, catalogos_mensual
):
    seed_catalogos_liquidacion()
    user = _usuario(nomina_user)
    banco = BancoCaja.objects.create(descripcion="Bancolombia")
    empleado = crear_empleado(user, "42012048", nombre1="Nora", apellido1="Negativo")
    contrato = crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("3000000.00"),
        fecha_ingreso=date(2026, 9, 1),
    )
    contrato.banco = banco
    contrato.cuenta_bancaria = "070300020000"
    contrato.save(update_fields=["banco", "cuenta_bancaria", "updated_at"])
    _liquidar_mes(user, empleado, 2026, 9)
    detalle = NominaDetalle.objects.get(empleado=empleado)
    detalle.neto = Decimal("-100.50")
    detalle.save(update_fields=["neto", "updated_at"])
    config = NominaEmpresaConfig.obtener()
    config.formato_bancolombia = "pab1"
    config.save(update_fields=["formato_bancolombia", "updated_at"])

    api_client.force_authenticate(user=user)
    respuesta = api_client.get(URL_BANCO, {"encabezado": detalle.encabezado_id})

    assert respuesta.status_code == 200
    assert respuesta.data["incluidos"] == []
    assert respuesta.data["excluidos"][0]["motivo"] == MOTIVO_NETO
    assert respuesta.data["contenido"] == ""

    detalle.neto = Decimal("0")
    detalle.save(update_fields=["neto", "updated_at"])
    respuesta = api_client.get(URL_BANCO, {"encabezado": detalle.encabezado_id})
    assert respuesta.data["incluidos"] == []
    assert respuesta.data["excluidos"][0]["motivo"] == MOTIVO_NETO


@pytest.mark.django_db
def test_pab1_y_davivienda_salen_en_el_zip(  # pylint: disable=too-many-locals
    api_client, nomina_user, catalogos_mensual
):
    seed_catalogos_liquidacion()
    user = _usuario(nomina_user)
    bancolombia = BancoCaja.objects.create(descripcion="Bancolombia")
    davivienda = BancoCaja.objects.create(descripcion="Davivienda")
    empleado_b = crear_empleado(user, "42012046", nombre1="Adriana", apellido1="Soto")
    empleado_d = crear_empleado(user, "42012047", nombre1="Luis", apellido1="Mesa")
    contrato_b = crear_contrato(
        user,
        empleado_b,
        catalogos_mensual,
        salario_basico=Decimal("3000000.00"),
        fecha_ingreso=date(2026, 9, 1),
    )
    contrato_d = crear_contrato(
        user,
        empleado_d,
        catalogos_mensual,
        salario_basico=Decimal("3000000.00"),
        fecha_ingreso=date(2026, 9, 1),
    )
    contrato_b.banco = bancolombia
    contrato_b.cuenta_bancaria = "7030002000"
    contrato_b.save(update_fields=["banco", "cuenta_bancaria", "updated_at"])
    contrato_d.banco = davivienda
    contrato_d.cuenta_bancaria = "070300020000"
    contrato_d.save(update_fields=["banco", "cuenta_bancaria", "updated_at"])
    _liquidar_mes(user, empleado_b, 2026, 9)
    _liquidar_mes(user, empleado_d, 2026, 9)
    encabezado_id = NominaDetalle.objects.get(empleado=empleado_b).encabezado_id
    config = NominaEmpresaConfig.obtener()
    config.formato_bancolombia = "pab1"
    config.cuenta_pagadora = "12345678901"
    config.tipo_cuenta_pagadora = "CA"
    config.save(
        update_fields=[
            "formato_bancolombia",
            "cuenta_pagadora",
            "tipo_cuenta_pagadora",
            "updated_at",
        ]
    )
    api_client.force_authenticate(user=user)
    respuesta = api_client.get(URL_BANCO, {"encabezado": encabezado_id})
    assert respuesta.status_code == 200
    incluidos = {fila["identificacion"]: fila for fila in respuesta.data["incluidos"]}
    assert set(incluidos) == {"42012046", "42012047"}
    assert respuesta.data["contenido"] == ""
    descarga = api_client.get(
        URL_BANCO, {"encabezado": encabezado_id, "descargar": "1"}
    )
    assert descarga.status_code == 200
    assert descarga["Content-Type"] == "application/zip"
    paquete = zipfile.ZipFile(BytesIO(descarga.content))
    nombres = set(paquete.namelist())
    assert nombres == {"pab-1.0.txt", "davivienda.csv"}
    plano = paquete.read("pab-1.0.txt").decode("utf-8").splitlines()
    assert len(plano[0]) == 115
    assert len(plano[1]) == 121
    monto = f"{incluidos['42012046']['centavos']:015d}"
    assert plano[1][75:90] == monto
    csv = paquete.read("davivienda.csv").decode("utf-8").splitlines()
    centavos = incluidos["42012047"]["centavos"]
    assert csv == [f"42012047,02,070300020000,CA,51,{centavos}"]


@pytest.mark.django_db
def test_dotacion_no_cambia_la_liquidacion(api_client, nomina_user, catalogos_mensual):
    seed_catalogos_liquidacion()
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "610100401")
    crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2000000.00"),
        fecha_ingreso=date(2026, 9, 1),
    )
    detalle = _liquidar_mes(user, empleado, 2026, 9)
    neto = detalle.neto
    conceptos = detalle.conceptos_calculados.count()
    provisiones = ProvisionMovimiento.objects.filter(empleado=empleado).count()

    api_client.force_authenticate(user=user)
    creada = api_client.post(
        URL_DOTACION,
        {
            "empleado": empleado.pk,
            "fecha": "2026-09-15",
            "descripcion": "Camisa y pantalón",
            "valor": "85000",
        },
        format="json",
    )
    assert creada.status_code == 201
    assert creada.data["descripcion"] == "Camisa y pantalón"
    assert creada.data["activo"] is True
    lista = api_client.get(URL_DOTACION, {"empleado": empleado.pk})
    assert len(lista.data) == 1
    detalle.refresh_from_db()
    assert detalle.neto == neto
    assert detalle.conceptos_calculados.count() == conceptos
    assert ProvisionMovimiento.objects.filter(empleado=empleado).count() == provisiones

    borrada = api_client.delete(f"{URL_DOTACION}{creada.data['id']}/")
    assert borrada.status_code == 204
    entrega = DotacionEntrega.objects.get(pk=creada.data["id"])
    assert entrega.activo is False
    assert api_client.get(URL_DOTACION).data == []
    detalle.refresh_from_db()
    assert detalle.neto == neto


@pytest.mark.django_db
def test_dotacion_se_edita(api_client, nomina_user):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "610100402")
    otro = crear_empleado(user, "610100403", nombre1="Elena", apellido1="Mora")
    api_client.force_authenticate(user=user)
    creada = api_client.post(
        URL_DOTACION,
        {
            "empleado": empleado.pk,
            "fecha": "2026-09-15",
            "descripcion": "Camisa",
            "valor": "45000",
        },
        format="json",
    )
    assert creada.status_code == 201

    editada = api_client.patch(
        f"{URL_DOTACION}{creada.data['id']}/",
        {
            "empleado": otro.pk,
            "fecha": "2026-10-02",
            "descripcion": "Botas",
        },
        format="json",
    )

    assert editada.status_code == 200, editada.content
    assert editada.data["descripcion"] == "Botas"
    assert editada.data["empleado"] == otro.pk
    assert editada.data["fecha"] == "2026-10-02"


def _crear_dotacion(api_client, empleado, **cambios):
    payload = {
        "empleado": empleado.pk,
        "fecha": "2026-09-15",
        "descripcion": "Camisa",
        "valor": "45000",
    }
    payload.update(cambios)
    return api_client.post(URL_DOTACION, payload, format="json")


@pytest.mark.django_db
def test_dotacion_rechaza_la_misma_entrega_el_mismo_dia(api_client, nomina_user):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "610100404")
    api_client.force_authenticate(user=user)
    primera = _crear_dotacion(api_client, empleado)
    assert primera.status_code == 201

    repetida = _crear_dotacion(api_client, empleado, descripcion=" camisa ")
    assert repetida.status_code == 400
    assert "15/09/2026" in repetida.data["message"]

    otra = _crear_dotacion(api_client, empleado, descripcion="Botas")
    assert otra.status_code == 201


@pytest.mark.django_db
def test_dotacion_permite_la_misma_descripcion_en_otra_fecha(api_client, nomina_user):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "610100405")
    api_client.force_authenticate(user=user)
    assert _crear_dotacion(api_client, empleado).status_code == 201
    siguiente = _crear_dotacion(api_client, empleado, fecha="2026-10-15")
    assert siguiente.status_code == 201


@pytest.mark.django_db
def test_dotacion_desactivada_no_bloquea_otra_entrega(api_client, nomina_user):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "610100406")
    api_client.force_authenticate(user=user)
    primera = _crear_dotacion(api_client, empleado)
    assert primera.status_code == 201
    borrada = api_client.delete(f"{URL_DOTACION}{primera.data['id']}/")
    assert borrada.status_code == 204
    nueva = _crear_dotacion(api_client, empleado)
    assert nueva.status_code == 201


@pytest.mark.django_db
def test_dotacion_editar_el_valor_no_es_duplicado(api_client, nomina_user):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "610100407")
    api_client.force_authenticate(user=user)
    creada = _crear_dotacion(api_client, empleado)
    assert creada.status_code == 201
    editada = api_client.patch(
        f"{URL_DOTACION}{creada.data['id']}/",
        {"valor": "50000"},
        format="json",
    )
    assert editada.status_code == 200
    assert editada.data["valor"] == "50000.000000"

    otra = _crear_dotacion(api_client, empleado, descripcion="Botas")
    assert otra.status_code == 201
    choque = api_client.patch(
        f"{URL_DOTACION}{otra.data['id']}/",
        {"descripcion": "Camisa"},
        format="json",
    )
    assert choque.status_code == 400


@pytest.mark.django_db
def test_liquidacion_contrato_corrige_solo_el_motivo(
    api_client, nomina_user, catalogos_mensual
):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "610100490", nombre1="Lina", apellido1="Paz")
    contrato = crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        fecha_ingreso=date(2026, 1, 15),
    )
    motivo = RetiroMotivoFactory(descripcion="Renuncia liquidacion")
    otro = RetiroMotivoFactory(descripcion="Mutuo acuerdo liquidacion")
    contrato.estado_contrato = EstadoContratoChoices.RETIRADO
    contrato.fecha_retiro = date(2026, 10, 15)
    contrato.retiro_motivo = motivo
    contrato.save()
    liquidacion = LiquidacionContrato.objects.create(
        empleado=empleado,
        contrato=contrato,
        fecha_retiro=date(2026, 10, 15),
        retiro_motivo=motivo,
        neto_pendiente=Decimal("100000"),
        provision_pagada=Decimal("20000"),
        valor_indemnizacion=Decimal("0"),
    )
    api_client.force_authenticate(user=user)

    lista = api_client.get(URL_LIQUIDACION, {"empleado": empleado.pk})
    assert lista.status_code == 200
    assert lista.data[0]["retiro_motivo_nombre"] == "Renuncia liquidacion"
    assert lista.data[0]["neto_pendiente"] == "100000.000000"

    bloqueado = api_client.patch(
        f"{URL_LIQUIDACION}{liquidacion.pk}/",
        {"fecha_retiro": "2026-10-20", "retiro_motivo": otro.pk},
        format="json",
    )
    assert bloqueado.status_code == 400

    editada = api_client.patch(
        f"{URL_LIQUIDACION}{liquidacion.pk}/",
        {"retiro_motivo": otro.pk},
        format="json",
    )
    assert editada.status_code == 200, editada.content
    assert editada.data["retiro_motivo"] == otro.pk
    assert editada.data["neto_pendiente"] == "100000.000000"
    contrato.refresh_from_db()
    assert contrato.retiro_motivo_id == otro.pk
    liquidacion.refresh_from_db()
    assert liquidacion.fecha_retiro == date(2026, 10, 15)


@pytest.mark.django_db
def test_liquidacion_contrato_paga_saldo_y_nomina_pendiente(
    api_client, nomina_user, catalogos_mensual
):
    seed_catalogos_liquidacion()
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "610100501", nombre1="Nora", apellido1="Gil")
    contrato = crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2000000.00"),
        fecha_ingreso=date(2026, 9, 1),
    )
    motivo = RetiroMotivoFactory(descripcion="Renuncia voluntaria D6")
    septiembre = _liquidar_mes(user, empleado, 2026, 9)
    permiso_contrato = Permission.objects.get(
        codename="change_contratoempleado",
        content_type__app_label="nomina",
    )
    user.user_permissions.remove(permiso_contrato)
    user = type(user).objects.get(pk=user.pk)

    api_client.force_authenticate(user=user)
    respuesta = api_client.post(
        URL_LIQUIDACION,
        {
            "empleado": empleado.pk,
            "fecha_retiro": "2026-10-15",
            "retiro_motivo": motivo.pk,
        },
        format="json",
    )
    assert respuesta.status_code == 201, respuesta.data
    octubre = NominaDetalle.objects.get(
        empleado=empleado,
        encabezado__fecha_inicio=date(2026, 10, 1),
    )
    assert octubre.estado == "liquidada"
    assert octubre.dias_netos == Decimal("15")
    assert Decimal(respuesta.data["neto_pendiente"]) == octubre.neto
    assert Decimal(respuesta.data["neto_pendiente"]) != (septiembre.neto + octubre.neto)
    assert respuesta.data["estado_contrato"] == EstadoContratoChoices.RETIRADO
    contrato.refresh_from_db()
    assert contrato.estado_contrato == EstadoContratoChoices.RETIRADO
    assert contrato.fecha_retiro == date(2026, 10, 15)
    assert contrato.retiro_motivo_id == motivo.pk

    causado = (
        ProvisionMovimiento.objects.filter(
            empleado=empleado,
            tipo=TipoProvisionMovimiento.CAUSACION,
        )
        .exclude(codigo="VACACIONES_PROV")
        .aggregate(total=Sum("valor"))["total"]
    )
    assert Decimal(respuesta.data["provision_pagada"]) == causado
    assert ProvisionMovimiento.objects.filter(
        detalle=septiembre, tipo=TipoProvisionMovimiento.CAUSACION
    ).exists()
    assert ProvisionMovimiento.objects.filter(
        detalle=octubre, tipo=TipoProvisionMovimiento.CAUSACION
    ).exists()
    pagos = ProvisionMovimiento.objects.filter(
        liquidacion_contrato_id=respuesta.data["id"],
        tipo=TipoProvisionMovimiento.PAGO,
    )
    assert set(pagos.values_list("codigo", flat=True)) == {
        "CESANTIAS",
        "INT_CESANTIAS",
        "PRIMA",
    }
    saldos = ProvisionService.consultar(empleado.pk)[0]["saldos"]
    for codigo in ("CESANTIAS", "INT_CESANTIAS", "PRIMA"):
        assert Decimal(saldos[codigo]["saldo"]) == 0
    assert Decimal(saldos["VACACIONES_PROV"]["saldo"]) > 0
    assert not NominaConceptoCalculado.objects.filter(
        detalle__empleado=empleado,
        codigo__icontains="indemn",
    ).exists()


@pytest.mark.django_db
def test_liquidacion_contrato_no_cierra_la_nomina_de_los_demas(
    api_client, nomina_user, catalogos_mensual
):
    seed_catalogos_liquidacion()
    user = _usuario(nomina_user)
    sale = crear_empleado(user, "610100511", nombre1="Nora", apellido1="Gil")
    queda = crear_empleado(user, "610100512", nombre1="Omar", apellido1="Diaz")
    contrato = crear_contrato(
        user,
        sale,
        catalogos_mensual,
        salario_basico=Decimal("2000000.00"),
        fecha_ingreso=date(2026, 9, 1),
    )
    crear_contrato(
        user,
        queda,
        catalogos_mensual,
        salario_basico=Decimal("1800000.00"),
        fecha_ingreso=date(2026, 9, 1),
    )
    motivo = RetiroMotivoFactory(descripcion="Renuncia voluntaria D6 par")
    _liquidar_mes(user, sale, 2026, 9)

    api_client.force_authenticate(user=user)
    respuesta = api_client.post(
        URL_LIQUIDACION,
        {
            "empleado": sale.pk,
            "fecha_retiro": "2026-10-15",
            "retiro_motivo": motivo.pk,
        },
        format="json",
    )
    assert respuesta.status_code == 201, respuesta.data
    octubre = NominaDetalle.objects.get(
        empleado=sale,
        encabezado__fecha_inicio=date(2026, 10, 1),
    )
    companero = NominaDetalle.objects.get(
        empleado=queda,
        encabezado_id=octubre.encabezado_id,
    )
    assert octubre.estado == EstadoNominaChoices.LIQUIDADA
    assert companero.estado == EstadoNominaChoices.BORRADOR
    assert octubre.encabezado.estado == EstadoNominaChoices.LIQUIDADA_PARCIAL
    contrato.refresh_from_db()
    assert contrato.estado_contrato == EstadoContratoChoices.RETIRADO


@pytest.mark.django_db
def test_liquidacion_contrato_rechaza_nomina_enviada_dian(
    api_client, nomina_user, catalogos_mensual
):
    seed_catalogos_liquidacion()
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "610100521", nombre1="Iris", apellido1="Sol")
    contrato = crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2000000.00"),
        fecha_ingreso=date(2026, 10, 1),
    )
    motivo = RetiroMotivoFactory(descripcion="Renuncia voluntaria D6 dian")
    NominaEncabezado.objects.create(
        tipo_nomina=contrato.tipo_nomina,
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 31),
        nombre="Octubre enviada",
        estado=EstadoNominaChoices.ENVIADA_DIAN,
    )

    api_client.force_authenticate(user=user)
    respuesta = api_client.post(
        URL_LIQUIDACION,
        {
            "empleado": empleado.pk,
            "fecha_retiro": "2026-10-15",
            "retiro_motivo": motivo.pk,
        },
        format="json",
    )
    assert respuesta.status_code == 400, respuesta.data
    contrato.refresh_from_db()
    assert contrato.estado_contrato == EstadoContratoChoices.ACTIVO
    assert contrato.fecha_retiro is None


def _cerrar_con_un_anio(api_client, user, empleado, motivo, *, liquidar: bool):
    seed_conceptos_vacaciones()
    payload = {
        "empleado": empleado.pk,
        "fecha_retiro": "2026-10-15",
        "retiro_motivo": motivo.pk,
        "liquidar_indemnizacion": liquidar,
    }
    api_client.force_authenticate(user=user)
    return api_client.post(URL_LIQUIDACION, payload, format="json")


@pytest.mark.django_db
def test_indemnizacion_de_un_anio_indefinido_son_30_dias(
    api_client, nomina_user, catalogos_mensual
):
    seed_catalogos_liquidacion()
    seed_valores_ley(fecha=date(2025, 1, 1))
    seed_uvt(anio=2025)
    seed_retencion(fecha=date(2025, 1, 1))
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "610100531", nombre1="Ines", apellido1="Rios")
    crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2000000.00"),
        fecha_ingreso=date(2025, 10, 15),
    )
    motivo = RetiroMotivoFactory(descripcion="Indemnización un año")

    respuesta = _cerrar_con_un_anio(api_client, user, empleado, motivo, liquidar=True)

    assert respuesta.status_code == 201, respuesta.data
    assert Decimal(respuesta.data["valor_indemnizacion"]) == Decimal("2000000")
    total = (
        Decimal(respuesta.data["neto_pendiente"])
        + Decimal(respuesta.data["provision_pagada"])
        + Decimal(respuesta.data["valor_indemnizacion"])
    )
    assert Decimal(respuesta.data["total"]) == total


@pytest.mark.django_db
def test_indemnizacion_apagada_vale_cero(api_client, nomina_user, catalogos_mensual):
    seed_catalogos_liquidacion()
    seed_valores_ley(fecha=date(2025, 1, 1))
    seed_uvt(anio=2025)
    seed_retencion(fecha=date(2025, 1, 1))
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "610100532", nombre1="Ivan", apellido1="Rios")
    crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2000000.00"),
        fecha_ingreso=date(2025, 10, 15),
    )
    motivo = RetiroMotivoFactory(descripcion="Indemnización apagada")

    respuesta = _cerrar_con_un_anio(api_client, user, empleado, motivo, liquidar=False)

    assert respuesta.status_code == 201, respuesta.data
    assert Decimal(respuesta.data["valor_indemnizacion"]) == Decimal("0")


@pytest.mark.django_db
def test_indemnizacion_fija_sin_vencimiento_no_cierra(
    api_client, nomina_user, catalogos_mensual
):
    seed_catalogos_liquidacion()
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "610100533", nombre1="Olga", apellido1="Fijo")
    contrato = crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2000000.00"),
        fecha_ingreso=date(2026, 10, 1),
    )
    contrato.tipo_contrato.tipo_duracion = TipoContrato.TipoDuracion.FIJO
    contrato.tipo_contrato.save(update_fields=["tipo_duracion", "updated_at"])
    motivo = RetiroMotivoFactory(descripcion="Fijo sin vencimiento")

    api_client.force_authenticate(user=user)
    respuesta = api_client.post(
        URL_LIQUIDACION,
        {
            "empleado": empleado.pk,
            "fecha_retiro": "2026-10-15",
            "retiro_motivo": motivo.pk,
            "liquidar_indemnizacion": True,
        },
        format="json",
    )

    assert respuesta.status_code == 400, respuesta.data
    assert respuesta.data["errors"][0]["field"] == "fecha_vencimiento"
    contrato.refresh_from_db()
    assert contrato.estado_contrato == EstadoContratoChoices.ACTIVO
    assert contrato.fecha_retiro is None


@pytest.mark.django_db
def test_correo_desprendible_omite_a_quien_no_tiene_email(
    nomina_user, catalogos_mensual, monkeypatch
):
    seed_catalogos_liquidacion()
    user = _usuario(nomina_user)
    con_correo = crear_empleado(user, "610100541", nombre1="Vera", apellido1="Mail")
    con_correo.email = "vera@oceanic.test"
    con_correo.save(update_fields=["email"])
    sin_correo = crear_empleado(user, "610100542", nombre1="Nilo", apellido1="Vacio")
    crear_contrato(
        user,
        con_correo,
        catalogos_mensual,
        salario_basico=Decimal("1500000.00"),
        fecha_ingreso=date(2026, 9, 1),
    )
    crear_contrato(
        user,
        sin_correo,
        catalogos_mensual,
        salario_basico=Decimal("1500000.00"),
        fecha_ingreso=date(2026, 9, 1),
    )
    detalle = _liquidar_mes(user, con_correo, 2026, 9)
    _liquidar_mes(user, sin_correo, 2026, 9)
    llamadas = []

    def _falso(**kwargs):
        llamadas.append(kwargs)
        return "mensaje"

    monkeypatch.setattr(
        "ewoa.nomina.services.desprendible_email.enviar_correo_ses",
        _falso,
    )

    resultado = DesprendibleEmailService.enviar(
        user, encabezado_id=detalle.encabezado_id
    )

    assert len(llamadas) == 1
    assert llamadas[0]["to"] == "vera@oceanic.test"
    adjunto = llamadas[0]["attachments"][0]
    assert adjunto["content_type"] == "application/pdf"
    assert adjunto["filename"].endswith(".pdf")
    assert adjunto["content_base64"]
    omitidos = {fila["identificacion"] for fila in resultado["omitidos"]}
    assert sin_correo.identificacion in omitidos
    assert con_correo.identificacion not in omitidos


@pytest.mark.django_db
def test_correo_desprendible_no_se_envia_dos_veces(
    nomina_user, catalogos_mensual, monkeypatch
):
    seed_catalogos_liquidacion()
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "610100543", nombre1="Vera", apellido1="Otra")
    empleado.email = "vera.otra@oceanic.test"
    empleado.save(update_fields=["email"])
    crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000.00"),
        fecha_ingreso=date(2026, 9, 1),
    )
    detalle = _liquidar_mes(user, empleado, 2026, 9)
    llamadas = []

    def _falso(**kwargs):
        llamadas.append(kwargs["to"])
        return "mensaje"

    monkeypatch.setattr(
        "ewoa.nomina.services.desprendible_email.enviar_correo_ses",
        _falso,
    )

    primero = DesprendibleEmailService.enviar(user, encabezado_id=detalle.encabezado_id)
    segundo = DesprendibleEmailService.enviar(user, encabezado_id=detalle.encabezado_id)
    tercero = DesprendibleEmailService.enviar(
        user, encabezado_id=detalle.encabezado_id, reenviar=True
    )

    assert llamadas == ["vera.otra@oceanic.test", "vera.otra@oceanic.test"]
    assert primero["enviados"][0]["identificacion"] == "610100543"
    assert segundo["enviados"] == []
    assert segundo["omitidos"][0]["motivo"] == "ya enviado"
    assert tercero["enviados"][0]["identificacion"] == "610100543"
    detalle.refresh_from_db()
    assert detalle.desprendible_enviado_en is not None


@pytest.mark.django_db
def test_correo_fallido_no_escribe_el_email_en_el_log(
    nomina_user, catalogos_mensual, monkeypatch, caplog
):
    seed_catalogos_liquidacion()
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "610100544", nombre1="Vera", apellido1="Falla")
    correo = "vera.falla@oceanic.test"
    empleado.email = correo
    empleado.save(update_fields=["email"])
    crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000.00"),
        fecha_ingreso=date(2026, 9, 1),
    )
    detalle = _liquidar_mes(user, empleado, 2026, 9)

    def _falla(**_kwargs):
        raise AwsSesEmailError("ses")

    monkeypatch.setattr(
        "ewoa.nomina.services.desprendible_email.enviar_correo_ses",
        _falla,
    )
    with caplog.at_level(
        logging.ERROR, logger="ewoa.nomina.services.desprendible_email"
    ):
        resultado = DesprendibleEmailService.enviar(
            user, encabezado_id=detalle.encabezado_id
        )

    assert resultado["omitidos"][0]["motivo"] == "no enviado"
    assert correo not in caplog.text
    detalle.refresh_from_db()
    assert detalle.desprendible_enviado_en is None


@pytest.mark.django_db
def test_reenvio_fallido_conserva_el_sello(nomina_user, catalogos_mensual, monkeypatch):
    seed_catalogos_liquidacion()
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "610100545", nombre1="Vera", apellido1="Reenvio")
    empleado.email = "vera.reenvio@oceanic.test"
    empleado.save(update_fields=["email"])
    crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000.00"),
        fecha_ingreso=date(2026, 9, 1),
    )
    detalle = _liquidar_mes(user, empleado, 2026, 9)

    def _acepta(**_kwargs):
        return "mensaje"

    monkeypatch.setattr(
        "ewoa.nomina.services.desprendible_email.enviar_correo_ses",
        _acepta,
    )
    DesprendibleEmailService.enviar(user, encabezado_id=detalle.encabezado_id)
    detalle.refresh_from_db()
    sello = detalle.desprendible_enviado_en

    def _falla(**_kwargs):
        raise AwsSesEmailError("ses")

    monkeypatch.setattr(
        "ewoa.nomina.services.desprendible_email.enviar_correo_ses",
        _falla,
    )
    resultado = DesprendibleEmailService.enviar(
        user, encabezado_id=detalle.encabezado_id, reenviar=True
    )

    assert resultado["omitidos"][0]["motivo"] == "no enviado"
    detalle.refresh_from_db()
    assert detalle.desprendible_enviado_en == sello


@pytest.mark.django_db
def test_desprendible_lee_contrato_y_salario_una_vez(nomina_user, catalogos_mensual):
    seed_catalogos_liquidacion()
    user = _usuario(nomina_user)
    primero = crear_empleado(user, "610100551", nombre1="Ana", apellido1="Uno")
    segundo = crear_empleado(user, "610100552", nombre1="Luis", apellido1="Dos")
    for empleado in (primero, segundo):
        crear_contrato(
            user,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1500000.00"),
            fecha_ingreso=date(2026, 9, 1),
        )
        _liquidar_mes(user, empleado, 2026, 9)
    encabezado_id = NominaDetalle.objects.get(empleado=primero).encabezado_id

    with CaptureQueriesContext(connection) as captura:
        filas = InformeNominaService.contexto_desprendibles(
            user, encabezado_id=encabezado_id
        )

    assert len(filas) == 2
    assert len(_selects(captura, "nop_contrato_empleado")) == 1
    assert len(_selects(captura, "nop_sueldo_empleado")) == 1
    assert {fila["identificacion"] for fila in filas} == {
        "610100551",
        "610100552",
    }


@pytest.mark.django_db
# pylint: disable=too-many-locals
def test_banco_lee_el_contrato_una_vez(api_client, nomina_user, catalogos_mensual):
    seed_catalogos_liquidacion()
    user = _usuario(nomina_user)
    banco = BancoCaja.objects.create(descripcion="Bancolombia")
    primero = crear_empleado(user, "610100561", nombre1="Ana", apellido1="Banco")
    segundo = crear_empleado(user, "610100562", nombre1="Luis", apellido1="Banco")
    for empleado in (primero, segundo):
        contrato = crear_contrato(
            user,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1500000.00"),
            fecha_ingreso=date(2026, 9, 1),
        )
        contrato.banco = banco
        contrato.cuenta_bancaria = "070300020000"
        contrato.save(update_fields=["banco", "cuenta_bancaria", "updated_at"])
        _liquidar_mes(user, empleado, 2026, 9)
    encabezado_id = NominaDetalle.objects.get(empleado=primero).encabezado_id
    config = NominaEmpresaConfig.obtener()
    config.formato_bancolombia = "pab1"
    config.save(update_fields=["formato_bancolombia", "updated_at"])
    api_client.force_authenticate(user=user)

    with CaptureQueriesContext(connection) as captura:
        respuesta = api_client.get(URL_BANCO, {"encabezado": encabezado_id})

    assert respuesta.status_code == 200
    assert len(respuesta.data["incluidos"]) == 2
    assert len(_selects(captura, "nop_contrato_empleado")) == 1


@pytest.mark.django_db
def test_retiro_en_mes_liquidado_reliquida_ese_mes(nomina_user, catalogos_mensual):
    seed_catalogos_liquidacion()
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "610100571")
    contrato = crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000.00"),
        fecha_ingreso=date(2026, 9, 1),
    )
    octubre = _liquidar_mes(user, empleado, 2026, 10)
    assert octubre.dias_netos == Decimal("30")
    motivo = RetiroMotivoFactory(descripcion="Renuncia con mes liquidado")

    LiquidacionContratoService.ejecutar(
        user,
        empleado_id=empleado.pk,
        fecha_retiro=date(2026, 10, 15),
        retiro_motivo_id=motivo.pk,
    )

    octubre.refresh_from_db()
    contrato.refresh_from_db()
    assert octubre.dias_netos == Decimal("15")
    assert contrato.fecha_retiro == date(2026, 10, 15)


@pytest.mark.django_db
def test_retiro_no_cierra_si_la_nomina_ya_fue_enviada(nomina_user, catalogos_mensual):
    seed_catalogos_liquidacion()
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "610100572")
    contrato = crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000.00"),
        fecha_ingreso=date(2026, 9, 1),
    )
    octubre = _liquidar_mes(user, empleado, 2026, 10)
    encabezado = octubre.encabezado
    encabezado.estado = EstadoNominaChoices.ENVIADA_DIAN
    encabezado.save(update_fields=["estado", "updated_at"])
    motivo = RetiroMotivoFactory(descripcion="Renuncia con nómina enviada")

    with pytest.raises(NominaValidationError):
        LiquidacionContratoService.ejecutar(
            user,
            empleado_id=empleado.pk,
            fecha_retiro=date(2026, 10, 15),
            retiro_motivo_id=motivo.pk,
        )

    contrato.refresh_from_db()
    octubre.refresh_from_db()
    encabezado.refresh_from_db()
    assert contrato.fecha_retiro is None
    assert octubre.dias_netos == Decimal("30")
    assert encabezado.estado == EstadoNominaChoices.ENVIADA_DIAN
