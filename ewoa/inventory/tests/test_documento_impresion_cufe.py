"""
CUFE y QR en impresión según TipoDocumento.es_documento_electronico.
"""

from datetime import date
from decimal import Decimal

import pytest

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import DocumentoResoluciones
from ewoa.inventory.models.tipo_documento import NaturalezaChoices
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoElectronicoFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    ResolucionesFactory,
    TerceroFactory,
    TipoDocumentoFactory,
)
from ewoa.inventory.utils.nit_dv import identificacion_dian_sin_codigo_verificacion
from ewoa.pos.tests.factories import PosSeccionBodegaFactory, PosSeccionMesaFactory


@pytest.mark.django_db
def test_get_cufe_solo_si_es_documento_electronico():
    tipo_no_elec = TipoDocumentoFactory(es_documento_electronico=False)
    documento = DocumentoFactory(tipo_de_documento=tipo_no_elec)
    DocumentoElectronicoFactory(documento=documento, cufe="CUFE-NO-DEBE-SALIR")

    assert DocumentoImpresionService._get_cufe(documento) is None


@pytest.mark.django_db
def test_get_cufe_cuando_es_documento_electronico():
    tipo_elec = TipoDocumentoFactory(es_documento_electronico=True)
    documento = DocumentoFactory(tipo_de_documento=tipo_elec)
    DocumentoElectronicoFactory(documento=documento, cufe="CUFE-VALIDO-123")

    assert DocumentoImpresionService._get_cufe(documento) == "CUFE-VALIDO-123"


@pytest.mark.django_db
def test_generar_qr_vacio_si_no_es_documento_electronico():
    tipo_no_elec = TipoDocumentoFactory(es_documento_electronico=False)
    documento = DocumentoFactory(tipo_de_documento=tipo_no_elec)
    DocumentoElectronicoFactory(documento=documento, cufe="CUFE-NO-DEBE-SALIR")

    assert DocumentoImpresionService._generar_qr(documento) == ""


@pytest.mark.django_db
def test_contenido_qr_impresion_incluye_campos_dian_y_url():
    from ewoa.inventory.constants.documento_electronico_constants import (
        DIAN_QR_SEARCH_URL_TEMPLATE,
    )
    from ewoa.inventory.models.documentos import EstadoEnvioChoices

    cufe = "abc123cufeimpresionqr001"
    tipo_elec = TipoDocumentoFactory(es_documento_electronico=True)
    documento = DocumentoFactory(
        tipo_de_documento=tipo_elec, prefijo="FV", numero_documento=100
    )
    DocumentoItemFactory(
        documento=documento,
        numero_item=1,
        tot_base=Decimal("1000.00"),
        tot_valor_iva=Decimal("190.00"),
    )
    DocumentoElectronicoFactory(
        documento=documento,
        cufe=cufe,
        estado_envio=EstadoEnvioChoices.ENVIADO,
        response_respuesta="00",
        response_object=None,
    )

    contenido = DocumentoImpresionService._contenido_qr_para_impresion(documento)
    url = DIAN_QR_SEARCH_URL_TEMPLATE.format(cufe=cufe)

    assert "NumFac: FV100" in contenido
    assert "FecFac:" in contenido
    assert "HorFac:" in contenido
    assert "NitFac:" in contenido
    assert "DocAdq:" in contenido
    assert "ValFac:" in contenido
    assert "ValIva:" in contenido
    assert "ValOtroIm:" in contenido
    assert "ValTolFac:" in contenido
    assert f"CUFE: {cufe}" in contenido
    assert contenido.strip().endswith(url)
    assert contenido.strip().startswith("NumFac:")

    qr_b64 = DocumentoImpresionService._generar_qr(documento)
    assert qr_b64
    assert len(qr_b64) > 100


@pytest.mark.django_db
def test_contenido_qr_impresion_usa_url_de_qrstr_faclatam():
    import json

    from ewoa.inventory.models.documentos import EstadoEnvioChoices

    cufe = "cufe-con-qrstr-faclatam"
    url_faclatam = (
        "https://catalogo-vpfe.dian.gov.co/document/searchqr?documentkey=" + cufe
    )
    tipo_elec = TipoDocumentoFactory(es_documento_electronico=True)
    documento = DocumentoFactory(tipo_de_documento=tipo_elec)
    DocumentoElectronicoFactory(
        documento=documento,
        cufe=cufe,
        estado_envio=EstadoEnvioChoices.ENVIADO,
        response_respuesta="00",
        response_object=json.dumps({"QRStr": url_faclatam}),
    )

    contenido = DocumentoImpresionService._contenido_qr_para_impresion(documento)
    assert f"CUFE: {cufe}" in contenido
    assert contenido.strip().endswith(url_faclatam)
    assert contenido.strip().startswith("NumFac:")


@pytest.mark.django_db
def test_enriquecer_datos_emisor_factura_venta_direccion_y_regimen():
    from ewoa.core.tests.factories import (
        CiudadFactory,
        RegimenFactory,
        SuscriptorEmpresaFactory,
    )

    ciudad = CiudadFactory(descripcion="Bogotá D.C.")
    regimen = RegimenFactory(descripcion="No responsable de IVA")
    empresa = SuscriptorEmpresaFactory(
        direccion="Carrera 10 # 20-30",
        ciudad=ciudad,
        regimen=regimen,
    )
    datos = {
        "direccion": "Carrera 10 # 20-30",
        "responsabilidad": "O-13; O-15",
        "telefono": "6011234567",
        "email": "contacto@test.com",
    }
    out = DocumentoImpresionService._enriquecer_datos_emisor_factura_venta(
        empresa, datos
    )
    assert out["direccion"] == "Carrera 10 # 20-30 - Bogotá D.C."
    assert out["responsabilidad"] == "O-13; O-15 - No responsable de IVA"


