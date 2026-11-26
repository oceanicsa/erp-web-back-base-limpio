"""Pruebas unitarias — GET listado documentos contables (documentos-ct)."""

from uuid import uuid4

import pytest

from ewoa.common.models.tercero import Tercero, TipoDeIdentificacion
from ewoa.contabilidad.errors.errores_documento_ct import DocumentoCtPermissionError
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.services.documento_ct_service import DocumentoCtService
from ewoa.contabilidad.tests.factories import DocumentoCtFactory, TipoComprobanteFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/documentos-ct/"


def _error_code(response):
    return response.data["errors"][0]["code"]


def _error_field(response):
    return response.data["errors"][0]["field"]


def _crear_tercero() -> Tercero:
    tipo = TipoDeIdentificacion.objects.first()
    if tipo is None:
        tipo = TipoDeIdentificacion.objects.create(descripcion="Tipo identificación CT")
    return Tercero.objects.create(
        tipo_identificacion=tipo,
        identificacion=f"TCTL{uuid4().hex[:12]}",
        descripcion="Tercero listado documento CT",
        activo=True,
    )


def _crear_documento(admin, tipo, *, prefijo="B01", numero_documento=1, **kwargs):
    defaults = {
        "tipo_comprobante": tipo,
        "prefijo": prefijo,
        "numero_documento": numero_documento,
        "usuario": admin,
        "anio": 2024,
        "mes": 6,
        "dia": 15,
        "fecha_texto": "2024-06-15",
    }
    defaults.update(kwargs)
    return DocumentoCtFactory(**defaults)


def _ids(response):
    return [item["id"] for item in response.data["data"]]


