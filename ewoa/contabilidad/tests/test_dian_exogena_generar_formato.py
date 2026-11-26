"""Pruebas — generación formato información exógena DIAN."""

from decimal import Decimal
from io import BytesIO

import pytest
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from xlrd import open_workbook

from ewoa.audit.models import LogEntry
from ewoa.common.tests.factories import TerceroFactory, TipoDeIdentificacionFactory
from ewoa.contabilidad.constants.dian_exogena_generar import NIT_MENOR_CUANTIA
from ewoa.contabilidad.models.dian_exogena import (
    DianExogenaConceptoComprobanteExcluir,
    DianExogenaFormato,
)
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    DocumentoCtItemFactory,
    PlanDeCuentasFactory,
    TipoComprobanteFactory,
    UvtFactory,
)
from ewoa.contabilidad.tests.factories_dian_exogena import (
    DianExogenaConceptoFactory,
    DianExogenaCuentaContableFactory,
    DianExogenaFormatoFactory,
)
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/informacion-exogena/generar-formato/"


def _error_code(response):
    return response.data["errors"][0]["code"]


def _dar_permiso_generar(user) -> None:
    ct = ContentType.objects.get_for_model(DianExogenaFormato)
    perm, _ = Permission.objects.get_or_create(
        codename="dianexogenaformato_generate",
        content_type=ct,
        defaults={"name": "Generar formatos exógena"},
    )
    user.user_permissions.add(perm)


def _setup_formato_1001(
    *,
    valor_movimiento: Decimal = Decimal("1500000"),
    modo_calculo: str = "D",
    concepto_num: int = 5002,
    anio: int = 2024,
    aplica_cuantia_minima: bool = False,
):
    from ewoa.contabilidad.tests.helpers_dian_exogena_generar import (
        seed_columnas_destino_formato,
    )

    UvtFactory(valor=Decimal("47000"), anio=2024)
    formato = DianExogenaFormatoFactory(
        formato=1001,
        cuantia_minima_uvts=Decimal("0"),
    )
    seed_columnas_destino_formato(formato)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="51050601",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        requiere_nit=True,
    )
    tipo_nit = TipoDeIdentificacionFactory(
        codigo_dian="31",
        requiere_nombre_completo=False,
    )
    tercero = TerceroFactory(
        identificacion="900123456",
        descripcion="PROVEEDOR PRUEBA SAS",
        tipo_identificacion=tipo_nit,
    )
    concepto = DianExogenaConceptoFactory(
        formato=formato,
        concepto=concepto_num,
        aplica_cuantia_minima=aplica_cuantia_minima,
    )
    DianExogenaCuentaContableFactory(
        concepto=concepto,
        cuenta_contable=cuenta,
        modo_calculo_valor=modo_calculo,
        columna_destino="M",
    )
    doc = DocumentoCtFactory(anio=anio, mes=6, anulado=False)
    DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=cuenta,
        tercero=tercero,
        valor_movimiento=valor_movimiento,
        debito_credito="D",
        base_tarifa_origen=valor_movimiento,
    )
    return formato, tercero, cuenta, concepto


def _leer_excel_1001(contenido: bytes):
    libro = open_workbook(file_contents=BytesIO(contenido).read())
    assert "1001" in libro.sheet_names()
    return libro.sheet_by_name("1001")


def _filas_datos_1001(hoja, col_valor: int = 12) -> dict[str, float]:
    """NIT → valor en filas con concepto (ignora filas vacías de la plantilla)."""
    datos: dict[str, float] = {}
    for i in range(1, hoja.nrows):
        concepto = hoja.cell_value(i, 0)
        if concepto in ("", None):
            continue
        nit = str(hoja.cell_value(i, 2)).replace(".0", "")
        if not nit:
            continue
        datos[nit] = hoja.cell_value(i, col_valor)
    return datos


@pytest.mark.django_db
def test_generar_sin_permiso_exogen_001(api_client):
    formato = DianExogenaFormatoFactory(formato=1001)
    user = UserFactory()
    api_client.force_authenticate(user=user)

    response = api_client.post(
        URL,
        {"formato": formato.id, "anio": 2024},
        format="json",
    )

    assert response.status_code == 403
    assert _error_code(response) == "PERMISSION_DENIED"