@pytest.mark.django_db
def test_preparar_contexto_factura_venta_enriquece_emisor(monkeypatch):
    from ewoa.core.tests.factories import CiudadFactory, RegimenFactory

    ciudad = CiudadFactory(descripcion="Medellín")
    regimen = RegimenFactory(descripcion="Responsable de IVA")
    empresa = type(
        "EmpresaStub",
        (),
        {
            "ciudad_id": ciudad.id,
            "regimen_id": regimen.id,
            "suscriptor_id": None,
        },
    )()
    user = type("UserStub", (), {"empresa_id": 1})()

    def fake_empresa_default(_usuario):
        return empresa

    monkeypatch.setattr(
        DocumentoImpresionService,
        "_empresa_emisor_default_desde_usuario",
        fake_empresa_default,
    )

    def fake_get_datos_empresa(_request):
        return {
            "razon_social": "Test",
            "nit": "900123456",
            "direccion": "Av. Principal 1",
            "telefono": "6041112233",
            "email": "fv@test.com",
            "actividad_economica": "",
            "responsabilidad": "O-13",
        }

    monkeypatch.setattr(
        DocumentoImpresionService,
        "get_datos_empresa",
        fake_get_datos_empresa,
    )
    tipo_fv = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        es_documento_electronico=True,
    )
    documento = DocumentoFactory(tipo_de_documento=tipo_fv)
    request = type("Req", (), {"user": user, "GET": {"formato": "carta"}})()

    contexto = DocumentoImpresionService._preparar_contexto(documento, request)

    assert contexto["es_factura_venta_impresion"] is True
    assert contexto["empresa"]["direccion"] == "Av. Principal 1 - Medellín"
    assert contexto["empresa"]["responsabilidad"] == "O-13 - Responsable de IVA"


def test_get_datos_empresa_sin_usuario_usa_tenant_db(monkeypatch):
    empresa_tenant = object()

    def fake_build(cls, empresa):
        if empresa is empresa_tenant:
            return {
                "razon_social": "ORLANDO PINEDA ALZATE",
                "nit": "10121823-0",
                "direccion": "CR 13 4 45 - Pereira",
                "telefono": "3315979",
                "email": "emisor@test.com",
                "actividad_economica": "",
                "responsabilidad": "R-99-PN",
            }
        return {}

    monkeypatch.setattr(
        DocumentoImpresionService,
        "_empresa_emisor_desde_tenant_db",
        classmethod(lambda cls: empresa_tenant),
    )
    monkeypatch.setattr(
        DocumentoImpresionService,
        "_build_datos_empresa_dict",
        classmethod(fake_build),
    )

    datos = DocumentoImpresionService.get_datos_empresa(
        type("Req", (), {"user": None})()
    )

    assert datos["razon_social"] == "ORLANDO PINEDA ALZATE"
    assert datos["direccion"] == "CR 13 4 45 - Pereira"


@pytest.mark.django_db
def test_preparar_contexto_nota_credito_no_enriquece_emisor(monkeypatch):
    from ewoa.core.tests.factories import CiudadFactory, RegimenFactory

    ciudad = CiudadFactory(descripcion="Ciudad NC")
    regimen = RegimenFactory(descripcion="Responsable de IVA")
    empresa = type(
        "EmpresaStub",
        (),
        {
            "ciudad_id": ciudad.id,
            "regimen_id": regimen.id,
            "suscriptor_id": None,
        },
    )()
    user = type("UserStub", (), {"empresa_id": 1})()

    def fake_empresa_default(_usuario):
        return empresa

    monkeypatch.setattr(
        DocumentoImpresionService,
        "_empresa_emisor_default_desde_usuario",
        fake_empresa_default,
    )

    def fake_get_datos_empresa(_request):
        return {
            "razon_social": "Test",
            "nit": "900123456",
            "direccion": "Dir base",
            "telefono": "",
            "email": "",
            "actividad_economica": "",
            "responsabilidad": "O-13",
        }

    monkeypatch.setattr(
        DocumentoImpresionService,
        "get_datos_empresa",
        fake_get_datos_empresa,
    )
    tipo_nc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        es_documento_electronico=True,
    )
    documento = DocumentoFactory(tipo_de_documento=tipo_nc)
    request = type("Req", (), {"user": user, "GET": {"formato": "carta"}})()

    contexto = DocumentoImpresionService._preparar_contexto(documento, request)

    assert contexto["es_factura_venta_impresion"] is False
    assert contexto["empresa"]["direccion"] == "Dir base"
    assert contexto["empresa"]["responsabilidad"] == "O-13"


@pytest.mark.django_db
def test_preparar_contexto_items_incluyen_linea_y_unidad_dian():
    from ewoa.core.tests.factories import (
        UnidadDeMedidaDianFactory,
        UnidadDeMedidaFactory,
    )

    dian_um = UnidadDeMedidaDianFactory(codigo="94", descripcion="Unidad")
    unidad = UnidadDeMedidaFactory(codigo="UND", dian_unidad=dian_um)
    documento = DocumentoFactory()
    DocumentoItemFactory(
        documento=documento,
        cantidad=Decimal("2"),
        numero_item=1,
        producto__unidad_medida=unidad,
    )

    contexto = DocumentoImpresionService._preparar_contexto(
        documento,
        type("Req", (), {"user": None, "GET": {"formato": "carta"}})(),
    )

    fila = contexto["items"][0]
    assert fila["numero_item"] == 1
    assert fila["unidad_medida_dian_codigo"] == "94"
    assert fila["unidad_medida_dian_descripcion"] == "Unidad"
    assert fila["cantidad_unidad_dian_fmt"] == "2 (Unidad)"
    assert contexto["total_lineas_items"] == 1


@pytest.mark.django_db
def test_preparar_contexto_total_cantidad_items_suma_cantidades():
    documento = DocumentoFactory()
    DocumentoItemFactory(documento=documento, cantidad=1, numero_item=1)
    DocumentoItemFactory(documento=documento, cantidad=3, numero_item=2)
    DocumentoItemFactory(documento=documento, cantidad=2, numero_item=3)

    contexto = DocumentoImpresionService._preparar_contexto(
        documento,
        type("Req", (), {"user": None, "GET": {"formato": "carta"}})(),
    )

    assert contexto["total_cantidad_items"] == 6
    assert len(contexto["items"]) == 3