@pytest.mark.django_db
class TestDocumentoCtListOk:
    def test_list_tipo_comprobante_valido_sin_filtros(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True)
        otro_tipo = TipoComprobanteFactory(activo=True)
        doc = _crear_documento(admin, tipo, prefijo="A01", numero_documento=5)
        _crear_documento(admin, otro_tipo, prefijo="A01", numero_documento=5)
        api_client.force_authenticate(user=admin)

        response = api_client.get(URL, {"tipo_comprobante": tipo.id})

        assert response.status_code == 200
        assert response.data["message"] == "Documentos Contables"
        assert len(response.data["data"]) == 1
        assert response.data["data"][0]["id"] == doc.id

    def test_list_vacio_sin_coincidencias(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True)
        api_client.force_authenticate(user=admin)

        response = api_client.get(URL, {"tipo_comprobante": tipo.id})

        assert response.status_code == 200
        assert response.data["data"] == []

    def test_list_ordenado_prefijo_y_numero(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True)
        d1 = _crear_documento(
            admin, tipo, prefijo="Z99", numero_documento=10, fecha_texto="2024-01-01"
        )
        d2 = _crear_documento(
            admin, tipo, prefijo="A01", numero_documento=99, fecha_texto="2024-01-02"
        )
        d3 = _crear_documento(
            admin, tipo, prefijo="A01", numero_documento=1, fecha_texto="2024-01-03"
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(URL, {"tipo_comprobante": tipo.id})

        assert response.status_code == 200
        assert _ids(response) == [d3.id, d2.id, d1.id]

    def test_filtro_rango_fechas_valido(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True)
        dentro = _crear_documento(
            admin,
            tipo,
            prefijo="F01",
            numero_documento=1,
            anio=2024,
            mes=6,
            dia=10,
            fecha_texto="2024-06-10",
        )
        _crear_documento(
            admin,
            tipo,
            prefijo="F02",
            numero_documento=2,
            anio=2024,
            mes=5,
            dia=31,
            fecha_texto="2024-05-31",
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            URL,
            {
                "tipo_comprobante": tipo.id,
                "fecha_inicial": "2024-06-01",
                "fecha_final": "2024-06-30",
            },
        )

        assert response.status_code == 200
        assert _ids(response) == [dentro.id]

    def test_filtro_mes_13_en_rango(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True)
        cierre = _crear_documento(
            admin,
            tipo,
            prefijo="M13",
            numero_documento=1,
            anio=2024,
            mes=13,
            dia=31,
            fecha_texto="2024-13-31",
        )
        _crear_documento(
            admin,
            tipo,
            prefijo="M13",
            numero_documento=2,
            anio=2024,
            mes=12,
            dia=31,
            fecha_texto="2024-12-31",
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            URL,
            {
                "tipo_comprobante": tipo.id,
                "fecha_inicial": "2024-13-01",
                "fecha_final": "2024-13-31",
            },
        )

        assert response.status_code == 200
        assert _ids(response) == [cierre.id]

    def test_filtro_prefijo_valido(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True)
        doc = _crear_documento(admin, tipo, prefijo="PX1", numero_documento=1)
        _crear_documento(admin, tipo, prefijo="PX2", numero_documento=2)
        api_client.force_authenticate(user=admin)

        response = api_client.get(URL, {"tipo_comprobante": tipo.id, "prefijo": "PX1"})

        assert response.status_code == 200
        assert _ids(response) == [doc.id]

    def test_prefijo_inexistente_lista_vacia(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True)
        _crear_documento(admin, tipo, prefijo="PX1", numero_documento=1)
        api_client.force_authenticate(user=admin)

        response = api_client.get(URL, {"tipo_comprobante": tipo.id, "prefijo": "ZZZ"})

        assert response.status_code == 200
        assert response.data["data"] == []

    def test_filtro_numero_documento_valido(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True)
        doc = _crear_documento(admin, tipo, prefijo="N01", numero_documento=42)
        _crear_documento(admin, tipo, prefijo="N01", numero_documento=43)
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            URL, {"tipo_comprobante": tipo.id, "numero_documento": 42}
        )

        assert response.status_code == 200
        assert _ids(response) == [doc.id]

    def test_filtro_tercero_valido(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True)
        tercero = _crear_tercero()
        doc = _crear_documento(
            admin, tipo, prefijo="T01", numero_documento=1, tercero=tercero
        )
        _crear_documento(admin, tipo, prefijo="T02", numero_documento=2, tercero=None)
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            URL, {"tipo_comprobante": tipo.id, "tercero": tercero.id}
        )

        assert response.status_code == 200
        assert _ids(response) == [doc.id]

    def test_tercero_inexistente_lista_vacia(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True)
        _crear_documento(admin, tipo, prefijo="T01", numero_documento=1)
        api_client.force_authenticate(user=admin)

        response = api_client.get(URL, {"tipo_comprobante": tipo.id, "tercero": 999999})

        assert response.status_code == 200
        assert response.data["data"] == []

    def test_todos_los_filtros_validos(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True)
        tercero = _crear_tercero()
        doc = _crear_documento(
            admin,
            tipo,
            prefijo="ALL",
            numero_documento=7,
            tercero=tercero,
            anio=2024,
            mes=7,
            dia=1,
            fecha_texto="2024-07-01",
        )
        _crear_documento(
            admin,
            tipo,
            prefijo="ALL",
            numero_documento=8,
            tercero=tercero,
            fecha_texto="2024-08-01",
        )
        _crear_documento(
            admin,
            tipo,
            prefijo="ALL",
            numero_documento=9,
            tercero=None,
            fecha_texto="2024-07-01",
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            URL,
            {
                "tipo_comprobante": tipo.id,
                "fecha_inicial": "2024-07-01",
                "fecha_final": "2024-07-31",
                "prefijo": "ALL",
                "numero_documento": 7,
                "tercero": tercero.id,
            },
        )

        assert response.status_code == 200
        assert _ids(response) == [doc.id]

    def test_tipo_y_rango_fechas(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True)
        otro = TipoComprobanteFactory(activo=True)
        doc = _crear_documento(
            admin,
            tipo,
            prefijo="TR1",
            numero_documento=1,
            fecha_texto="2024-03-15",
        )
        _crear_documento(
            admin,
            tipo,
            prefijo="TR2",
            numero_documento=2,
            fecha_texto="2024-01-01",
        )
        _crear_documento(
            admin,
            otro,
            prefijo="TR3",
            numero_documento=3,
            fecha_texto="2024-03-20",
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            URL,
            {
                "tipo_comprobante": tipo.id,
                "fecha_inicial": "2024-03-01",
                "fecha_final": "2024-03-31",
            },
        )

        assert response.status_code == 200
        assert _ids(response) == [doc.id]

    def test_prefijo_y_numero_documento_exacto(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True)
        doc = _crear_documento(admin, tipo, prefijo="EX1", numero_documento=100)
        _crear_documento(admin, tipo, prefijo="EX1", numero_documento=101)
        _crear_documento(admin, tipo, prefijo="EX2", numero_documento=100)
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            URL,
            {
                "tipo_comprobante": tipo.id,
                "prefijo": "EX1",
                "numero_documento": 100,
            },
        )

        assert response.status_code == 200
        assert _ids(response) == [doc.id]

    def test_tercero_y_rango_fechas(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True)
        tercero = _crear_tercero()
        doc = _crear_documento(
            admin,
            tipo,
            prefijo="TF1",
            numero_documento=1,
            tercero=tercero,
            fecha_texto="2024-04-10",
        )
        _crear_documento(
            admin,
            tipo,
            prefijo="TF2",
            numero_documento=2,
            tercero=tercero,
            fecha_texto="2024-05-10",
        )
        _crear_documento(
            admin,
            tipo,
            prefijo="TF3",
            numero_documento=3,
            tercero=None,
            fecha_texto="2024-04-10",
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            URL,
            {
                "tipo_comprobante": tipo.id,
                "tercero": tercero.id,
                "fecha_inicial": "2024-04-01",
                "fecha_final": "2024-04-30",
            },
        )

        assert response.status_code == 200
        assert _ids(response) == [doc.id]

    def test_combinacion_filtros_sin_coincidencias(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True)
        _crear_documento(admin, tipo, prefijo="NC1", numero_documento=1)
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            URL,
            {
                "tipo_comprobante": tipo.id,
                "prefijo": "NC1",
                "numero_documento": 999,
            },
        )

        assert response.status_code == 200
        assert response.data["data"] == []

    def test_busqueda_prefijo_numero(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True)
        doc = _crear_documento(admin, tipo, prefijo="01", numero_documento=2211)
        _crear_documento(admin, tipo, prefijo="01", numero_documento=2212)
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            URL,
            {"tipo_comprobante": tipo.id, "busqueda": "01-2211"},
        )

        assert response.status_code == 200
        assert _ids(response) == [doc.id]

    def test_ordering_reciente(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True)
        viejo = _crear_documento(
            admin,
            tipo,
            prefijo="O01",
            numero_documento=1,
            fecha_texto="2024-01-01",
        )
        reciente = _crear_documento(
            admin,
            tipo,
            prefijo="O01",
            numero_documento=2,
            fecha_texto="2024-06-01",
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            URL,
            {
                "tipo_comprobante": tipo.id,
                "ordering": "-anio,-mes,-dia,-id",
            },
        )

        assert response.status_code == 200
        assert _ids(response) == [reciente.id, viejo.id]