@pytest.mark.django_db
@pytest.mark.parametrize("payload", [{"anio": 2024}, {"formato": 1}])
def test_generar_dato_requerido_exogen_005(api_client, admin, payload):
    _dar_permiso_generar(admin)
    api_client.force_authenticate(user=admin)

    response = api_client.post(URL, payload, format="json")

    assert response.status_code == 400
    assert _error_code(response) == "EXOGEN_005"


@pytest.mark.django_db
def test_generar_formato_inexistente_exogen_002(api_client, admin):
    _dar_permiso_generar(admin)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        URL,
        {"formato": 999999, "anio": 2024},
        format="json",
    )

    assert response.status_code == 404
    assert _error_code(response) == "EXOGEN_002"


@pytest.mark.django_db
def test_generar_formato_inactivo_exogen_003(api_client, admin):
    formato = DianExogenaFormatoFactory(formato=9101, activo=False)
    _dar_permiso_generar(admin)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        URL,
        {"formato": formato.id, "anio": 2024},
        format="json",
    )

    assert response.status_code == 400
    assert _error_code(response) == "EXOGEN_003"


@pytest.mark.django_db
def test_generar_formato_no_implementado_exogen_004(api_client, admin):
    formato = DianExogenaFormatoFactory(formato=2000)
    _dar_permiso_generar(admin)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        URL,
        {"formato": formato.id, "anio": 2024},
        format="json",
    )

    assert response.status_code == 400
    assert _error_code(response) == "EXOGEN_004"


@pytest.mark.django_db
def test_generar_cuantia_minina_uvts_negativa_exogen_006(api_client, admin):
    formato = DianExogenaFormatoFactory(formato=1001)
    _dar_permiso_generar(admin)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        URL,
        {
            "formato": formato.id,
            "anio": 2024,
            "cuantia_minina_uvts": "-1",
        },
        format="json",
    )

    assert response.status_code == 400
    assert _error_code(response) == "EXOGEN_006"


