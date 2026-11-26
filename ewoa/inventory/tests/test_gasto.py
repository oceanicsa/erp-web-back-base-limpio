"""Tests — catálogo de gastos HU-01."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import EstadoEdicionChoices
from ewoa.inventory.models.gasto import CategoriaGasto, Gasto
from ewoa.inventory.models.gasto_documento import GastoDocumento
from ewoa.inventory.tests.factories import DocumentoFactory, TipoDocumentoFactory

URL_GASTOS = "/api/inventario/gastos/"
URL_CAT = "/api/inventario/categorias-gasto/"
URL_TOP = f"{URL_GASTOS}top-usados/"

pytestmark = pytest.mark.django_db


def test_seed_carga_gastos_catalogo_v2():
    from ewoa.inventory.services.poblar_gastos_catalogo_loader import (
        poblar_gastos_catalogo,
    )

    # Reaplicar catálogo actual (reuse-db puede tener seed de migraciones viejas).
    poblar_gastos_catalogo()

    assert CategoriaGasto.objects.count() >= 5
    assert Gasto.objects.filter(codigo="G000102", activo=True).exists()
    assert Gasto.objects.get(codigo="G000102").nombre == "Arrendamiento"
    assert Gasto.objects.filter(codigo__startswith="G0001", activo=True).count() >= 17
    assert not Gasto.objects.filter(
        codigo__in=("G000106", "G000110", "G000114", "G000117"), activo=True
    ).exists()
    assert not Gasto.objects.filter(
        nombre__in=(
            "Comisiones bancarias",
            "Intereses y gastos financieros",
            "Multas y sanciones (no deducible)",
            "Pruebas",
        ),
        activo=True,
    ).exists()


def test_poblar_gastos_catalogo_libera_nombre_seed_anterior():
    """El catálogo v2 reutiliza nombres del seed 0077 con códigos G000101+."""
    from ewoa.inventory.services.poblar_gastos_catalogo_loader import (
        poblar_gastos_catalogo,
    )

    cat = CategoriaGasto.objects.filter(codigo="ADM").first()
    assert cat is not None

    Gasto.objects.filter(codigo="G000101").delete()
    Gasto.objects.create(
        codigo="G000003",
        nombre="Acueducto y alcantarillado",
        categoria=cat,
        activo=True,
    )

    poblar_gastos_catalogo()

    assert Gasto.objects.filter(
        codigo="G000101",
        nombre="Acueducto y alcantarillado",
        activo=True,
    ).exists()
    assert not Gasto.objects.filter(codigo="G000003").exists()


def test_listar_gastos(api_client, admin):
    api_client.force_authenticate(admin)
    resp = api_client.get(URL_GASTOS)
    assert resp.status_code == 200
    data = resp.data.get("results", resp.data)
    assert len(data) >= 1


def test_buscar_gastos_por_search(api_client, admin):
    api_client.force_authenticate(admin)
    resp = api_client.get(URL_GASTOS, {"search": "Arrendamiento"})
    assert resp.status_code == 200
    results = resp.data.get("results", resp.data)
    assert len(results) >= 1
    assert any("Arrendamiento" in r["nombre"] for r in results)

    resp_vacio = api_client.get(URL_GASTOS, {"search": "ZZZ_NO_EXISTE_XYZ"})
    assert resp_vacio.status_code == 200
    assert resp_vacio.data.get("results", resp_vacio.data) == []


def test_crear_gasto_autogenera_codigo(api_client, admin):
    api_client.force_authenticate(admin)
    cat = CategoriaGasto.objects.filter(codigo="ADM").first()
    resp = api_client.post(
        URL_GASTOS,
        {"nombre": "Gasto prueba único XYZ", "categoria_id": cat.id},
        format="json",
    )
    assert resp.status_code == 201, resp.data
    data = resp.data["data"]
    assert data["codigo"].startswith("G")
    assert data["nombre"] == "Gasto prueba único XYZ"
    assert data["categoria_nombre"] == "Administrativos"
    assert data["estado"] == "Activo"


def test_nombre_unico(api_client, admin):
    api_client.force_authenticate(admin)
    api_client.post(URL_GASTOS, {"nombre": "Duplicado Test"}, format="json")
    resp = api_client.post(URL_GASTOS, {"nombre": "Duplicado Test"}, format="json")
    assert resp.status_code == 400
    assert resp.data["errors"][0]["code"] == "GAS_004"


def test_sin_categoria_etiqueta(api_client, admin):
    api_client.force_authenticate(admin)
    resp = api_client.post(
        URL_GASTOS, {"nombre": "Gasto sin categoría ZZ"}, format="json"
    )
    assert resp.status_code == 201
    assert resp.data["data"]["categoria_nombre"] == "Sin categoría"


def test_solo_seleccionables_excluye_inactivos(api_client, admin):
    api_client.force_authenticate(admin)
    g = Gasto.objects.first()
    g.activo = False
    g.save(update_fields=["activo"])
    resp = api_client.get(URL_GASTOS, {"solo_seleccionables": "true"})
    assert resp.status_code == 200
    results = resp.data.get("results", resp.data)
    ids = [r["id"] for r in results]
    assert g.id not in ids


@pytest.mark.django_db
def test_gasto_foto_subida_s3(api_client, admin, monkeypatch):
    api_client.force_authenticate(admin)
    fake_key = "data_clients/suscriptor_1/empresa_1/gastos/gasto_99/foto_abc.png"

    def _fake_upload(*, foto_base64, user, gasto_id):
        assert foto_base64.startswith("data:image/")
        return fake_key

    monkeypatch.setattr(
        "ewoa.inventory.services.gasto_services.upload_gasto_foto_base64_to_s3",
        _fake_upload,
    )

    resp = api_client.post(
        URL_GASTOS,
        {
            "nombre": "Gasto con imagen TMP",
            "foto": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
        },
        format="json",
    )
    assert resp.status_code == 201, resp.data
    assert resp.data["data"]["foto"] == fake_key
    assert resp.data["data"]["foto_url"] is None or isinstance(
        resp.data["data"]["foto_url"], str
    )


@pytest.mark.django_db
def test_gasto_foto_rechaza_key_s3_en_create(api_client, admin):
    """En create solo se acepta base64 (igual que productos); no keys S3 arbitrarias."""
    api_client.force_authenticate(admin)
    resp = api_client.post(
        URL_GASTOS,
        {
            "nombre": "Gasto key foránea TMP",
            "foto": "data_clients/suscriptor_99/empresa_99/gastos/gasto_1/foto_x.png",
        },
        format="json",
    )
    assert resp.status_code == 400
    assert resp.data["errors"][0]["code"] == "GAS_007"
    assert resp.data["errors"][0]["field"] == "foto"


@pytest.mark.django_db
def test_gasto_foto_invalida(api_client, admin):
    api_client.force_authenticate(admin)
    resp = api_client.post(
        URL_GASTOS,
        {"nombre": "Gasto foto mala", "foto": "no-es-imagen"},
        format="json",
    )
    assert resp.status_code == 400
    assert resp.data["errors"][0]["code"] == "GAS_007"
    assert resp.data["errors"][0]["field"] == "foto"


def test_eliminar_sin_movimientos(api_client, admin):
    api_client.force_authenticate(admin)
    created = api_client.post(
        URL_GASTOS, {"nombre": "Gasto borrable TMP"}, format="json"
    )
    gid = created.data["data"]["id"]
    resp = api_client.delete(f"{URL_GASTOS}{gid}/")
    assert resp.status_code == 200
    assert not Gasto.objects.filter(id=gid).exists()


def test_categoria_crud(api_client, admin):
    api_client.force_authenticate(admin)
    created = api_client.post(
        URL_CAT, {"nombre": "Categoría temporal TEST"}, format="json"
    )
    assert created.status_code == 201, created.data
    cid = created.data["data"]["id"]
    assert created.data["data"]["codigo"].startswith("C")

    upd = api_client.patch(
        f"{URL_CAT}{cid}/",
        {
            "nombre": "Categoría temporal TEST edit",
            "codigo": created.data["data"]["codigo"],
        },
        format="json",
    )
    assert upd.status_code == 200

    Gasto.objects.create(
        codigo="G999991",
        nombre="Gasto ligado cat",
        categoria_id=cid,
        activo=True,
    )
    deleted = api_client.delete(f"{URL_CAT}{cid}/")
    assert deleted.status_code == 400
    assert deleted.data["errors"][0]["code"] == "CATGAS_005"


def test_filtro_por_categoria_y_nombre(api_client, admin):
    api_client.force_authenticate(admin)
    cat = CategoriaGasto.objects.get(codigo="ADM")
    resp = api_client.get(
        URL_GASTOS, {"categoria_id": cat.id, "nombre": "Arrendamiento"}
    )
    assert resp.status_code == 200
    results = resp.data.get("results", resp.data)
    assert any("Arrendamiento" in r["nombre"] for r in results)


def _doc_fc_cerrado(*, fecha: date):
    tipo = TipoDocumentoFactory(
        codigo=f"FC{fecha.toordinal() % 10000}",
        activo=True,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        afecta_inventario=True,
    )
    return DocumentoFactory(
        tipo_de_documento=tipo,
        fecha=fecha,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        anulado=False,
    )


def test_top_usados_vacio(api_client, admin):
    api_client.force_authenticate(admin)
    GastoDocumento.objects.all().delete()
    resp = api_client.get(URL_TOP)
    assert resp.status_code == 200
    assert resp.data["data"] == []


def test_top_usados_ordena_por_frecuencia(api_client, admin):
    api_client.force_authenticate(admin)
    GastoDocumento.objects.all().delete()
    g1 = Gasto.objects.filter(activo=True).first()
    g2 = Gasto.objects.filter(activo=True).exclude(id=g1.id).first()
    hoy = timezone.localdate()
    doc_a = _doc_fc_cerrado(fecha=hoy - timedelta(days=5))
    doc_b = _doc_fc_cerrado(fecha=hoy - timedelta(days=3))
    doc_c = _doc_fc_cerrado(fecha=hoy - timedelta(days=1))

    for doc in (doc_a, doc_b, doc_c):
        GastoDocumento.objects.create(
            documento=doc,
            gasto=g1,
            valor_base=Decimal("1000"),
            porcentaje_iva=Decimal("0"),
            valor_iva=Decimal("0"),
            porcentaje_consumo=Decimal("0"),
            valor_consumo=Decimal("0"),
            valor_total=Decimal("1000"),
        )
    GastoDocumento.objects.create(
        documento=doc_a,
        gasto=g2,
        valor_base=Decimal("500"),
        porcentaje_iva=Decimal("0"),
        valor_iva=Decimal("0"),
        porcentaje_consumo=Decimal("0"),
        valor_consumo=Decimal("0"),
        valor_total=Decimal("500"),
    )

    resp = api_client.get(URL_TOP)
    assert resp.status_code == 200, resp.data
    data = resp.data["data"]
    assert len(data) >= 2
    assert data[0]["id"] == g1.id
    assert data[0]["orden"] == 1
    assert data[0]["veces_usado"] == 3
    assert data[1]["id"] == g2.id
    assert data[1]["veces_usado"] == 1
    assert "codigo" in data[0] and "nombre" in data[0]


def test_top_usados_ignora_en_edicion_y_antiguos(api_client, admin):
    api_client.force_authenticate(admin)
    GastoDocumento.objects.all().delete()
    gasto = Gasto.objects.filter(activo=True).first()
    hoy = timezone.localdate()

    tipo = TipoDocumentoFactory(
        codigo="FCTOP",
        activo=True,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        afecta_inventario=True,
    )
    doc_edicion = DocumentoFactory(
        tipo_de_documento=tipo,
        fecha=hoy,
        estado_edicion=EstadoEdicionChoices.EN_EDICION,
        anulado=False,
    )
    GastoDocumento.objects.create(
        documento=doc_edicion,
        gasto=gasto,
        valor_base=Decimal("100"),
        porcentaje_iva=Decimal("0"),
        valor_iva=Decimal("0"),
        porcentaje_consumo=Decimal("0"),
        valor_consumo=Decimal("0"),
        valor_total=Decimal("100"),
    )
    doc_viejo = _doc_fc_cerrado(fecha=hoy - timedelta(days=100))
    GastoDocumento.objects.create(
        documento=doc_viejo,
        gasto=gasto,
        valor_base=Decimal("100"),
        porcentaje_iva=Decimal("0"),
        valor_iva=Decimal("0"),
        porcentaje_consumo=Decimal("0"),
        valor_consumo=Decimal("0"),
        valor_total=Decimal("100"),
    )

    resp = api_client.get(URL_TOP)
    assert resp.status_code == 200
    assert resp.data["data"] == []
