"""Tests — cache tenant del listado de plan de cuentas."""

import pytest
from django.core.cache import cache

from ewoa.contabilidad.serializers.plan_de_cuentas import PlanDeCuentasSerializer
from ewoa.contabilidad.services.plan_de_cuentas_cache_service import (
    cache_key_plan_cuentas,
    invalidar_cache_plan_cuentas,
    obtener_listado_cacheado,
    parchear_listado_cacheado,
)
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory

URL = "/api/contabilidad/plan-de-cuentas/"


@pytest.fixture(autouse=True)
def _limpia_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.mark.django_db
def test_list_usa_cache_en_segunda_peticion(api_client, admin):
    PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    api_client.force_authenticate(user=admin)
    key = cache_key_plan_cuentas(user=admin)

    r1 = api_client.get(URL)
    assert r1.status_code == 200
    assert cache.get(key) is not None

    r2 = api_client.get(URL)
    assert r2.status_code == 200
    assert r2.data["data"] == r1.data["data"]


@pytest.mark.django_db
def test_list_refresca_cache_si_cambia_cantidad(api_client, admin):
    PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    api_client.force_authenticate(user=admin)

    r1 = api_client.get(URL)
    assert len(r1.data["data"]) == 1

    PlanDeCuentasFactory(cuenta_contable="2", cuenta_padre=None)

    r2 = api_client.get(URL)
    assert len(r2.data["data"]) == 2

    PlanDeCuentasFactory(cuenta_contable="1105", descripcion="Caja", cuenta_padre=None)
    PlanDeCuentasFactory(cuenta_contable="2105", descripcion="Otro", cuenta_padre=None)
    api_client.force_authenticate(user=admin)

    api_client.get(URL)
    key = cache_key_plan_cuentas(user=admin)
    assert cache.get(key) is not None

    response = api_client.get(URL, {"search": "Caja"})

    assert response.status_code == 200
    assert len(response.data["data"]) >= 1
    assert any("Caja" in row["descripcion"] for row in response.data["data"])
    assert cache.get(key) is not None


@pytest.mark.django_db
def test_parchear_listado_cacheado_tras_create(admin):
    user = admin
    PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)

    def queryset_factory():
        from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas

        return PlanDeCuentas.objects.select_related("cuenta_padre").order_by(
            "cuenta_contable"
        )

    data = obtener_listado_cacheado(
        user, queryset_factory, serializer_class=PlanDeCuentasSerializer
    )
    assert len(data) == 1

    nueva = PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=None)
    row = PlanDeCuentasSerializer(nueva).data
    parchear_listado_cacheado(user, agregadas=[row])

    cached = cache.get(cache_key_plan_cuentas(user=user))
    assert len(cached) == 2
    assert {item["cuenta_contable"] for item in cached} == {"1", "11"}


@pytest.mark.django_db
def test_invalidar_cache_plan_cuentas(admin):
    user = admin
    key = cache_key_plan_cuentas(user=user)
    cache.set(key, [{"id": 1}], timeout=60)
    invalidar_cache_plan_cuentas(user=user)
    assert cache.get(key) is None