@pytest.mark.django_db
def test_generar_formato_1001_devuelve_excel(api_client, admin):
    formato, tercero, _, _ = _setup_formato_1001()
    _dar_permiso_generar(admin)
    api_client.force_authenticate(user=admin)
    before = LogEntry.objects.count()

    response = api_client.post(
        URL,
        {
            "formato": formato.id,
            "anio": 2024,
            "incluir_telefono_en_dir": False,
        },
        format="json",
    )

    assert response.status_code == 200
    assert response["Content-Type"] == "application/vnd.ms-excel"
    assert (
        'attachment; filename="Anexos_dian_2024_1001.xls"'
        in response["Content-Disposition"]
    )
    assert len(response.content) > 1000
    assert response.content[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

    hoja = _leer_excel_1001(response.content)
    assert hoja.nrows >= 2
    # A–H datos básicos; M valor (persona jurídica: D–F vacíos, H razón social)
    assert hoja.cell_value(1, 0) == 5002.0
    assert str(hoja.cell_value(1, 1)).replace(".0", "") == "31"
    assert str(hoja.cell_value(1, 2)).replace(".0", "") == tercero.identificacion
    assert hoja.cell_value(1, 3) == ""
    assert hoja.cell_value(1, 4) == ""
    assert hoja.cell_value(1, 5) == ""
    assert hoja.cell_value(1, 7) == "PROVEEDOR PRUEBA SAS"
    assert hoja.cell_value(1, 12) == 1500000.0

    assert LogEntry.objects.count() == before + 1
    ultimo = LogEntry.objects.order_by("-timestamp").first()
    assert ultimo.additional_data.get("origen") == "Formato Exógena"
    assert ultimo.additional_data.get("tipo_accion") == "generar"
    assert ultimo.additional_data.get("formato") == 1001
    assert ultimo.additional_data.get("anio") == 2024


@pytest.mark.django_db
def test_generar_formato_1001_persona_natural_columnas_a_f(api_client, admin):
    """A–F deben traer concepto, tipo doc, NIT y nombres de la persona natural."""
    from ewoa.contabilidad.tests.helpers_dian_exogena_generar import (
        seed_columnas_destino_formato,
    )

    UvtFactory(valor=Decimal("47000"), anio=2024)
    formato = DianExogenaFormatoFactory(formato=1001, cuantia_minima_uvts=Decimal("0"))
    seed_columnas_destino_formato(formato)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="51050688",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        requiere_nit=True,
    )
    tipo_cc = TipoDeIdentificacionFactory(
        codigo_dian="13",
        requiere_nombre_completo=True,
        reportar_direccion=True,
        descripcion="Cédula prueba 1001",
    )
    tercero = TerceroFactory(
        identificacion="1020304099",
        descripcion="JUAN CARLOS PEREZ GOMEZ",
        nombre_1="JUAN",
        nombre_2="CARLOS",
        apellido_1="PEREZ",
        apellido_2="GOMEZ",
        tipo_identificacion=tipo_cc,
    )
    concepto = DianExogenaConceptoFactory(
        formato=formato, concepto=5003, aplica_cuantia_minima=False
    )
    DianExogenaCuentaContableFactory(
        concepto=concepto,
        cuenta_contable=cuenta,
        modo_calculo_valor="D",
        columna_destino="M",
    )
    doc = DocumentoCtFactory(anio=2024, mes=3, anulado=False)
    DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=cuenta,
        tercero=tercero,
        valor_movimiento=Decimal("800000"),
        debito_credito="D",
        base_tarifa_origen=Decimal("800000"),
    )
    _dar_permiso_generar(admin)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        URL,
        {"formato": formato.id, "anio": 2024},
        format="json",
    )

    assert response.status_code == 200
    hoja = _leer_excel_1001(response.content)
    assert hoja.cell_value(1, 0) == 5003.0
    assert str(hoja.cell_value(1, 1)).replace(".0", "") == "13"
    assert str(hoja.cell_value(1, 2)).replace(".0", "") == "1020304099"
    assert hoja.cell_value(1, 3) == "PEREZ"
    assert hoja.cell_value(1, 4) == "GOMEZ"
    assert hoja.cell_value(1, 5) == "JUAN"
    assert hoja.cell_value(1, 6) == "CARLOS"
    assert hoja.cell_value(1, 7) == ""
    assert hoja.cell_value(1, 12) == 800000.0


@pytest.mark.django_db
def test_generar_formato_1001_no_pisa_a_f_si_catalogo_incluye_letras_previas(
    api_client, admin
):
    """Regresión: columnas destino erróneas A–F no deben sobrescribir al tercero."""
    from django.core.cache import cache

    from ewoa.contabilidad.models.dian_exogena import DianExogenaColumnaDestino
    from ewoa.contabilidad.services.dian_exogena_columna_destino_service import (
        invalidar_cache_columnas_destino,
    )
    from ewoa.contabilidad.tests.helpers_dian_exogena_generar import (
        seed_columnas_destino_formato,
    )

    UvtFactory(valor=Decimal("47000"), anio=2024)
    formato = DianExogenaFormatoFactory(formato=1001, cuantia_minima_uvts=Decimal("0"))
    seed_columnas_destino_formato(formato)
    for col, desc in [
        ("A", "Concepto mal"),
        ("B", "Tipo mal"),
        ("C", "NIT mal"),
        ("D", "Ape1 mal"),
        ("E", "Ape2 mal"),
        ("F", "Nom1 mal"),
    ]:
        DianExogenaColumnaDestino.objects.get_or_create(
            formato=formato, columna=col, defaults={"descripcion": desc}
        )
    invalidar_cache_columnas_destino(1001)
    cache.clear()

    cuenta = PlanDeCuentasFactory(
        cuenta_contable="51050677",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        requiere_nit=True,
    )
    tipo_cc = TipoDeIdentificacionFactory(
        codigo_dian="13",
        requiere_nombre_completo=True,
        descripcion="CC catálogo malo 1001",
    )
    tercero = TerceroFactory(
        identificacion="1099887766",
        descripcion="ANA MARIA LOPEZ",
        nombre_1="ANA",
        nombre_2="MARIA",
        apellido_1="LOPEZ",
        apellido_2="RUIZ",
        tipo_identificacion=tipo_cc,
    )
    concepto = DianExogenaConceptoFactory(
        formato=formato, concepto=5004, aplica_cuantia_minima=False
    )
    DianExogenaCuentaContableFactory(
        concepto=concepto,
        cuenta_contable=cuenta,
        modo_calculo_valor="D",
        columna_destino="M",
    )
    doc = DocumentoCtFactory(anio=2024, mes=4, anulado=False)
    DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=cuenta,
        tercero=tercero,
        valor_movimiento=Decimal("900000"),
        debito_credito="D",
        base_tarifa_origen=Decimal("900000"),
    )
    _dar_permiso_generar(admin)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        URL,
        {"formato": formato.id, "anio": 2024},
        format="json",
    )

    assert response.status_code == 200
    hoja = _leer_excel_1001(response.content)
    assert hoja.cell_value(1, 0) == 5004.0
    assert str(hoja.cell_value(1, 1)).replace(".0", "") == "13"
    assert str(hoja.cell_value(1, 2)).replace(".0", "") == "1099887766"
    assert hoja.cell_value(1, 3) == "LOPEZ"
    assert hoja.cell_value(1, 4) == "RUIZ"
    assert hoja.cell_value(1, 5) == "ANA"
    assert hoja.cell_value(1, 12) == 900000.0
    # Limpia columnas basura y caché para no contaminar otros tests.
    DianExogenaColumnaDestino.objects.filter(
        formato=formato, columna__in=["A", "B", "C", "D", "E", "F"]
    ).delete()
    invalidar_cache_columnas_destino(1001)