@pytest.mark.django_db
def test_preparar_contexto_total_valor_items_suma_solo_lineas():
    documento = DocumentoFactory(
        tot_gran_total=Decimal("27000.99"),
        valor_total_bolsas=Decimal("1"),
        cantidad_de_bolsas=1,
    )
    DocumentoItemFactory(
        documento=documento,
        cantidad=1,
        tot_gran_total=Decimal("26999.99"),
        numero_item=1,
    )

    contexto = DocumentoImpresionService._preparar_contexto(
        documento,
        type("Req", (), {"user": None, "GET": {"formato": "carta"}})(),
    )

    assert contexto["total_valor_items"] == Decimal("26999.99")
    assert contexto["total_valor_items_fmt"] == "26.999,99"
    assert contexto["documento_totales_fmt"]["tot_gran_total"] == "27.000,99"


@pytest.mark.django_db
def test_get_resolucion_dian_desde_inm_documento_resolucion():
    tipo_elec = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        es_documento_electronico=True,
    )
    bodega = BodegaFactory(prefijo="01", activo=True)
    resolucion = ResolucionesFactory(
        tipo_documento=tipo_elec,
        bodega=bodega,
        prefijo_facturacion="FVPO",
        factura_inicial=1,
        factura_final=10000,
        fecha_expedicion=date(2026, 6, 30),
        fecha_hasta=date(2028, 6, 30),
        vigencia=24,
    )
    documento = DocumentoFactory(
        tipo_de_documento=tipo_elec,
        prefijo="01",
        numero_documento=1263,
        fecha=date(2026, 9, 16),
    )
    DocumentoResoluciones.objects.create(
        documento=documento,
        resolucion=resolucion,
    )

    datos = DocumentoImpresionService._get_resolucion_dian(documento)

    assert datos is not None
    assert datos["prefijo"] == "FVPO"
    assert datos["numero_resolucion"] == resolucion.numero_resolucion

    contexto = DocumentoImpresionService._preparar_contexto(
        documento,
        type("Req", (), {"user": None, "GET": {"formato": "carta"}})(),
    )

    assert contexto["resolucion_dian_texto"] is not None
    assert "FVPO" in contexto["resolucion_dian_texto"]
    assert contexto["numero_documento_impresion"] == "FVPO-1263"
    assert contexto["prefijo_documento_impresion"] == "FVPO"


@pytest.mark.django_db
def test_contenido_qr_numfac_usa_prefijo_resolucion_como_impresion():
    from ewoa.inventory.models.documentos import EstadoEnvioChoices

    tipo_elec = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        es_documento_electronico=True,
    )
    bodega = BodegaFactory(prefijo="01", activo=True)
    resolucion = ResolucionesFactory(
        tipo_documento=tipo_elec,
        bodega=bodega,
        prefijo_facturacion="FVPO",
        factura_inicial=1,
        factura_final=10000,
        fecha_expedicion=date(2026, 6, 30),
        fecha_hasta=date(2028, 6, 30),
        vigencia=24,
    )
    documento = DocumentoFactory(
        tipo_de_documento=tipo_elec,
        prefijo="01",
        numero_documento=1263,
    )
    DocumentoResoluciones.objects.create(
        documento=documento,
        resolucion=resolucion,
    )
    DocumentoElectronicoFactory(
        documento=documento,
        cufe="cufe-numfac-resolucion",
        estado_envio=EstadoEnvioChoices.ENVIADO,
        response_respuesta="00",
    )

    contenido = DocumentoImpresionService._contenido_qr_para_impresion(documento)

    assert "NumFac: FVPO1263" in contenido
    assert "NumFac: 011263" not in contenido


@pytest.mark.django_db
def test_contenido_qr_nit_y_doc_adq_sin_codigo_verificacion():
    from ewoa.inventory.models.documentos import EstadoEnvioChoices

    tipo_elec = TipoDocumentoFactory(es_documento_electronico=True)
    tercero = TerceroFactory(identificacion="900.123.456-7")
    documento = DocumentoFactory(
        tipo_de_documento=tipo_elec,
        prefijo="FV",
        numero_documento=1,
        tercero=tercero,
    )
    DocumentoElectronicoFactory(
        documento=documento,
        cufe="cufe-sin-dv-qr",
        estado_envio=EstadoEnvioChoices.ENVIADO,
        response_respuesta="00",
    )

    contenido = DocumentoImpresionService._contenido_qr_para_impresion(
        documento, nit_facturador="901.234.567-8"
    )

    assert "NitFac: 901234567" in contenido
    assert "DocAdq: 900123456" in contenido


def test_formato_impresion_sin_query_usa_config_inventario():
    from unittest.mock import patch

    from ewoa.inventory.services.documento_impresion_service import (
        DocumentoImpresionService,
    )

    req = type("Req", (), {"user": None, "GET": {}})()
    with patch(
        "ewoa.core.models.configuracion_general.ConfiguracionGeneral."
        "doc_inv_formato_impresion_predeterminado",
        return_value="tirilla_pdf",
    ):
        assert (
            DocumentoImpresionService._formato_desde_request_o_config(req)
            == "tirilla_pdf"
        )
    with patch(
        "ewoa.core.models.configuracion_general.ConfiguracionGeneral."
        "doc_inv_formato_impresion_predeterminado",
        return_value="tirilla_impresora",
    ):
        assert (
            DocumentoImpresionService._formato_desde_request_o_config(
                req, pdf_en_navegador=True
            )
            == "tirilla_pdf"
        )


def test_identificacion_dian_sin_codigo_verificacion():
    from ewoa.inventory.utils.nit_dv import calcular_dv_nit

    assert identificacion_dian_sin_codigo_verificacion("901.234.567-8") == "901234567"
    base = "901234567"
    nit_con_dv = base + calcular_dv_nit(base)
    assert identificacion_dian_sin_codigo_verificacion(nit_con_dv) == base


