"""
Pruebas unitarias para el servicio de Secciones KDS.
"""

from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission

from ewoa.inventory.errors.errores_grupo import GrupoInactivoError, GrupoNotFoundError
from ewoa.inventory.tests.factories import BodegaFactory, GrupoFactory
from ewoa.pos.errors.errores_kds_seccion import (
    GrupoSeccionAsociadoError,
    KdsSeccionGruposRemovidosError,
    KdsSeccionNotFoundError,
    KdsSeccionPermissionError,
    KdsSeccionRequiredFieldError,
)
from ewoa.pos.models.kds import PosKdsGrupoSeccion, PosKdsSeccion
from ewoa.pos.services.kds_seccion_services import KdsSeccionService
from ewoa.pos.tests.factories import PosKdsGrupoSeccionFactory, PosKdsSeccionFactory
from ewoa.users.tests.factories import UserFactory


def _create_user_with_kds_permissions(*codenames: str):
    """Crear usuario con permisos de KDS."""
    user = UserFactory()
    for codename in codenames:
        perm = Permission.objects.get(codename=codename)
        user.user_permissions.add(perm)
    user.save()
    return user


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestKdsSeccionServiceCreate:
    """Pruebas para crear sección KDS."""

    def test_cuando_se_adiciona_seccion_con_datos_validos_entonces_crea_la_seccion(
        self,
    ):
        """Cuando se adiciona sección con datos válidos, entonces crea la sección."""
        user = _create_user_with_kds_permissions("add_poskdsseccion")
        bodega = BodegaFactory()
        grupo = GrupoFactory(activo=True)
        data = {
            "descripcion": "Sección Cocina",
            "bodega": bodega.id,
            "grupos_adicionados": [grupo.id],
        }

        result = KdsSeccionService.create_seccion(user, data)

        assert result["message"] == "Sección creada exitosamente"
        assert result["data"]["descripcion"] == "Sección Cocina"
        assert result["data"]["activo"] is True
        assert "id" in result["data"]
        assert "created_at" in result["data"]
        assert "updated_at" in result["data"]
        assert len(result["data"]["grupos_"]) == 1
        assert result["data"]["grupos_"][0]["grupo"] == grupo.id
        assert result["data"]["grupos_"][0]["grupo_desc"] == grupo.descripcion

        seccion = PosKdsSeccion.objects.get(descripcion="Sección Cocina")
        assert seccion.activo is True

    def test_cuando_se_adiciona_seccion_y_faltan_datos_requeridos_entonces_genera_error_kdssec_004(
        self,
    ):
        """Cuando se adiciona sección y faltan datos requeridos, entonces genera error KDSSEC_004."""
        user = _create_user_with_kds_permissions("add_poskdsseccion")
        data = {}

        with pytest.raises(KdsSeccionRequiredFieldError) as exc_info:
            KdsSeccionService.create_seccion(user, data)

        assert exc_info.value.detail["errors"][0]["code"] == "KDSSEC_004"

    def test_cuando_se_adiciona_seccion_sin_bodega_entonces_genera_error_kdssec_004(
        self,
    ):
        """Sin bodega no se puede crear la sección (campo obligatorio)."""
        user = _create_user_with_kds_permissions("add_poskdsseccion")
        grupo = GrupoFactory(activo=True)
        data = {
            "descripcion": "Sección sin bodega",
            "grupos_adicionados": [grupo.id],
        }

        with pytest.raises(KdsSeccionRequiredFieldError) as exc_info:
            KdsSeccionService.create_seccion(user, data)

        assert exc_info.value.detail["errors"][0]["code"] == "KDSSEC_004"
        assert exc_info.value.detail["errors"][0]["field"] == "bodega"

    def test_cuando_se_adiciona_seccion_entonces_queda_con_estado_activa(self):
        """Cuando se adiciona sección, entonces queda con estado activa."""
        user = _create_user_with_kds_permissions("add_poskdsseccion")
        bodega = BodegaFactory()
        data = {"descripcion": "Sección Bar", "bodega": bodega.id}

        result = KdsSeccionService.create_seccion(user, data)

        assert result["data"]["activo"] is True
        assert PosKdsSeccion.objects.get(descripcion="Sección Bar").activo is True

    def test_cuando_se_adiciona_seccion_con_grupo_inactivo_entonces_genera_error_grupo_007(
        self,
    ):
        """Cuando se adiciona sección con un grupo inactivo, entonces genera error GRUPO_007."""
        user = _create_user_with_kds_permissions("add_poskdsseccion")
        bodega = BodegaFactory()
        grupo = GrupoFactory(activo=False)
        data = {
            "descripcion": "Sección Test",
            "bodega": bodega.id,
            "grupos_adicionados": [grupo.id],
        }

        with pytest.raises(GrupoInactivoError) as exc_info:
            KdsSeccionService.create_seccion(user, data)

        assert exc_info.value.detail["errors"][0]["code"] == "GRUPO_007"

    def test_cuando_se_adiciona_seccion_con_grupo_no_asociado_entonces_adiciona_la_seccion(
        self,
    ):
        """Cuando se adiciona sección con un grupo que no está asociado a otra sección, entonces adiciona la sección."""
        user = _create_user_with_kds_permissions("add_poskdsseccion")
        bodega = BodegaFactory()
        grupo = GrupoFactory(activo=True)
        data = {
            "descripcion": "Sección Nueva",
            "bodega": bodega.id,
            "grupos_adicionados": [grupo.id],
        }

        result = KdsSeccionService.create_seccion(user, data)

        assert result["data"]["descripcion"] == "Sección Nueva"
        assert PosKdsGrupoSeccion.objects.filter(grupo=grupo).count() == 1

    def test_cuando_se_adiciona_seccion_con_grupo_asociado_a_otra_activa_entonces_genera_error_grusec_002(
        self,
    ):
        """Cuando se adiciona sección con un grupo que sí está asociado a otra sección activa, entonces genera error GRUSEC_002."""
        user = _create_user_with_kds_permissions("add_poskdsseccion")
        grupo = GrupoFactory(activo=True)
        bodega = BodegaFactory()
        seccion_existente = PosKdsSeccionFactory(activo=True, bodega=bodega)
        PosKdsGrupoSeccionFactory(seccion=seccion_existente, grupo=grupo)
        data = {
            "descripcion": "Sección Otra",
            "bodega": bodega.id,
            "grupos_adicionados": [grupo.id],
        }

        with pytest.raises(GrupoSeccionAsociadoError) as exc_info:
            KdsSeccionService.create_seccion(user, data)

        assert exc_info.value.detail["errors"][0]["code"] == "GRUSEC_002"

    def test_cuando_se_adiciona_seccion_con_grupo_asociado_a_otra_inactiva_entonces_genera_error_grusec_002(
        self,
    ):
        """Cuando se adiciona sección con un grupo que sí está asociado a otra sección inactiva, entonces genera error GRUSEC_002."""
        user = _create_user_with_kds_permissions("add_poskdsseccion")
        grupo = GrupoFactory(activo=True)
        bodega = BodegaFactory()
        seccion_existente = PosKdsSeccionFactory(activo=False, bodega=bodega)
        PosKdsGrupoSeccionFactory(seccion=seccion_existente, grupo=grupo)
        data = {
            "descripcion": "Sección Otra",
            "bodega": bodega.id,
            "grupos_adicionados": [grupo.id],
        }

        with pytest.raises(GrupoSeccionAsociadoError) as exc_info:
            KdsSeccionService.create_seccion(user, data)

        assert exc_info.value.detail["errors"][0]["code"] == "GRUSEC_002"

    def test_cuando_grupo_ya_en_kds_de_otra_bodega_entonces_permite_crear_seccion(
        self,
    ):
        """El mismo grupo puede estar en KDS de otra bodega sin error."""
        user = _create_user_with_kds_permissions("add_poskdsseccion")
        bodega_norte = BodegaFactory()
        bodega_sur = BodegaFactory()
        grupo = GrupoFactory(activo=True)
        seccion_norte = PosKdsSeccionFactory(bodega=bodega_norte)
        PosKdsGrupoSeccionFactory(seccion=seccion_norte, grupo=grupo)
        data = {
            "descripcion": "Cocina Sur",
            "bodega": bodega_sur.id,
            "grupos_adicionados": [grupo.id],
        }
        result = KdsSeccionService.create_seccion(user, data)
        assert result["data"]["descripcion"] == "Cocina Sur"
        assert PosKdsGrupoSeccion.objects.filter(grupo=grupo).count() == 2

    def test_cuando_grupo_tiene_bodega_desactualizada_pero_seccion_en_otra_bodega_entonces_permite_crear(
        self,
    ):
        """
        Si PosKdsGrupoSeccion.bodega_id quedó desactualizado tras mover la sección,
        la validación debe usar seccion.bodega_id (no el campo denormalizado).
        """
        user = _create_user_with_kds_permissions("add_poskdsseccion")
        bodega_origen = BodegaFactory()
        bodega_destino = BodegaFactory()
        grupo_bebidas = GrupoFactory(activo=True, descripcion="Bebidas")
        grupo_postres = GrupoFactory(activo=True, descripcion="Postres")
        seccion_movida = PosKdsSeccionFactory(bodega=bodega_destino)
        for grupo in (grupo_bebidas, grupo_postres):
            asociacion = PosKdsGrupoSeccionFactory(seccion=seccion_movida, grupo=grupo)
            # Simula filas históricas con bodega_id desactualizado.
            PosKdsGrupoSeccion.objects.filter(pk=asociacion.pk).update(
                bodega_id=bodega_origen.id
            )

        data = {
            "descripcion": "Estación vacía origen",
            "bodega": bodega_origen.id,
            "grupos_adicionados": [grupo_bebidas.id, grupo_postres.id],
        }
        result = KdsSeccionService.create_seccion(user, data)

        assert result["data"]["descripcion"] == "Estación vacía origen"
        assert result["data"]["bodega"] == bodega_origen.id
        assert len(result["data"]["grupos_"]) == 2

    def test_cuando_se_adiciona_seccion_por_usuario_sin_permiso_entonces_genera_error_kdssec_001(
        self,
    ):
        """Cuando se adiciona sección por usuario que no tiene permiso, entonces genera error KDSSEC_001."""
        user = UserFactory()
        data = {"descripcion": "Sección Test"}

        with pytest.raises(KdsSeccionPermissionError) as exc_info:
            KdsSeccionService.create_seccion(user, data)

        assert exc_info.value.detail["errors"][0]["code"] == "KDSSEC_001"

    def test_cuando_se_adiciona_seccion_con_grupos_removidos_entonces_genera_error_kdssec_006(
        self,
    ):
        """Cuando se adiciona sección y viene con lista de grupos removidos, entonces genera error KDSSEC_006."""
        user = _create_user_with_kds_permissions("add_poskdsseccion")
        bodega = BodegaFactory()
        data = {
            "descripcion": "Sección Test",
            "bodega": bodega.id,
            "grupos_removidos": [1],
        }

        with pytest.raises(KdsSeccionGruposRemovidosError) as exc_info:
            KdsSeccionService.create_seccion(user, data)

        assert exc_info.value.detail["errors"][0]["code"] == "KDSSEC_006"

    def test_cuando_se_adiciona_seccion_sin_grupos_adicionados_entonces_adiciona_sin_grupos(
        self,
    ):
        """Cuando se adiciona sección y viene sin lista de grupos adicionados, entonces adiciona la sección quedando sin grupos asociados."""
        user = _create_user_with_kds_permissions("add_poskdsseccion")
        bodega = BodegaFactory()
        data = {"descripcion": "Sección Vacía", "bodega": bodega.id}

        result = KdsSeccionService.create_seccion(user, data)

        assert result["data"]["descripcion"] == "Sección Vacía"
        assert result["data"]["grupos_"] == []


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestKdsSeccionServiceUpdate:
    """Pruebas para modificar sección KDS."""

    def test_cuando_se_modifica_seccion_a_inactiva_entonces_queda_inactiva(self):
        """Cuando se modifica sección a inactiva, entonces queda con estado inactiva."""
        user = _create_user_with_kds_permissions("change_poskdsseccion")
        seccion = PosKdsSeccionFactory(activo=True)
        data = {
            "descripcion": seccion.descripcion,
            "activo": False,
            "bodega": seccion.bodega_id,
        }

        result = KdsSeccionService.update_seccion(user, seccion.id, data)

        assert result["data"]["activo"] is False
        seccion.refresh_from_db()
        assert seccion.activo is False

    def test_cuando_se_modifica_seccion_a_activa_entonces_queda_activa(self):
        """Cuando se modifica sección a activa, entonces queda con estado activa."""
        user = _create_user_with_kds_permissions("change_poskdsseccion")
        seccion = PosKdsSeccionFactory(activo=False)
        data = {
            "descripcion": seccion.descripcion,
            "activo": True,
            "bodega": seccion.bodega_id,
        }

        result = KdsSeccionService.update_seccion(user, seccion.id, data)

        assert result["data"]["activo"] is True

    def test_cuando_se_modifica_seccion_que_no_existe_entonces_genera_error_kdssec_003(
        self,
    ):
        """Cuando se modifica una sección que no existe, entonces genera error: KDSSEC_003."""
        user = _create_user_with_kds_permissions("change_poskdsseccion")
        bodega = BodegaFactory()
        data = {"descripcion": "Test", "activo": True, "bodega": bodega.id}

        with pytest.raises(KdsSeccionNotFoundError) as exc_info:
            KdsSeccionService.update_seccion(user, 99999, data)

        assert exc_info.value.detail["errors"][0]["code"] == "KDSSEC_003"

    def test_cuando_se_modifica_seccion_por_usuario_sin_permiso_entonces_genera_error_kdssec_001(
        self,
    ):
        """Cuando se modifica sección por usuario que no tiene permiso, entonces genera error KDSSEC_001."""
        user = UserFactory()
        seccion = PosKdsSeccionFactory()
        data = {
            "descripcion": "Nueva desc",
            "activo": True,
            "bodega": seccion.bodega_id,
        }

        with pytest.raises(KdsSeccionPermissionError) as exc_info:
            KdsSeccionService.update_seccion(user, seccion.id, data)

        assert exc_info.value.detail["errors"][0]["code"] == "KDSSEC_001"

    def test_cuando_se_modifica_agregando_grupos_no_asociados_entonces_quedan_asociados(
        self,
    ):
        """Cuando se modifica una sección agregando grupos no asociados, entonces los grupos quedan asociados."""
        user = _create_user_with_kds_permissions("change_poskdsseccion")
        seccion = PosKdsSeccionFactory()
        grupo = GrupoFactory(activo=True)
        data = {
            "descripcion": seccion.descripcion,
            "bodega": seccion.bodega_id,
            "grupos_adicionados": [grupo.id],
        }

        result = KdsSeccionService.update_seccion(user, seccion.id, data)

        assert len(result["data"]["grupos_"]) == 1
        assert result["data"]["grupos_"][0]["grupo"] == grupo.id

    def test_cuando_se_modifica_agregando_grupos_ya_asociados_entonces_genera_error_grusec_002(
        self,
    ):
        """Cuando se modifica una sección agregando grupos ya asociados, entonces genera error GRUSEC_002."""
        user = _create_user_with_kds_permissions("change_poskdsseccion")
        bodega = BodegaFactory()
        seccion1 = PosKdsSeccionFactory(bodega=bodega)
        seccion2 = PosKdsSeccionFactory(bodega=bodega)
        grupo = GrupoFactory(activo=True)
        PosKdsGrupoSeccionFactory(seccion=seccion1, grupo=grupo)

        data = {
            "descripcion": seccion2.descripcion,
            "bodega": seccion2.bodega_id,
            "grupos_adicionados": [grupo.id],
        }

        with pytest.raises(GrupoSeccionAsociadoError) as exc_info:
            KdsSeccionService.update_seccion(user, seccion2.id, data)

        assert exc_info.value.detail["errors"][0]["code"] == "GRUSEC_002"

    def test_cuando_se_modifica_removiendo_grupos_entonces_quedan_removidos(self):
        """Cuando se modifica una sección removiendo grupos, entonces los grupos quedan removidos."""
        user = _create_user_with_kds_permissions("change_poskdsseccion")
        seccion = PosKdsSeccionFactory()
        grupo = GrupoFactory(activo=True)
        PosKdsGrupoSeccionFactory(seccion=seccion, grupo=grupo)

        data = {
            "descripcion": seccion.descripcion,
            "bodega": seccion.bodega_id,
            "grupos_removidos": [grupo.id],
        }

        result = KdsSeccionService.update_seccion(user, seccion.id, data)

        assert len(result["data"]["grupos_"]) == 0
        assert not PosKdsGrupoSeccion.objects.filter(
            seccion=seccion, grupo=grupo
        ).exists()

    def test_cuando_se_modifica_con_grupo_inactivo_entonces_genera_error_grupo_007(
        self,
    ):
        """Cuando se modifica sección con un grupo inactivo, entonces genera error GRUPO_007."""
        user = _create_user_with_kds_permissions("change_poskdsseccion")
        seccion = PosKdsSeccionFactory()
        grupo = GrupoFactory(activo=False)
        data = {
            "descripcion": seccion.descripcion,
            "bodega": seccion.bodega_id,
            "grupos_adicionados": [grupo.id],
        }

        with pytest.raises(GrupoInactivoError) as exc_info:
            KdsSeccionService.update_seccion(user, seccion.id, data)

        assert exc_info.value.detail["errors"][0]["code"] == "GRUPO_007"

    def test_cuando_se_modifica_sin_grupos_adicionados_ni_removidos_entonces_mantiene_grupos(
        self,
    ):
        """Cuando se modifica sección y viene sin lista de grupos adicionados ni removidos, entonces modifica la sección manteniendo los grupos asociados."""
        user = _create_user_with_kds_permissions("change_poskdsseccion")
        grupo = GrupoFactory(activo=True)
        seccion = PosKdsSeccionFactory()
        PosKdsGrupoSeccionFactory(seccion=seccion, grupo=grupo)

        data = {
            "descripcion": "Nueva descripción",
            "activo": True,
            "bodega": seccion.bodega_id,
        }

        result = KdsSeccionService.update_seccion(user, seccion.id, data)

        assert result["data"]["descripcion"] == "Nueva descripción"
        assert len(result["data"]["grupos_"]) == 1
        assert result["data"]["grupos_"][0]["grupo"] == grupo.id


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestKdsSeccionServiceDelete:
    """Pruebas para eliminar sección KDS."""

    def test_cuando_se_elimina_seccion_con_grupos_entonces_elimina_asociacion_y_seccion(
        self,
    ):
        """Cuando se elimina una sección con grupos asociados, entonces es eliminada la asociación de grupo y la sección."""
        user = _create_user_with_kds_permissions("delete_poskdsseccion")
        seccion = PosKdsSeccionFactory()
        grupo = GrupoFactory(activo=True)
        PosKdsGrupoSeccionFactory(seccion=seccion, grupo=grupo)

        result = KdsSeccionService.delete_seccion(user, seccion.id)

        assert result["message"] == "Sección eliminada exitosamente"
        assert not PosKdsSeccion.objects.filter(id=seccion.id).exists()
        assert not PosKdsGrupoSeccion.objects.filter(seccion_id=seccion.id).exists()

    def test_cuando_se_elimina_seccion_sin_grupos_entonces_es_eliminada(self):
        """Cuando se elimina una sección sin grupos asociados, entonces es eliminada la sección."""
        user = _create_user_with_kds_permissions("delete_poskdsseccion")
        seccion = PosKdsSeccionFactory()

        result = KdsSeccionService.delete_seccion(user, seccion.id)

        assert result["message"] == "Sección eliminada exitosamente"
        assert not PosKdsSeccion.objects.filter(id=seccion.id).exists()

    def test_cuando_se_elimina_seccion_que_no_existe_entonces_genera_error_kdssec_003(
        self,
    ):
        """Cuando se elimina una sección que no existe, entonces genera error: KDSSEC_003."""
        user = _create_user_with_kds_permissions("delete_poskdsseccion")

        with pytest.raises(KdsSeccionNotFoundError) as exc_info:
            KdsSeccionService.delete_seccion(user, 99999)

        assert exc_info.value.detail["errors"][0]["code"] == "KDSSEC_003"

    def test_cuando_se_elimina_seccion_por_usuario_sin_permiso_entonces_genera_error_kdssec_001(
        self,
    ):
        """Cuando se elimina sección por usuario que no tiene permiso, entonces genera error KDSSEC_001."""
        user = UserFactory()
        seccion = PosKdsSeccionFactory()

        with pytest.raises(KdsSeccionPermissionError) as exc_info:
            KdsSeccionService.delete_seccion(user, seccion.id)

        assert exc_info.value.detail["errors"][0]["code"] == "KDSSEC_001"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestKdsSeccionServiceDeleteAll:
    """Pruebas para eliminar masivamente secciones."""

    def test_cuando_se_elimina_masivamente_entonces_no_quedan_secciones(self):
        """Cuando se elimina masivamente secciones, entonces no quedan registradas secciones."""
        user = _create_user_with_kds_permissions("delete_poskdsseccion")
        PosKdsSeccionFactory.create_batch(3)

        result = KdsSeccionService.delete_all_secciones(user)

        assert result["message"] == "Secciones eliminadas exitosamente"
        assert result["data"]["eliminados"] == 3
        assert result["data"]["no_eliminados"] == 0
        assert PosKdsSeccion.objects.count() == 0

    def test_cuando_se_elimina_masivamente_por_usuario_sin_permiso_entonces_genera_error_kdssec_001(
        self,
    ):
        """Cuando se elimina masivamente secciones por usuario que no tiene permiso, entonces genera error KDSSEC_001."""
        user = UserFactory()

        with pytest.raises(KdsSeccionPermissionError) as exc_info:
            KdsSeccionService.delete_all_secciones(user)

        assert exc_info.value.detail["errors"][0]["code"] == "KDSSEC_001"

    def test_cuando_se_elimina_masivamente_y_no_hay_secciones_entonces_retorna_cero(
        self,
    ):
        """Cuando se elimina masivamente secciones y no hay secciones, entonces retorna respuesta indicando cero secciones eliminadas."""
        user = _create_user_with_kds_permissions("delete_poskdsseccion")

        result = KdsSeccionService.delete_all_secciones(user)

        assert result["data"]["eliminados"] == 0
        assert result["data"]["no_eliminados"] == 0


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestKdsSeccionServiceList:
    """Pruebas para listar secciones."""

    def test_cuando_hay_secciones_entonces_retorna_lista(self):
        """Retornar lista de las secciones KDS."""
        user = _create_user_with_kds_permissions("view_poskdsseccion")
        seccion = PosKdsSeccionFactory()

        result = KdsSeccionService.list_secciones(user)

        assert result["message"] == "Secciones KDS"
        assert len(result["data"]) == 1
        assert result["data"][0]["descripcion"] == seccion.descripcion

    def test_cuando_no_hay_secciones_entonces_retorna_lista_vacia(self):
        """Si no hay secciones, retornar lista vacía."""
        user = _create_user_with_kds_permissions("view_poskdsseccion")

        result = KdsSeccionService.list_secciones(user)

        assert result["message"] == "Secciones KDS"
        assert result["data"] == []

    def test_cuando_bodega_default_no_coincide_con_tenant_filtra_por_bodega_resuelta(
        self,
    ):
        """Listado usa bodega tenant, no el PK crudo de users_user en default."""
        user = _create_user_with_kds_permissions("view_poskdsseccion")
        bodega = BodegaFactory()
        otra_bodega = BodegaFactory()
        seccion = PosKdsSeccionFactory(bodega=bodega)
        PosKdsSeccionFactory(bodega=otra_bodega)
        user.bodega = otra_bodega

        with patch(
            "ewoa.pos.services.kds_seccion_services.resolve_tenant_bodega_id_for_user",
            return_value=bodega.id,
        ):
            result = KdsSeccionService.list_secciones(user)

        assert len(result["data"]) == 1
        assert result["data"][0]["id"] == seccion.id


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestKdsSeccionServiceRetrieve:
    """Pruebas para ver sección por ID."""

    def test_cuando_seccion_existe_entonces_retorna_info(self):
        """Si existe la sección, retornar info."""
        user = _create_user_with_kds_permissions("view_poskdsseccion")
        seccion = PosKdsSeccionFactory()

        result = KdsSeccionService.get_seccion_by_id(user, seccion.id)

        assert result["message"] == "Info Sección KDS"
        assert result["data"]["id"] == seccion.id
        assert result["data"]["descripcion"] == seccion.descripcion

    def test_cuando_seccion_no_existe_entonces_genera_error_kdssec_003(self):
        """Si no existe la sección, retornar error KDSSEC_003."""
        user = _create_user_with_kds_permissions("view_poskdsseccion")

        with pytest.raises(KdsSeccionNotFoundError) as exc_info:
            KdsSeccionService.get_seccion_by_id(user, 99999)

        assert exc_info.value.detail["errors"][0]["code"] == "KDSSEC_003"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestGrupoDeleteConKdsSeccion:
    """Pruebas para eliminar grupo asociado a sección KDS."""

    def test_elimina_grupo_y_quita_asociacion_kds_sin_subgrupos_ni_productos(
        self,
    ):
        """Solo KDS no bloquea: se elimina la asociación y el grupo."""
        from ewoa.inventory.models.grupo import Grupo
        from ewoa.inventory.services.grupo_services import GrupoService

        user = UserFactory(is_superuser=True, is_staff=True)

        grupo = GrupoFactory(activo=True)
        seccion = PosKdsSeccionFactory()
        PosKdsGrupoSeccionFactory(seccion=seccion, grupo=grupo)

        result = GrupoService.delete_grupo(user, grupo.id)

        assert result["message"] == "Grupo eliminado exitosamente"
        assert not Grupo.objects.filter(id=grupo.id).exists()
        assert not PosKdsGrupoSeccion.objects.filter(grupo_id=grupo.id).exists()