@pytest.mark.django_db
def test_generar_formato_1001_excluye_tipo_comprobante(api_client, admin):
    formato, tercero, cuenta, concepto = _setup_formato_1001(
        valor_movimiento=Decimal("500000"),
    )
    tipo_excluido = TipoComprobanteFactory(codigo="EX", activo=True)
    tipo_incluido = TipoComprobanteFactory(codigo="IN", activo=True)
    DianExogenaConceptoComprobanteExcluir.objects.create(
        concepto=concepto,
        tipo_comprobante=tipo_excluido,
    )

    doc_excluido = DocumentoCtFactory(
        anio=2024,
        mes=7,
        anulado=False,
        tipo_comprobante=tipo_excluido,
    )
    DocumentoCtItemFactory(
        documento=doc_excluido,
        cuenta_contable=cuenta,
        tercero=tercero,
        valor_movimiento=Decimal("900000"),
        debito_credito="D",
        base_tarifa_origen=Decimal("900000"),
    )
    doc_incluido = DocumentoCtFactory(
        anio=2024,
        mes=8,
        anulado=False,
        tipo_comprobante=tipo_incluido,
    )
    DocumentoCtItemFactory(
        documento=doc_incluido,
        cuenta_contable=cuenta,
        tercero=tercero,
        valor_movimiento=Decimal("300000"),
        debito_credito="D",
        base_tarifa_origen=Decimal("300000"),
    )

    _dar_permiso_generar(admin)
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        URL,
        {"formato": formato.id, "anio": 2024},
        format="json",
    )

    assert response.status_code == 200
    hoja = _leer_excel_1001(response.content)
    assert hoja.cell_value(1, 12) == 800000.0


@pytest.mark.django_db
def test_generar_formato_1001_aplica_cuantia_minima_menor(api_client, admin):
    formato, _, _, _ = _setup_formato_1001(
        valor_movimiento=Decimal("10000"),
        aplica_cuantia_minima=True,
    )
    _dar_permiso_generar(admin)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        URL,
        {
            "formato": formato.id,
            "anio": 2024,
            "cuantia_minina_uvts": "1",
        },
        format="json",
    )

    assert response.status_code == 200
    hoja = _leer_excel_1001(response.content)
    assert str(hoja.cell_value(1, 2)).replace(".0", "") == NIT_MENOR_CUANTIA
    assert hoja.cell_value(1, 12) == 10000.0