@pytest.mark.django_db
def test_get_resolucion_dian_sin_fila_en_documento_resoluciones():
    tipo_elec = TipoDocumentoFactory(es_documento_electronico=True)
    documento = DocumentoFactory(tipo_de_documento=tipo_elec, prefijo="01")

    assert DocumentoImpresionService._get_resolucion_dian(documento) is None


@pytest.mark.django_db
def test_preparar_contexto_sin_cufe_ni_qr_si_no_es_electronico():
    tipo_no_elec = TipoDocumentoFactory(es_documento_electronico=False)
    documento = DocumentoFactory(tipo_de_documento=tipo_no_elec)
    DocumentoElectronicoFactory(documento=documento, cufe="CUFE-NO-DEBE-SALIR")

    contexto = DocumentoImpresionService._preparar_contexto(
        documento,
        type("Req", (), {"user": None, "GET": {"formato": "tirilla_pdf"}})(),
    )

    assert contexto["es_documento_electronico"] is False
    assert contexto["cufe"] is None
    assert contexto["qr_base64"] == ""
    assert contexto["titulo_documento_impresion"] == tipo_no_elec.descripcion
    assert contexto["resolucion"] is None
    assert contexto["resolucion_dian_texto"] is None


@pytest.mark.django_db
def test_prefijo_impresion_nc_electronica_usa_bodega_no_resolucion():
    """
    NC no debe numerar con prefijo de resolución FV (solo FV y DS).
    """
    tipo_fv = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        es_documento_electronico=True,
    )
    bodega = BodegaFactory(prefijo="01", activo=True)
    resolucion = ResolucionesFactory(
        tipo_documento=tipo_fv,
        bodega=bodega,
        prefijo_facturacion="FVPO",
        factura_inicial=1,
        factura_final=10000,
        fecha_expedicion=date(2026, 6, 30),
        fecha_hasta=date(2028, 6, 30),
        vigencia=24,
    )
    tipo_nc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        es_documento_electronico=True,
    )
    documento = DocumentoFactory(
        tipo_de_documento=tipo_nc,
        prefijo="NC01",
        numero_documento=50,
    )
    DocumentoResoluciones.objects.create(
        documento=documento,
        resolucion=resolucion,
    )

    contexto = DocumentoImpresionService._preparar_contexto(
        documento,
        type("Req", (), {"user": None, "GET": {"formato": "carta"}})(),
    )

    assert contexto["prefijo_documento_impresion"] == "NC01"
    assert contexto["numero_documento_impresion"] == "NC01-50"
    assert contexto["mostrar_resolucion_dian"] is False


@pytest.mark.django_db
def test_prefijo_impresion_doc_soporte_electronico_usa_resolucion():
    tipo_ds = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_DOC_SOPORTE,
        es_documento_electronico=True,
    )
    bodega = BodegaFactory(prefijo="BOD", activo=True)
    resolucion = ResolucionesFactory(
        tipo_documento=tipo_ds,
        bodega=bodega,
        prefijo_facturacion="DSE",
        factura_inicial=1,
        factura_final=5000,
        fecha_expedicion=date(2026, 1, 1),
        fecha_hasta=date(2028, 1, 1),
        vigencia=24,
    )
    documento = DocumentoFactory(
        tipo_de_documento=tipo_ds,
        prefijo="BOD",
        numero_documento=99,
    )
    DocumentoResoluciones.objects.create(documento=documento, resolucion=resolucion)

    contexto = DocumentoImpresionService._preparar_contexto(
        documento,
        type("Req", (), {"user": None, "GET": {"formato": "carta"}})(),
    )

    assert contexto["prefijo_documento_impresion"] == "DSE"
    assert contexto["numero_documento_impresion"] == "DSE-99"
    assert contexto["mostrar_resolucion_dian"] is True


@pytest.mark.django_db
def test_titulo_fv_no_electronica_usa_descripcion_tipo():
    tipo_no_elec = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        es_documento_electronico=False,
        descripcion="Factura de Venta (no electrónica)",
    )
    documento = DocumentoFactory(tipo_de_documento=tipo_no_elec, prefijo="01")

    contexto = DocumentoImpresionService._preparar_contexto(
        documento,
        type("Req", (), {"user": None, "GET": {"formato": "carta"}})(),
    )

    assert contexto["titulo_documento_impresion"] == "Factura de Venta (no electrónica)"
    assert contexto["prefijo_documento_impresion"] == "01"
    assert contexto["es_documento_electronico"] is False
    assert contexto["mostrar_resolucion_dian"] is False


@pytest.mark.django_db
def test_get_template_name_venta_no_electronica_usa_factura_con_precios():
    tipo_no_elec = TipoDocumentoFactory(
        clase_documento=1, es_documento_electronico=False
    )
    documento = DocumentoFactory(tipo_de_documento=tipo_no_elec)

    DocumentoImpresionService._current_format = "carta"
    assert (
        DocumentoImpresionService._get_template_name(documento)
        == "pdf_templates/factura_con_precios.html"
    )


@pytest.mark.django_db
def test_preparar_contexto_factura_venta_electronica_pie_legal():
    from ewoa.inventory.constants.documento_constants import (
        PIE_REPRESENTACION_FACTURA_VENTA_ELECTRONICA,
        PIE_SOFTWARE_OCEANIC_FACTURA_VENTA_ELECTRONICA,
    )

    tipo_elec = TipoDocumentoFactory(
        codigo="FEP",
        descripcion="Factura de Venta Electrónica",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        es_documento_electronico=True,
    )
    documento = DocumentoFactory(tipo_de_documento=tipo_elec)

    contexto = DocumentoImpresionService._preparar_contexto(
        documento,
        type("Req", (), {"user": None, "GET": {"formato": "carta"}})(),
    )

    assert contexto["es_factura_venta_electronica"] is True
    assert (
        contexto["pie_representacion_impresa"]
        == PIE_REPRESENTACION_FACTURA_VENTA_ELECTRONICA
    )
    assert (
        contexto["pie_software_oceanic"]
        == PIE_SOFTWARE_OCEANIC_FACTURA_VENTA_ELECTRONICA
    )


