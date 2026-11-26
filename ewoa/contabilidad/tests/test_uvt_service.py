"""
Pruebas unitarias de consulta UVT en tenant (datos replicados desde admin).
"""

import pytest
from django.contrib.auth.models import Permission

from ewoa.contabilidad.errors.errores_uvt import UvtNotFoundError, UvtPermissionError
from ewoa.contabilidad.models.uvt import Uvt
from ewoa.contabilidad.services.uvt_service import UvtService
from ewoa.contabilidad.tests.factories import UvtFactory
from ewoa.users.tests.factories import UserFactory


def _user_with_perms(*codenames: str):
    user = UserFactory()
    for codename in codenames:
        perm = Permission.objects.get(codename=codename)
        user.user_permissions.add(perm)
    user.save()
    return user


@pytest.mark.django_db
@pytest.mark.unit
class TestUvtConsultaTenant:
    def test_lista_con_registros(self):
        user = _user_with_perms("view_uvt")
        UvtFactory()
        out = UvtService.listar(user)
        assert out["message"] == "UVTs"
        assert len(out["data"]) >= 1

    def test_lista_vacia(self):
        user = _user_with_perms("view_uvt")
        Uvt.objects.all().delete()
        out = UvtService.listar(user)
        assert out["data"] == []

    def test_lista_sin_permiso_uvt_001(self):
        user = UserFactory()
        with pytest.raises(UvtPermissionError) as exc:
            UvtService.listar(user)
        assert exc.value.detail["code"] == "UVT_001"

    def test_consulta_exitosa(self):
        user = _user_with_perms("view_uvt")
        uvt = UvtFactory()
        out = UvtService.obtener_por_id(user, uvt.id)
        assert out["message"] == "UVT"
        assert out["data"]["id"] == uvt.id
        assert out["data"]["valor"] == f"{uvt.valor:.6f}"

    def test_registro_inexistente_uvt_003(self):
        user = _user_with_perms("view_uvt")
        with pytest.raises(UvtNotFoundError) as exc:
            UvtService.obtener_por_id(user, 99999)
        assert exc.value.detail["code"] == "UVT_003"

    def test_listar_filtra_por_anio(self):
        user = _user_with_perms("view_uvt")
        from ewoa.contabilidad.tests.factories import asegurar_uvt

        asegurar_uvt(2026)
        UvtFactory(anio=2025)
        out = UvtService.listar(user, anio=2026)
        assert all(int(row["anio"]) == 2026 for row in out["data"])

    def test_obtener_valor_por_anio_ok_y_none(self):
        uvt = UvtFactory(anio=2031)
        assert UvtService.obtener_valor_por_anio(2031) == uvt.valor
        assert UvtService.obtener_valor_por_anio(1991) is None

    def test_api_list_y_retrieve(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        uvt = UvtFactory(anio=2027)
        listing = api_client.get("/api/contabilidad/uvts/", {"anio": 2027})
        assert listing.status_code == 200, listing.data
        assert any(row["id"] == uvt.id for row in listing.data["data"])

        detail = api_client.get(f"/api/contabilidad/uvts/{uvt.id}/")
        assert detail.status_code == 200
        assert detail.data["data"]["id"] == uvt.id