@pytest.mark.django_db
def test_generar_formato_1001_modo_dc_resta_creditos(api_client, admin):
    formato, tercero, cuenta, _concepto = _setup_formato_1001(
        valor_movimiento=Decimal("0"),
        modo_calculo="DC",
    )
    doc_debito = DocumentoCtFactory(anio=2024, mes=6, anulado=False)
    DocumentoCtItemFactory(
        documento=doc_debito,
        cuenta_contable=cuenta,
        tercero=tercero,
        valor_movimiento=Decimal("1000000"),
        debito_credito="D",
        base_tarifa_origen=Decimal("1000000"),
    )
    doc_credito = DocumentoCtFactory(anio=2024, mes=7, anulado=False)
    DocumentoCtItemFactory(
        documento=doc_credito,
        cuenta_contable=cuenta,
        tercero=tercero,
        valor_movimiento=Decimal("250000"),
        debito_credito="C",
        base_tarifa_origen=Decimal("250000"),
    )

    _dar_permiso_generar(admin)
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        URL,
        {"formato": formato.id, "anio": 2024},
        format="json",
    )

    assert response.status_code == 200
    hoja = _leer_excel_1001(response.content)
    assert hoja.cell_value(1, 12) == 750000.0


@pytest.mark.django_db
def test_generar_formato_1647_sin_cuenta_anticipo_exogen_008(api_client, admin):
    formato = DianExogenaFormatoFactory(formato=1647)
    _dar_permiso_generar(admin)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        URL,
        {"formato": formato.id, "anio": 2024},
        format="json",
    )

    assert response.status_code == 400
    assert _error_code(response) == "EXOGEN_008"


@pytest.mark.django_db
def test_formato_1647_valor_operacion_una_vez_por_documento():
    import uuid

    from ewoa.contabilidad.models.dian_exogena_tmp import TmpDianExogenaFormato1647
    from ewoa.contabilidad.models.documento_ct import DocumentoCt
    from ewoa.contabilidad.services.dian_exogena_generar_procesador import (
        DianExogenaGenerarProcesador,
    )
    from ewoa.contabilidad.tests.helpers_dian_exogena_generar import (
        setup_formato_exogena,
    )

    valor_operacion_esperado = Decimal("2000000")
    valor_reintegro_1 = Decimal("300000")
    valor_reintegro_2 = Decimal("500000")

    formato, extra = setup_formato_exogena(
        1647,
        anio=2024,
        valor_movimiento=valor_reintegro_1,
    )
    doc_ct = DocumentoCt.objects.filter(
        anio=2024,
        documento_inv_origen__isnull=False,
    ).first()
    inv = doc_ct.documento_inv_origen
    inv.tot_gran_total = valor_operacion_esperado
    inv.save(update_fields=["tot_gran_total"])

    primer_item = doc_ct.items.select_related("cuenta_contable", "tercero").first()
    DocumentoCtItemFactory(
        documento=doc_ct,
        cuenta_contable=primer_item.cuenta_contable,
        tercero=primer_item.tercero,
        valor_movimiento=valor_reintegro_2,
        debito_credito="C",
    )

    ejecucion_uuid = uuid.uuid4()
    DianExogenaGenerarProcesador._procesar_formato_1647(
        ejecucion_uuid,
        formato,
        2024,
        cuenta_anticipo=extra["cuenta_anticipo"],
    )

    reg = TmpDianExogenaFormato1647.objects.get(ejecucion_uuid=ejecucion_uuid)
    assert reg.valor_operacion == valor_operacion_esperado
    assert reg.valor_reintegro == valor_reintegro_1 + valor_reintegro_2