@pytest.mark.django_db
def test_preparar_contexto_nota_credito_electronica_sin_pie_fev():
    tipo_nc = TipoDocumentoFactory(
        codigo="NCV",
        descripcion="Nota Crédito FV Electrónica",
        clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        es_documento_electronico=True,
    )
    documento = DocumentoFactory(tipo_de_documento=tipo_nc)

    contexto = DocumentoImpresionService._preparar_contexto(
        documento,
        type("Req", (), {"user": None, "GET": {"formato": "carta"}})(),
    )

    from ewoa.inventory.constants.documento_constants import (
        PIE_SOFTWARE_OCEANIC_FACTURA_VENTA_ELECTRONICA,
    )

    assert contexto["es_factura_venta_electronica"] is False
    assert (
        contexto["pie_software_oceanic"]
        == PIE_SOFTWARE_OCEANIC_FACTURA_VENTA_ELECTRONICA
    )
    assert "Nota Crédito" in contexto["pie_representacion_impresa"]


@pytest.mark.django_db
def test_get_template_name_venta_electronica_usa_factura_electronica():
    tipo_elec = TipoDocumentoFactory(clase_documento=1, es_documento_electronico=True)
    documento = DocumentoFactory(tipo_de_documento=tipo_elec)

    DocumentoImpresionService._current_format = "carta"
    assert (
        DocumentoImpresionService._get_template_name(documento)
        == "pdf_templates/factura_electronica.html"
    )


@pytest.mark.django_db
def test_get_template_name_documento_soporte_tirilla_usa_factura_tirilla():
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_DOC_SOPORTE,
        es_documento_electronico=True,
    )
    documento = DocumentoFactory(tipo_de_documento=tipo)
    assert (
        DocumentoImpresionService._get_template_name(documento, formato="tirilla_pdf")
        == "pdf_templates/factura_tirilla.html"
    )
    assert (
        DocumentoImpresionService._get_template_name(documento, formato="carta")
        == "pdf_templates/factura_electronica.html"
    )


@pytest.mark.django_db
def test_get_template_name_codigo_fep_sin_flag_electronico_usa_factura_con_precios():
    """
    Códigos como FEP no deben forzar plantilla electrónica por contener 'FE'.
    """
    tipo = TipoDocumentoFactory(
        codigo="FEP", clase_documento=1, es_documento_electronico=False
    )
    documento = DocumentoFactory(tipo_de_documento=tipo)

    DocumentoImpresionService._current_format = "carta"
    assert (
        DocumentoImpresionService._get_template_name(documento)
        == "pdf_templates/factura_con_precios.html"
    )


@pytest.mark.django_db
def test_preparar_contexto_entrada_usa_costo_unitario_en_impresion():
    tipo_entrada = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO,
        naturaleza=NaturalezaChoices.ENTRADA,
        es_documento_electronico=False,
    )
    documento = DocumentoFactory(tipo_de_documento=tipo_entrada)
    DocumentoItemFactory(
        documento=documento,
        numero_item=1,
        cantidad=Decimal("2"),
        costo_unitario=Decimal("20"),
        costo_total=Decimal("40"),
        precio_unitario=Decimal("1000"),
        precio_total=Decimal("0"),
        tot_gran_total=Decimal("40"),
    )

    contexto = DocumentoImpresionService._preparar_contexto(
        documento,
        type("Req", (), {"user": None, "GET": {"formato": "carta"}})(),
    )

    item = contexto["items"][0]
    assert item["precio_unitario"] == Decimal("20")
    assert item["precio_unitario_fmt"] == "20,00"


@pytest.mark.django_db
def test_preparar_contexto_venta_sigue_usando_precio_unitario():
    tipo_venta = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        naturaleza=NaturalezaChoices.SALIDA,
        es_documento_electronico=False,
    )
    documento = DocumentoFactory(tipo_de_documento=tipo_venta)
    DocumentoItemFactory(
        documento=documento,
        numero_item=1,
        cantidad=Decimal("1"),
        costo_unitario=Decimal("20"),
        precio_unitario=Decimal("1000"),
        tot_gran_total=Decimal("1000"),
    )

    contexto = DocumentoImpresionService._preparar_contexto(
        documento,
        type("Req", (), {"user": None, "GET": {"formato": "carta"}})(),
    )

    item = contexto["items"][0]
    assert item["precio_unitario"] == Decimal("1000")


@pytest.mark.django_db
def test_preparar_contexto_etiqueta_valor_unitario_compra_siempre_sin_iva():
    tipo_compra = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        naturaleza=NaturalezaChoices.ENTRADA,
        es_documento_electronico=False,
    )
    documento = DocumentoFactory(tipo_de_documento=tipo_compra)

    contexto = DocumentoImpresionService._preparar_contexto(
        documento,
        type("Req", (), {"user": None, "GET": {"formato": "carta"}})(),
    )

    assert contexto["etiqueta_valor_unitario"] == "Precio Unitario sin IVA"
    assert "base_imponible_valor" in contexto
    assert "adquiriente" in contexto
    assert "ciudad" in contexto["adquiriente"]
    assert "nota_usuario" in contexto


@pytest.mark.django_db
def test_preparar_contexto_incluye_nota_facturacion_configurada():
    ConfiguracionGeneral.objects.update_or_create(
        configuracion="nota_facturacion_encabezado",
        defaults={"valor_texto": "Gracias por su compra"},
    )
    ConfiguracionGeneral.objects.update_or_create(
        configuracion="nota_facturacion_pie",
        defaults={"valor_texto": "Vuelva pronto"},
    )
    documento = DocumentoFactory()

    contexto = DocumentoImpresionService._preparar_contexto(
        documento,
        type("Req", (), {"user": None, "GET": {"formato": "carta"}})(),
    )

    assert contexto["nota_usuario_encabezado"] == "Gracias por su compra"
    assert contexto["nota_usuario_pie"] == "Vuelva pronto"
    assert contexto["nota_usuario"] == "Gracias por su compra"