@pytest.mark.django_db
class TestDocumentoCtListErrores:
    def test_sin_tipo_comprobante(self, api_client, admin):
        api_client.force_authenticate(user=admin)

        response = api_client.get(URL)

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_004"
        assert _error_field(response) == "tipo_comprobante"

    def test_tipo_comprobante_no_numerico(self, api_client, admin):
        api_client.force_authenticate(user=admin)

        response = api_client.get(URL, {"tipo_comprobante": "abc"})

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"
        assert _error_field(response) == "tipo_comprobante"

    def test_fecha_inicial_formato_invalido(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True)
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            URL,
            {"tipo_comprobante": tipo.id, "fecha_inicial": "31-06-2024"},
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"
        assert _error_field(response) == "fecha_inicial"

    def test_fecha_final_formato_invalido(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True)
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            URL,
            {"tipo_comprobante": tipo.id, "fecha_final": "2024/06/30"},
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"
        assert _error_field(response) == "fecha_final"

    def test_fecha_inicial_mayor_que_final(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True)
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            URL,
            {
                "tipo_comprobante": tipo.id,
                "fecha_inicial": "2024-06-30",
                "fecha_final": "2024-06-01",
            },
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"
        assert _error_field(response) == "fecha_inicial"

    def test_numero_documento_no_numerico(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True)
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            URL,
            {"tipo_comprobante": tipo.id, "numero_documento": "x"},
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"
        assert _error_field(response) == "numero_documento"

    def test_sin_permiso_ver(self, api_client):
        user = UserFactory()
        api_client.force_authenticate(user=user)

        response = api_client.get(URL, {"tipo_comprobante": 1})

        assert response.status_code == 403
        assert _error_code(response) == "DOCCT_001"

    def test_sin_permiso_servicio(self):
        user = UserFactory()
        with pytest.raises(DocumentoCtPermissionError) as exc:
            DocumentoCtService.consultar(
                user=user, query_params={"tipo_comprobante": 1}
            )
        assert exc.value.detail["errors"][0]["code"] == "DOCCT_001"


@pytest.mark.django_db
class TestDocumentoCtListPaginacion:
    def test_respuesta_incluye_paginacion(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True)
        for n in range(1, 4):
            _crear_documento(
                admin,
                tipo,
                prefijo="PG1",
                numero_documento=n,
                fecha_texto=f"2024-06-{n:02d}",
            )
        api_client.force_authenticate(user=admin)

        response = api_client.get(URL, {"tipo_comprobante": tipo.id, "page_size": 2})

        assert response.status_code == 200
        assert response.data["message"] == "Documentos Contables"
        assert len(response.data["data"]) == 2
        assert response.data["count"] == 3
        assert "next" in response.data
        assert "previous" in response.data
