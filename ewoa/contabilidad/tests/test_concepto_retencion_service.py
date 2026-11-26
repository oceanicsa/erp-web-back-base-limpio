"""
Pruebas — consulta ConceptoRetencion en tenant.
"""

from decimal import Decimal
from uuid import uuid4

import pytest
from django.contrib.auth.models import Permission

from ewoa.contabilidad.errors.errores_concepto_retencion import (
    ConceptoRetencionPermissionError,
)
from ewoa.contabilidad.models.concepto_retencion import ConceptoRetencion
from ewoa.contabilidad.models.uvt import Uvt
from ewoa.contabilidad.services.concepto_retencion_service import (
    ConceptoRetencionService,
)
from ewoa.contabilidad.tests.factories import asegurar_uvt
from ewoa.users.tests.factories import UserFactory


def _user_with_perms(*codenames: str):
    user = UserFactory()
    for codename in codenames:
        perm = Permission.objects.get(codename=codename)
        user.user_permissions.add(perm)
    user.save()
    return user


def _concepto(**kwargs) -> ConceptoRetencion:
    defaults = {
        "uuid": uuid4(),
        "concepto": "Compras generales",
        "anio": 2026,
        "valor_base_uvt": Decimal("10"),
        "pct_declarante": Decimal("2.5000"),
        "pct_no_declarante": Decimal("3.5000"),
    }
    defaults.update(kwargs)
    return ConceptoRetencion.objects.create(**defaults)


@pytest.mark.django_db
@pytest.mark.unit
class TestConceptoRetencionConsultaTenant:
    def test_lista_filtra_por_anio(self):
        user = _user_with_perms("view_conceptoretencion")
        asegurar_uvt(2026, Decimal("52374"))
        _concepto(concepto="A 2026", anio=2026)
        _concepto(concepto="B 2025", anio=2025, uuid=uuid4())

        out = ConceptoRetencionService.listar(user, anio=2026)
        assert len(out["data"]) == 1
        assert out["data"][0]["concepto"] == "A 2026"
        assert out["data"][0]["base_minima_pesos"] == "523740.000000"

    def test_lista_uvt_ausente_base_null(self):
        user = _user_with_perms("view_conceptoretencion")
        Uvt.objects.filter(anio=2026).delete()
        _concepto(anio=2026)
        out = ConceptoRetencionService.listar(user, anio=2026)
        assert out["data"][0]["valor_uvt"] is None
        assert out["data"][0]["base_minima_pesos"] is None

    def test_lista_sin_permiso(self):
        user = UserFactory()
        with pytest.raises(ConceptoRetencionPermissionError) as exc:
            ConceptoRetencionService.listar(user)
        assert exc.value.detail["code"] == "CRET_001"

    def test_filtro_concepto_solo_espacios_no_filtra(self):
        user = _user_with_perms("view_conceptoretencion")
        _concepto(concepto="Compras", anio=2026)
        _concepto(concepto="Honorarios", anio=2026, uuid=uuid4())
        out = ConceptoRetencionService.listar(user, anio=2026, concepto="   ")
        assert len(out["data"]) == 2

    def test_obtener_por_id_incluye_uvt(self):
        user = _user_with_perms("view_conceptoretencion")
        asegurar_uvt(2026, Decimal("1000"))
        obj = _concepto(anio=2026, valor_base_uvt=Decimal("2"))
        out = ConceptoRetencionService.obtener_por_id(user, obj.id)
        assert out["data"]["valor_uvt"] == "1000.000000"
        assert out["data"]["base_minima_pesos"] == "2000.000000"

    def test_anio_invalido_en_vista(self):
        from rest_framework.test import APIRequestFactory, force_authenticate

        from ewoa.contabilidad.views.concepto_retencion import ConceptoRetencionViewSet

        user = _user_with_perms("view_conceptoretencion")
        factory = APIRequestFactory()
        request = factory.get("/api/contabilidad/concepto-retencion/?anio=abc")
        force_authenticate(request, user=user)
        view = ConceptoRetencionViewSet.as_view({"get": "list"})
        response = view(request)
        assert response.status_code == 400
        assert response.data["code"] == "CRET_003"