@pytest.mark.django_db
def test_preparar_contexto_incluye_lineas_activo_fijo():
    """
    Las líneas AF de la FC deben salir en la impresión (items + cantidad).
    """
    from ewoa.contabilidad.models.activo_fijo import ActivoFijo
    from ewoa.contabilidad.models.activo_fijo_documento import ActivoFijoDocumento
    from ewoa.contabilidad.tests.factories import ReglaDepreciacionActivoFijoFactory
    from ewoa.inventory.tests.factories import BodegaFactory

    documento = DocumentoFactory(
        tipo_de_documento=TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA
        ),
        tot_valor_iva=Decimal("19000"),
        tot_gran_total=Decimal("119000"),
    )
    bodega = BodegaFactory()
    tipo = ReglaDepreciacionActivoFijoFactory()
    af = ActivoFijo.objects.create(
        codigo="AF000099",
        descripcion="Escritorio prueba impresión",
        regla_depreciacion=tipo,
        vida_util=60,
        activo=True,
    )
    ActivoFijoDocumento.objects.create(
        documento=documento,
        activo_fijo=af,
        bodega=bodega,
        cantidad=Decimal("1"),
        valor_unitario=Decimal("100000"),
        porcentaje_iva=Decimal("19"),
        valor_iva=Decimal("19000"),
        valor_total=Decimal("119000"),
    )

    contexto = DocumentoImpresionService._preparar_contexto(
        documento,
        type("Req", (), {"user": None, "GET": {"formato": "tirilla_pdf"}})(),
    )

    assert len(contexto["items"]) == 1
    assert contexto["items"][0]["producto"].descripcion == "Escritorio prueba impresión"
    assert contexto["total_cantidad_items"] == Decimal("1")
    assert contexto["documento_totales_fmt"]["subtotal"] != "0,00"
    assert any(i["nombre"].upper().startswith("IVA") for i in contexto["impuestos"])


@pytest.mark.django_db
def test_preparar_contexto_gasto_incluye_inc_en_item_y_flag():
    """
    FC en modo gasto: impresión debe exponer INC % e es_detalle_gasto.
    """
    from ewoa.inventory.models.documentos import ModoDetalleDocumentoChoices
    from ewoa.inventory.models.gasto import CategoriaGasto, Gasto
    from ewoa.inventory.models.gasto_documento import GastoDocumento

    documento = DocumentoFactory(
        tipo_de_documento=TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA
        ),
        modo_detalle=ModoDetalleDocumentoChoices.GASTO,
        tot_valor_iva=Decimal("0"),
        tot_valor_inc=Decimal("20000"),
        tot_gran_total=Decimal("270000"),
    )
    cat, _ = CategoriaGasto.objects.get_or_create(
        codigo="ADM-IMP",
        defaults={"nombre": "Admin impresión INC", "activo": True},
    )
    gasto = Gasto.objects.filter(codigo="G-IMP-ASEO").first()
    if gasto is None:
        gasto = Gasto.objects.create(
            codigo="G-IMP-ASEO",
            nombre="Aseo cafetería impresión INC",
            categoria=cat,
            activo=True,
        )
    GastoDocumento.objects.create(
        documento=documento,
        gasto=gasto,
        valor_base=Decimal("250000"),
        porcentaje_iva=Decimal("0"),
        valor_iva=Decimal("0"),
        porcentaje_consumo=Decimal("8"),
        valor_consumo=Decimal("20000"),
        valor_total=Decimal("270000"),
    )

    contexto = DocumentoImpresionService._preparar_contexto(
        documento,
        type("Req", (), {"user": None, "GET": {"formato": "carta"}})(),
    )

    assert contexto["es_detalle_gasto"] is True
    assert len(contexto["items"]) == 1
    item = contexto["items"][0]
    assert item["es_gasto"] is True
    assert item["impuesto_inc_porcentaje"] == Decimal("8")
    assert "8,00" in item["impuesto_inc_porcentaje_fmt"]
    assert item["tot_valor_inc"] == Decimal("20000")
    assert any(
        "INC" in (i["nombre"] or "").upper() or "CONSUMO" in (i["nombre"] or "").upper()
        for i in contexto["impuestos"]
    )


@pytest.mark.django_db
def test_preparar_contexto_incluye_bolsas_tirilla():
    documento = DocumentoFactory(
        cantidad_de_bolsas=3,
        valor_total_bolsas=Decimal("900"),
        tot_gran_total=Decimal("5900"),
    )

    contexto = DocumentoImpresionService._preparar_contexto(
        documento,
        type("Req", (), {"user": None, "GET": {"formato": "tirilla_pdf"}})(),
    )

    bolsas = contexto["bolsas_tirilla"]
    assert bolsas["activo"] is True
    assert bolsas["cantidad"] == 3
    assert bolsas["valor"] == Decimal("900")
    assert bolsas["etiqueta"] == "Bolsas (3) und"
    assert bolsas["valor_fmt"] is not None


def test_resolver_domicilio_tirilla_activo_con_datos():
    from types import SimpleNamespace

    documento = SimpleNamespace(
        domicilio_activo=True,
        domicilio_monto=Decimal("3500"),
        domicilio_nombre="Juan Pérez",
        domicilio_telefono="3001234567",
        domicilio_direccion="Calle 10 #20-30",
        domicilio_observacion="Timbre 2",
        domiciliario=SimpleNamespace(nombre="Pedro Repartidor"),
    )

    domicilio = DocumentoImpresionService._resolver_domicilio_tirilla(documento)

    assert domicilio["activo"] is True
    assert domicilio["monto"] == Decimal("3500")
    assert domicilio["monto_fmt"] is not None
    assert domicilio["etiqueta"] == "Domicilio"
    assert domicilio["tiene_datos"] is True
    assert domicilio["nombre"] == "Juan Pérez"
    assert domicilio["telefono"] == "3001234567"
    assert domicilio["direccion"] == "Calle 10 #20-30"
    assert domicilio["domiciliario"] == "Pedro Repartidor"
    assert domicilio["observacion"] == "Timbre 2"