@pytest.mark.django_db
def test_generar_formato_2276_devuelve_excel(api_client, admin):
    from ewoa.contabilidad.models.plan_de_cuentas import NaturalezaChoices
    from ewoa.contabilidad.tests.helpers_dian_exogena_generar import (
        seed_columnas_destino_formato,
    )

    UvtFactory(valor=Decimal("47000"), anio=2024)
    formato = DianExogenaFormatoFactory(
        formato=2276,
        cuantia_minima_uvts=Decimal("0"),
    )
    seed_columnas_destino_formato(formato)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="51050601",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        naturaleza=NaturalezaChoices.DEBITO,
        requiere_nit=True,
    )
    tipo_nit = TipoDeIdentificacionFactory(
        codigo_dian="31",
        requiere_nombre_completo=False,
    )
    tercero = TerceroFactory(
        identificacion="800111222",
        descripcion="EMPLEADO PRUEBA SAS",
        tipo_identificacion=tipo_nit,
    )
    concepto = DianExogenaConceptoFactory(
        formato=formato,
        concepto=4001,
        aplica_cuantia_minima=False,
    )
    DianExogenaCuentaContableFactory(
        concepto=concepto,
        cuenta_contable=cuenta,
        modo_calculo_valor="I",
        columna_destino="L",
    )

    doc = DocumentoCtFactory(anio=2024, mes=6, anulado=False)
    DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=cuenta,
        tercero=tercero,
        valor_movimiento=Decimal("2500000"),
        debito_credito="D",
        base_tarifa_origen=Decimal("2500000"),
    )

    _dar_permiso_generar(admin)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        URL,
        {
            "formato": formato.id,
            "anio": 2024,
            "incluir_telefono_en_dir": False,
        },
        format="json",
    )

    assert response.status_code == 200
    libro = open_workbook(file_contents=BytesIO(response.content).read())
    hoja = libro.sheet_by_name("2276")
    assert hoja.cell_value(1, 0) == 4001.0
    assert str(hoja.cell_value(1, 2)).replace(".0", "") == "800111222"
    assert hoja.cell_value(1, 11) == 2500000.0


@pytest.mark.django_db
def test_generar_formato_1001_creditos_desagrega_por_tercero_con_presentacion(
    api_client, admin
):
    """
    Regresión hallazgo 1: con tercero_presentacion configurado, los créditos
    modo C deben seguir desagregados por cada tercero (no consolidar en el de
    presentación).
    """
    from ewoa.contabilidad.tests.helpers_dian_exogena_generar import (
        seed_columnas_destino_formato,
    )

    UvtFactory(valor=Decimal("52374"), anio=2024)
    formato = DianExogenaFormatoFactory(formato=1001, cuantia_minima_uvts=Decimal("0"))
    seed_columnas_destino_formato(formato)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="11050501",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        requiere_nit=True,
    )
    tipo_nit = TipoDeIdentificacionFactory(
        codigo_dian="31",
        requiere_nombre_completo=False,
    )
    tercero_a = TerceroFactory(
        identificacion="1001",
        descripcion="TERCERO A",
        tipo_identificacion=tipo_nit,
    )
    tercero_b = TerceroFactory(
        identificacion="1002",
        descripcion="TERCERO B",
        tipo_identificacion=tipo_nit,
    )
    tercero_c = TerceroFactory(
        identificacion="1003",
        descripcion="TERCERO C",
        tipo_identificacion=tipo_nit,
    )
    concepto = DianExogenaConceptoFactory(
        formato=formato,
        concepto=5001,
        aplica_cuantia_minima=False,
        tercero_presentacion=tercero_a,
    )
    DianExogenaCuentaContableFactory(
        concepto=concepto,
        cuenta_contable=cuenta,
        modo_calculo_valor="C",
        columna_destino="M",
    )
    for tercero, valor in (
        (tercero_a, Decimal("170000")),
        (tercero_b, Decimal("255000")),
        (tercero_c, Decimal("170000")),
    ):
        doc = DocumentoCtFactory(anio=2024, mes=6, anulado=False)
        DocumentoCtItemFactory(
            documento=doc,
            cuenta_contable=cuenta,
            tercero=tercero,
            valor_movimiento=valor,
            debito_credito="C",
            base_tarifa_origen=valor,
        )

    _dar_permiso_generar(admin)
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        URL,
        {"formato": formato.id, "anio": 2024},
        format="json",
    )

    assert response.status_code == 200
    hoja = _leer_excel_1001(response.content)
    nits = _filas_datos_1001(hoja, col_valor=12)
    assert nits == {
        "1001": 170000.0,
        "1002": 255000.0,
        "1003": 170000.0,
    }


