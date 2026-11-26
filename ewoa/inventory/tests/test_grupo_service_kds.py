"""
Auto-asociación de grupos nuevos a la única sección KDS de la bodega del usuario.
"""

import pytest
from django.contrib.auth import get_user_model

from ewoa.inventory.models.grupo import Grupo
from ewoa.inventory.services.grupo_services import GrupoService
from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.pos.models.kds import PosKdsGrupoSeccion
from ewoa.pos.tests.factories import PosKdsSeccionFactory

User = get_user_model()


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestGrupoServiceAutoAsociacionKds:
    def _user_con_bodega(self, bodega=None):
        bodega = bodega or BodegaFactory()
        user = User.objects.create_superuser(
            username=f"grupo_kds_user_{bodega.id}",
            email=f"grupo_kds_{bodega.id}@example.com",
            password="testpass123",
        )
        user.bodega = bodega
        user.save(update_fields=["bodega"])
        return user

    def test_crea_grupo_asocia_si_bodega_usuario_tiene_unica_seccion_kds(self):
        bodega = BodegaFactory()
        user = self._user_con_bodega(bodega)
        seccion = PosKdsSeccionFactory(descripcion="Cocina", activo=True, bodega=bodega)
        # Sección de otra bodega no debe interferir
        PosKdsSeccionFactory(descripcion="Bar otra bodega", activo=True)

        result = GrupoService.create_grupo(
            user, {"descripcion": "Entradas", "activo": True}
        )

        grupo_id = result["data"]["id"]
        asociacion = PosKdsGrupoSeccion.objects.filter(grupo_id=grupo_id).first()
        assert asociacion is not None
        assert asociacion.seccion_id == seccion.id
        assert asociacion.bodega_id == bodega.id

    def test_crea_grupo_no_asocia_si_usuario_sin_bodega(self):
        user = User.objects.create_superuser(
            username="grupo_sin_bodega",
            email="sin_bodega@example.com",
            password="testpass123",
        )
        PosKdsSeccionFactory(descripcion="Cocina", activo=True)

        result = GrupoService.create_grupo(
            user, {"descripcion": "Bebidas", "activo": True}
        )

        grupo_id = result["data"]["id"]
        assert Grupo.objects.filter(id=grupo_id).exists()
        assert not PosKdsGrupoSeccion.objects.filter(grupo_id=grupo_id).exists()

    def test_crea_grupo_no_asocia_si_bodega_usuario_sin_seccion_kds(self):
        bodega = BodegaFactory()
        user = self._user_con_bodega(bodega)
        otra_bodega = BodegaFactory()
        PosKdsSeccionFactory(descripcion="Cocina otra", activo=True, bodega=otra_bodega)

        result = GrupoService.create_grupo(
            user, {"descripcion": "Entradas sin kds", "activo": True}
        )

        grupo_id = result["data"]["id"]
        assert not PosKdsGrupoSeccion.objects.filter(grupo_id=grupo_id).exists()

    def test_crea_grupo_no_asocia_si_bodega_usuario_tiene_varias_secciones_kds(self):
        bodega = BodegaFactory()
        user = self._user_con_bodega(bodega)
        PosKdsSeccionFactory(descripcion="Cocina", activo=True, bodega=bodega)
        PosKdsSeccionFactory(descripcion="Bar", activo=True, bodega=bodega)

        result = GrupoService.create_grupo(
            user, {"descripcion": "Postres", "activo": True}
        )

        grupo_id = result["data"]["id"]
        assert not PosKdsGrupoSeccion.objects.filter(grupo_id=grupo_id).exists()

    def test_elimina_grupo_recien_creado_con_auto_asociacion_kds(self):
        bodega = BodegaFactory()
        user = self._user_con_bodega(bodega)
        PosKdsSeccionFactory(descripcion="Cocina", activo=True, bodega=bodega)

        result = GrupoService.create_grupo(
            user, {"descripcion": "Temporal", "activo": True}
        )
        grupo_id = result["data"]["id"]
        assert PosKdsGrupoSeccion.objects.filter(grupo_id=grupo_id).exists()

        delete_result = GrupoService.delete_grupo(user, grupo_id)

        assert delete_result["message"] == "Grupo eliminado exitosamente"
        assert not Grupo.objects.filter(id=grupo_id).exists()
        assert not PosKdsGrupoSeccion.objects.filter(grupo_id=grupo_id).exists()