def test_resolver_domicilio_tirilla_omite_campos_vacios():
    from types import SimpleNamespace

    documento = SimpleNamespace(
        domicilio_activo=True,
        domicilio_monto=Decimal("1000"),
        domicilio_nombre="  ",
        domicilio_telefono=None,
        domicilio_direccion="Calle 1",
        domicilio_observacion="",
        domiciliario=None,
    )

    domicilio = DocumentoImpresionService._resolver_domicilio_tirilla(documento)

    assert domicilio["tiene_datos"] is True
    assert domicilio["nombre"] is None
    assert domicilio["telefono"] is None
    assert domicilio["direccion"] == "Calle 1"
    assert domicilio["domiciliario"] is None
    assert domicilio["observacion"] is None


def test_resolver_domicilio_tirilla_solo_domiciliario():
    from types import SimpleNamespace

    documento = SimpleNamespace(
        domicilio_activo=True,
        domicilio_monto=Decimal("0"),
        domicilio_nombre="",
        domicilio_telefono="",
        domicilio_direccion="",
        domicilio_observacion="",
        domiciliario=SimpleNamespace(nombre="Ana Courier"),
    )

    domicilio = DocumentoImpresionService._resolver_domicilio_tirilla(documento)

    assert domicilio["tiene_datos"] is True
    assert domicilio["domiciliario"] == "Ana Courier"
    assert domicilio["nombre"] is None


def test_resolver_domicilio_tirilla_inactivo_sin_datos():
    from types import SimpleNamespace

    documento = SimpleNamespace(
        domicilio_activo=False,
        domicilio_monto=Decimal("0"),
        domicilio_nombre="",
        domicilio_telefono="",
        domicilio_direccion="",
        domicilio_observacion="",
        domiciliario=None,
    )

    domicilio = DocumentoImpresionService._resolver_domicilio_tirilla(documento)

    assert domicilio["activo"] is False
    assert domicilio["monto_fmt"] is None
    assert domicilio["tiene_datos"] is False
    assert domicilio["nombre"] is None
    assert domicilio["domiciliario"] is None


def test_resolver_domicilio_tirilla_activo_por_monto_sin_flag():
    from types import SimpleNamespace

    documento = SimpleNamespace(
        domicilio_activo=False,
        domicilio_monto=Decimal("2000"),
        domicilio_nombre="",
        domicilio_telefono="",
        domicilio_direccion="",
        domicilio_observacion="",
        domiciliario=None,
    )

    domicilio = DocumentoImpresionService._resolver_domicilio_tirilla(documento)

    assert domicilio["activo"] is True
    assert domicilio["monto_fmt"] is not None
    assert domicilio["tiene_datos"] is False


@pytest.mark.django_db
def test_medios_pago_impresion_suman_propina_por_linea():
    """
    500+5000 en UI → valor_pago 454.55/4545.45 + propina → se imprimen 500/5000.
    """
    from ewoa.inventory.models.forma_pago import ValoresMetodoDePagoDian
    from ewoa.inventory.tests.factories import DocumentoPagoFactory, FormaDePagoFactory
    from ewoa.utils.formatters import formato_colombiano

    documento = DocumentoFactory(tot_gran_total=Decimal("5000"))
    forma_1 = FormaDePagoFactory(metodo_pago_dian=ValoresMetodoDePagoDian.CONTADO)
    forma_2 = FormaDePagoFactory(metodo_pago_dian=ValoresMetodoDePagoDian.CONTADO)
    DocumentoPagoFactory(
        documento=documento,
        forma_pago=forma_1,
        valor_pago=Decimal("454.55"),
        valor_propina=Decimal("45.45"),
        valor_cambio=Decimal("0"),
    )
    DocumentoPagoFactory(
        documento=documento,
        forma_pago=forma_2,
        valor_pago=Decimal("4545.45"),
        valor_propina=Decimal("454.55"),
        valor_cambio=Decimal("0"),
    )

    medios = DocumentoImpresionService._get_medios_pago(documento)

    assert len(medios) == 2
    assert medios[0]["valor_pago_fmt"] == formato_colombiano(Decimal("500.00"))
    assert medios[1]["valor_pago_fmt"] == formato_colombiano(Decimal("5000.00"))


@pytest.mark.django_db
def test_resolver_propina_tirilla_suma_valor_propina_pagos():
    from ewoa.inventory.tests.factories import DocumentoPagoFactory
    from ewoa.utils.formatters import formato_colombiano

    documento = DocumentoFactory(tot_gran_total=Decimal("65000"))
    DocumentoPagoFactory(
        documento=documento,
        valor_pago=Decimal("65000"),
        valor_propina=Decimal("6000"),
    )

    propina = DocumentoImpresionService._resolver_propina_tirilla(documento)

    assert propina["activo"] is True
    assert propina["valor_fmt"] == formato_colombiano(Decimal("6000"))
    assert propina["total_con_propina_fmt"] == formato_colombiano(Decimal("71000"))


@pytest.mark.django_db
def test_agrupar_impuesto_por_tarifa_usa_tot_base():
    """Valida que la base gravable tome tot_base del ítem cuando está disponible (ej.

    IVA incluido).
    """
    tipo_venta = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        naturaleza=NaturalezaChoices.SALIDA,
        es_documento_electronico=False,
    )
    documento = DocumentoFactory(
        tipo_de_documento=tipo_venta,
        tot_valor_iva=Decimal("1596.64"),
        tot_gran_total=Decimal("10000.00"),
    )
    item = DocumentoItemFactory(
        documento=documento,
        numero_item=1,
        cantidad=Decimal("1"),
        precio_unitario=Decimal("10000.00"),
        tot_base=Decimal("8403.36"),
        tot_valor_iva=Decimal("1596.64"),
        impuesto_iva_porcentaje=Decimal("19.00"),
        tot_gran_total=Decimal("10000.00"),
    )

    grupos = DocumentoImpresionService._agrupar_impuesto_por_tarifa_desde_items(
        [item],
        nombre="IVA",
        campo_porcentaje="impuesto_iva_porcentaje",
        campo_valor="tot_valor_iva",
    )

    assert len(grupos) == 1
    assert grupos[0]["porcentaje"] == 19.0
    assert grupos[0]["base"] == Decimal("8403.36")
    assert grupos[0]["total"] == Decimal("1596.64")