@pytest.mark.django_db
def test_generar_formato_1001_cuantia_minima_aplica_columna_secundaria_n(
    api_client, admin
):
    """
    Regresión hallazgo 2: la cuantía mínima debe evaluarse también cuando el
    valor está solo en columna N (no deducible), no solo en M.
    """
    from ewoa.contabilidad.tests.helpers_dian_exogena_generar import (
        seed_columnas_destino_formato,
    )

    UvtFactory(valor=Decimal("52374"), anio=2024)
    formato = DianExogenaFormatoFactory(formato=1001, cuantia_minima_uvts=Decimal("0"))
    seed_columnas_destino_formato(formato)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="11050502",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        requiere_nit=True,
    )
    tipo_nit = TipoDeIdentificacionFactory(
        codigo_dian="31",
        requiere_nombre_completo=False,
    )
    tercero_a = TerceroFactory(
        identificacion="2001",
        descripcion="TERCERO A",
        tipo_identificacion=tipo_nit,
    )
    tercero_b = TerceroFactory(
        identificacion="2002",
        descripcion="TERCERO B",
        tipo_identificacion=tipo_nit,
    )
    concepto = DianExogenaConceptoFactory(
        formato=formato,
        concepto=5001,
        aplica_cuantia_minima=True,
    )
    DianExogenaCuentaContableFactory(
        concepto=concepto,
        cuenta_contable=cuenta,
        modo_calculo_valor="C",
        columna_destino="N",
    )
    for tercero, valor in (
        (tercero_a, Decimal("170000")),
        (tercero_b, Decimal("255000")),
    ):
        doc = DocumentoCtFactory(anio=2024, mes=6, anulado=False)
        DocumentoCtItemFactory(
            documento=doc,
            cuenta_contable=cuenta,
            tercero=tercero,
            valor_movimiento=valor,
            debito_credito="C",
            base_tarifa_origen=valor,
        )

    _dar_permiso_generar(admin)
    api_client.force_authenticate(user=admin)
    # 100 UVT * 52374 = 5_237_400; ningún tercero supera el umbral.
    response = api_client.post(
        URL,
        {
            "formato": formato.id,
            "anio": 2024,
            "cuantia_minina_uvts": "100",
        },
        format="json",
    )

    assert response.status_code == 200
    hoja = _leer_excel_1001(response.content)
    nits = _filas_datos_1001(hoja, col_valor=13)
    assert set(nits) == {NIT_MENOR_CUANTIA}
    assert nits[NIT_MENOR_CUANTIA] == 425000.0
    assert "2001" not in nits
    assert "2002" not in nits


@pytest.mark.django_db
def test_generar_formato_1001_modo_cd_conserva_signo_negativo_en_excel(
    api_client, admin
):
    """
    Regresión hallazgo 3: en modo CD (créditos - débitos) un saldo negativo
    debe exportarse con signo, no en valor absoluto.
    """
    formato, tercero, cuenta, _concepto = _setup_formato_1001(
        valor_movimiento=Decimal("0"),
        modo_calculo="CD",
    )
    doc_credito = DocumentoCtFactory(anio=2024, mes=6, anulado=False)
    DocumentoCtItemFactory(
        documento=doc_credito,
        cuenta_contable=cuenta,
        tercero=tercero,
        valor_movimiento=Decimal("250000"),
        debito_credito="C",
        base_tarifa_origen=Decimal("250000"),
    )
    doc_debito = DocumentoCtFactory(anio=2024, mes=7, anulado=False)
    DocumentoCtItemFactory(
        documento=doc_debito,
        cuenta_contable=cuenta,
        tercero=tercero,
        valor_movimiento=Decimal("1000000"),
        debito_credito="D",
        base_tarifa_origen=Decimal("1000000"),
    )

    _dar_permiso_generar(admin)
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        URL,
        {"formato": formato.id, "anio": 2024},
        format="json",
    )

    assert response.status_code == 200
    hoja = _leer_excel_1001(response.content)
    # CD: +250000 crédito - 1000000 débito = -750000
    assert hoja.cell_value(1, 12) == -750000.0