@pytest.mark.django_db
def test_agrupar_impuesto_inc_usa_tot_base_inc():
    """
    La base de INC debe tomar tot_base_inc, no tot_base (IVA).
    """
    tipo_venta = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        naturaleza=NaturalezaChoices.SALIDA,
        es_documento_electronico=False,
    )
    documento = DocumentoFactory(
        tipo_de_documento=tipo_venta,
        tot_valor_iva=Decimal("1596.64"),
        tot_valor_inc=Decimal("672.27"),
        tot_gran_total=Decimal("11000.00"),
    )
    item = DocumentoItemFactory(
        documento=documento,
        numero_item=1,
        cantidad=Decimal("1"),
        precio_unitario=Decimal("11000.00"),
        tot_base=Decimal("8403.36"),
        tot_base_inc=Decimal("8403.36"),
        tot_valor_iva=Decimal("1596.64"),
        tot_valor_inc=Decimal("672.27"),
        impuesto_iva_porcentaje=Decimal("19.00"),
        impuesto_inc_porcentaje=Decimal("8.00"),
        tot_gran_total=Decimal("11000.00"),
    )
    item.tot_base_inc = Decimal("5000.00")
    item.save(update_fields=["tot_base_inc"])

    grupos = DocumentoImpresionService._agrupar_impuesto_por_tarifa_desde_items(
        [item],
        nombre="INC",
        campo_porcentaje="impuesto_inc_porcentaje",
        campo_valor="tot_valor_inc",
        campo_base="tot_base_inc",
    )

    assert len(grupos) == 1
    assert grupos[0]["base"] == Decimal("5000.00")
    assert grupos[0]["total"] == Decimal("672.27")


@pytest.mark.django_db
def test_preparar_contexto_incluye_almacen_desde_mesa_pos():
    bodega = BodegaFactory(descripcion="Caja 01 — Principal")
    mesa = PosSeccionMesaFactory(seccion_bodega=PosSeccionBodegaFactory(bodega=bodega))
    documento = DocumentoFactory(mesa=mesa)
    req = type("Req", (), {"user": None, "GET": {"formato": "tirilla_pdf"}})()

    contexto = DocumentoImpresionService._preparar_contexto(documento, req)

    assert contexto["almacen_descripcion"] == "Caja 01 — Principal"


@pytest.mark.django_db
def test_preparar_contexto_almacen_desde_bodega_item_sin_mesa():
    bodega = BodegaFactory(descripcion="Bodega Norte")
    documento = DocumentoFactory(mesa=None)
    DocumentoItemFactory(documento=documento, bodega=bodega, numero_item=1)
    req = type("Req", (), {"user": None, "GET": {"formato": "carta"}})()

    contexto = DocumentoImpresionService._preparar_contexto(documento, req)

    assert contexto["almacen_descripcion"] == "Bodega Norte"


@pytest.mark.django_db
def test_preparar_contexto_titulo_factura_venta_electronica_dian():
    tipo_elec = TipoDocumentoFactory(
        descripcion="Factura de Venta Electrónica",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        es_documento_electronico=True,
    )
    documento = DocumentoFactory(tipo_de_documento=tipo_elec)
    contexto = DocumentoImpresionService._preparar_contexto(
        documento,
        type("Req", (), {"user": None, "GET": {"formato": "carta"}})(),
    )
    assert contexto["titulo_documento_impresion"] == "Factura Electrónica de Venta"


@pytest.mark.django_db
def test_preparar_contexto_total_cantidad_items_sin_decimales_enteros():
    documento = DocumentoFactory()
    DocumentoItemFactory(documento=documento, cantidad=2, numero_item=1)
    DocumentoItemFactory(documento=documento, cantidad=3, numero_item=2)

    contexto = DocumentoImpresionService._preparar_contexto(
        documento,
        type("Req", (), {"user": None, "GET": {"formato": "tirilla_pdf"}})(),
    )

    assert contexto["total_cantidad_items_fmt"] == "5"
    assert contexto["items"][0]["cantidad_fmt"] == "2"
    assert contexto["items"][1]["cantidad_fmt"] == "3"


@pytest.mark.django_db
def test_etiqueta_medio_pago_impresion_usa_descripcion_forma_no_solo_dian():
    from ewoa.inventory.tests.factories import (
        DocumentoPagoFactory,
        FormaDePagoFactory,
        MedioPagoDianFactory,
    )

    medio_dian = MedioPagoDianFactory(descripcion="Consignación bancaria")
    forma = FormaDePagoFactory(descripcion="Nequi", medio_pago_dian=medio_dian)

    etiqueta = DocumentoImpresionService._etiqueta_resumen_forma_pago(forma)
    assert etiqueta == "Nequi"

    documento = DocumentoFactory()
    DocumentoPagoFactory(documento=documento, forma_pago=forma, valor_pago=Decimal("1"))
    medios = DocumentoImpresionService._get_medios_pago(documento)
    assert medios[0]["etiqueta_resumen"] == "Nequi"


@pytest.mark.django_db
def test_nit_con_digito_verificacion():
    assert (
        DocumentoImpresionService._nit_con_digito_verificacion("901057473")
        == "901057473-4"
    )
    assert (
        DocumentoImpresionService._nit_con_digito_verificacion("901057473-4")
        == "901057473-4"
    )


@pytest.mark.django_db
def test_contexto_impresion_retenciones_en_bloque_izquierdo_no_en_filas_totales():
    documento = DocumentoFactory()
    contexto = DocumentoImpresionService._preparar_contexto(
        documento,
        type("Req", (), {"user": None, "GET": {"formato": "carta"}})(),
    )
    assert contexto["mostrar_retenciones_en_filas_totales"] is False
