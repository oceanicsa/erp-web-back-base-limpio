"""
Pruebas unitarias para el servicio de tipos de impuesto de licor.

Este archivo contiene las pruebas unitarias para el CRUD de tipos de impuesto de licor,
según la especificación funcional: FUNCIONAL DOCUMENTO INVENTARIOS - IMPUESTO LICORES
"""

import pytest
from django.contrib.auth.models import Permission

from ewoa.inventory.errors.errores_tipo_impuesto_licor import (
    TipoImpuestoLicorDuplicateError,
    TipoImpuestoLicorInUseError,
    TipoImpuestoLicorNotFoundError,
    TipoImpuestoLicorPermissionError,
    TipoImpuestoLicorRequiredFieldError,
)
from ewoa.inventory.models.tasa_impuestos import DianTiposImpuestoLicorTipo
from ewoa.inventory.serializers.tasa_impuestos import (
    DianTiposImpuestoLicorTipoSerializer,
)
from ewoa.inventory.services.tipo_impuesto_licor_services import (
    TipoImpuestoLicorService,
)
from ewoa.inventory.tests.factories import (
    DianImpuestoLicorTarifaFactory,
    DianTiposImpuestoLicorTipoFactory,
    PapProductoFactory,
    ProductoFactory,
)
from ewoa.users.tests.factories import UserFactory


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestTipoImpuestoLicorServiceCreate:
    """Pruebas unitarias para crear tipo de impuesto de licor."""

    def _create_user_with_permissions(self):
        """Crear usuario con permisos necesarios."""
        user = UserFactory()
        permission = Permission.objects.get(codename="add_diantiposimpuestolicortipo")
        user.user_permissions.add(permission)
        user.save()
        return user

    def test_cuando_usuario_sin_permisos_intenta_crear_entonces_retorna_error_tilic_001(
        self,
    ):
        """Cuando usuario sin permisos intenta crear entonces retorna error: TILIC_001"""
        user = UserFactory()
        data = {"descripcion": "Tipo de impuesto licor test"}

        class MockSerializer:
            def __init__(self, data):
                self.initial_data = data
                self.is_valid_called = False

            def is_valid(self):
                self.is_valid_called = True
                return True

            def save(self):
                pass

        serializer = MockSerializer(data)

        with pytest.raises(TipoImpuestoLicorPermissionError) as exc_info:
            TipoImpuestoLicorService.create_tipo_impuesto_licor(user, serializer)

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_001"

    def test_cuando_se_envian_todos_los_datos_requeridos_entonces_se_crea_tipo_exitosamente(
        self,
    ):
        """Cuando se envían todos los datos requeridos entonces se crea tipo de impuesto de licor exitosamente"""
        user = self._create_user_with_permissions()
        data = {"descripcion": "Tipo de impuesto licor test"}

        serializer = DianTiposImpuestoLicorTipoSerializer(data=data)
        resultado = TipoImpuestoLicorService.create_tipo_impuesto_licor(
            user, serializer
        )

        assert resultado["message"] == "Tipo de impuesto de licor creado exitosamente"
        assert "data" in resultado
        assert resultado["data"]["descripcion"] == "Tipo de impuesto licor test"

        # Verificar que se creó en la base de datos
        tipo = DianTiposImpuestoLicorTipo.objects.filter(
            descripcion="Tipo de impuesto licor test"
        ).first()
        assert tipo is not None

    def test_cuando_se_envia_descripcion_ya_existente_entonces_retorna_error_tilic_002(
        self,
    ):
        """Cuando se envía descripción ya existente entonces retorna error de descripción existente: TILIC_002"""
        user = self._create_user_with_permissions()
        DianTiposImpuestoLicorTipoFactory(descripcion="Tipo existente")

        data = {"descripcion": "Tipo existente"}

        serializer = DianTiposImpuestoLicorTipoSerializer(data=data)

        with pytest.raises(TipoImpuestoLicorDuplicateError) as exc_info:
            TipoImpuestoLicorService.create_tipo_impuesto_licor(user, serializer)

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_002"
        assert "existente" in exc_info.value.detail["errors"][0]["message"].lower()

    def test_cuando_faltan_datos_requeridos_entonces_retorna_error_tilic_004(self):
        """Cuando faltan datos requeridos entonces retorna error: TILIC_004"""
        user = self._create_user_with_permissions()
        data = {}

        serializer = DianTiposImpuestoLicorTipoSerializer(data=data)

        with pytest.raises(TipoImpuestoLicorRequiredFieldError) as exc_info:
            TipoImpuestoLicorService.create_tipo_impuesto_licor(user, serializer)

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_004"

    def test_cuando_se_recibe_descripcion_mas_larga_del_ancho_maximo_entonces_trunca_descripcion(
        self,
    ):
        """Cuando se recibe una descripción más larga del ancho máximo de la descripción, entonces trunca la descripción al ancho máximo"""
        user = self._create_user_with_permissions()
        # Crear descripción de más de 250 caracteres
        descripcion_larga = "A" * 300
        data = {"descripcion": descripcion_larga}

        serializer = DianTiposImpuestoLicorTipoSerializer(data=data)
        resultado = TipoImpuestoLicorService.create_tipo_impuesto_licor(
            user, serializer
        )

        assert resultado["message"] == "Tipo de impuesto de licor creado exitosamente"
        # Verificar que se truncó a 250 caracteres
        assert len(resultado["data"]["descripcion"]) == 250

    def test_cuando_se_intenta_crear_con_descripcion_vacia_entonces_genera_error_tilic_004(
        self,
    ):
        """Cuando se intenta crear un tipo de impuesto con descripción vacía, entonces se genera error: TILIC_004"""
        user = self._create_user_with_permissions()
        data = {"descripcion": ""}

        serializer = DianTiposImpuestoLicorTipoSerializer(data=data)

        with pytest.raises(TipoImpuestoLicorRequiredFieldError) as exc_info:
            TipoImpuestoLicorService.create_tipo_impuesto_licor(user, serializer)

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_004"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestTipoImpuestoLicorServiceUpdate:
    """Pruebas unitarias para modificar tipo de impuesto de licor."""

    def _create_user_with_permissions(self):
        """Crear usuario con permisos necesarios."""
        user = UserFactory()
        permission = Permission.objects.get(
            codename="change_diantiposimpuestolicortipo"
        )
        user.user_permissions.add(permission)
        user.save()
        return user

    def test_cuando_usuario_sin_permisos_intenta_modificar_entonces_retorna_error_tilic_001(
        self,
    ):
        """Cuando usuario sin permisos intenta modificar entonces retorna error: TILIC_001"""
        user = UserFactory()
        tipo = DianTiposImpuestoLicorTipoFactory()
        data = {"descripcion": "Nueva descripción"}

        serializer = DianTiposImpuestoLicorTipoSerializer(instance=tipo, data=data)

        with pytest.raises(TipoImpuestoLicorPermissionError) as exc_info:
            TipoImpuestoLicorService.update_tipo_impuesto_licor(
                user, tipo.id, serializer
            )

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_001"

    def test_cuando_se_modifican_datos_validos_entonces_se_actualiza_tipo_exitosamente(
        self,
    ):
        """Cuando se modifican datos válidos entonces se actualiza el tipo de impuesto de licor exitosamente"""
        user = self._create_user_with_permissions()
        tipo = DianTiposImpuestoLicorTipoFactory(descripcion="Descripción original")
        data = {"descripcion": "Nueva descripción"}

        serializer = DianTiposImpuestoLicorTipoSerializer(instance=tipo, data=data)
        resultado = TipoImpuestoLicorService.update_tipo_impuesto_licor(
            user, tipo.id, serializer
        )

        assert (
            resultado["message"] == "Tipo de impuesto de licor modificado exitosamente"
        )
        assert resultado["data"]["descripcion"] == "Nueva descripción"

        # Verificar que se actualizó en la base de datos
        tipo.refresh_from_db()
        assert tipo.descripcion == "Nueva descripción"

    def test_cuando_el_id_no_existe_entonces_retorna_error_tilic_003(self):
        """Cuando el ID no existe entonces retorna error: TILIC_003"""
        user = self._create_user_with_permissions()
        tipo_id_inexistente = 99999
        data = {"descripcion": "Nueva descripción"}

        tipo = DianTiposImpuestoLicorTipoFactory()
        serializer = DianTiposImpuestoLicorTipoSerializer(instance=tipo, data=data)

        with pytest.raises(TipoImpuestoLicorNotFoundError) as exc_info:
            TipoImpuestoLicorService.update_tipo_impuesto_licor(
                user, tipo_id_inexistente, serializer
            )

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_003"

    def test_cuando_se_modifica_descripcion_a_una_ya_existente_entonces_retorna_error_tilic_002(
        self,
    ):
        """Cuando se modificar descripción a una ya existente entonces retorna error de descripción existente: TILIC_002"""
        user = self._create_user_with_permissions()
        tipo1 = DianTiposImpuestoLicorTipoFactory(descripcion="Tipo 1")
        DianTiposImpuestoLicorTipoFactory(descripcion="Tipo 2")

        data = {"descripcion": "Tipo 2"}

        serializer = DianTiposImpuestoLicorTipoSerializer(instance=tipo1, data=data)

        with pytest.raises(TipoImpuestoLicorDuplicateError) as exc_info:
            TipoImpuestoLicorService.update_tipo_impuesto_licor(
                user, tipo1.id, serializer
            )

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_002"

    def test_cuando_se_recibe_descripcion_mas_larga_del_ancho_maximo_entonces_trunca_descripcion(
        self,
    ):
        """Cuando se recibe una descripción más larga del ancho máximo de la descripción, entonces trunca la descripción al ancho máximo"""
        user = self._create_user_with_permissions()
        tipo = DianTiposImpuestoLicorTipoFactory()
        descripcion_larga = "A" * 300
        data = {"descripcion": descripcion_larga}

        serializer = DianTiposImpuestoLicorTipoSerializer(instance=tipo, data=data)
        resultado = TipoImpuestoLicorService.update_tipo_impuesto_licor(
            user, tipo.id, serializer
        )

        assert (
            resultado["message"] == "Tipo de impuesto de licor modificado exitosamente"
        )
        assert len(resultado["data"]["descripcion"]) == 250

    def test_cuando_se_intenta_modificar_con_descripcion_vacia_entonces_genera_error_tilic_004(
        self,
    ):
        """Cuando se intenta modificar un tipo de impuesto con descripción vacía, entonces se genera error: TILIC_004"""
        user = self._create_user_with_permissions()
        tipo = DianTiposImpuestoLicorTipoFactory()
        data = {"descripcion": ""}

        serializer = DianTiposImpuestoLicorTipoSerializer(instance=tipo, data=data)

        with pytest.raises(TipoImpuestoLicorRequiredFieldError) as exc_info:
            TipoImpuestoLicorService.update_tipo_impuesto_licor(
                user, tipo.id, serializer
            )

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_004"

    def test_cuando_se_modifica_con_la_misma_descripcion_entonces_el_tipo_queda_con_la_misma_descripcion(
        self,
    ):
        """Cuando se modifica con la misma descripción entonces el tipo de impuesto queda con la misma descripción"""
        user = self._create_user_with_permissions()
        tipo = DianTiposImpuestoLicorTipoFactory(descripcion="Descripción original")
        data = {"descripcion": "Descripción original"}

        serializer = DianTiposImpuestoLicorTipoSerializer(instance=tipo, data=data)
        resultado = TipoImpuestoLicorService.update_tipo_impuesto_licor(
            user, tipo.id, serializer
        )

        assert (
            resultado["message"] == "Tipo de impuesto de licor modificado exitosamente"
        )
        assert resultado["data"]["descripcion"] == "Descripción original"

        tipo.refresh_from_db()
        assert tipo.descripcion == "Descripción original"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestTipoImpuestoLicorServiceDelete:
    """Pruebas unitarias para eliminar tipo de impuesto de licor."""

    def _create_user_with_permissions(self):
        """Crear usuario con permisos necesarios."""
        user = UserFactory()
        permission = Permission.objects.get(
            codename="delete_diantiposimpuestolicortipo"
        )
        user.user_permissions.add(permission)
        user.save()
        return user

    def test_cuando_usuario_sin_permisos_intenta_eliminar_entonces_retorna_error_tilic_001(
        self,
    ):
        """Cuando usuario sin permisos intenta eliminar entonces retorna error: TILIC_001"""
        user = UserFactory()
        tipo = DianTiposImpuestoLicorTipoFactory()

        with pytest.raises(TipoImpuestoLicorPermissionError) as exc_info:
            TipoImpuestoLicorService.delete_tipo_impuesto_licor(user, tipo.id)

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_001"

    def test_cuando_el_id_existe_entonces_se_elimina_el_tipo_exitosamente(self):
        """Cuando el ID existe entonces se elimina el tipo de impuesto exitosamente"""
        user = self._create_user_with_permissions()
        tipo = DianTiposImpuestoLicorTipoFactory(descripcion="Tipo a eliminar")
        tipo_id = tipo.id
        descripcion = tipo.descripcion

        resultado = TipoImpuestoLicorService.delete_tipo_impuesto_licor(user, tipo_id)

        assert (
            resultado["message"] == "Tipo de impuesto de licor eliminado exitosamente"
        )
        assert resultado["data"]["id"] == tipo_id
        assert resultado["data"]["descripcion"] == descripcion

        # Verificar que se eliminó de la base de datos
        assert not DianTiposImpuestoLicorTipo.objects.filter(id=tipo_id).exists()

    def test_cuando_el_id_no_existe_entonces_retorna_error_tilic_003(self):
        """Cuando el ID no existe entonces retorna error: TILIC_003"""
        user = self._create_user_with_permissions()
        tipo_id_inexistente = 99999

        with pytest.raises(TipoImpuestoLicorNotFoundError) as exc_info:
            TipoImpuestoLicorService.delete_tipo_impuesto_licor(
                user, tipo_id_inexistente
            )

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_003"

    def test_cuando_se_elimina_tipo_asociado_a_producto_entonces_genera_error_tilic_005(
        self,
    ):
        """Cuando se elimina un tipo de impuesto asociado a un producto entonces genera error: TILIC_005"""
        user = self._create_user_with_permissions()
        tipo = DianTiposImpuestoLicorTipoFactory()
        ProductoFactory(tipo_impuesto_licor=tipo)

        with pytest.raises(TipoImpuestoLicorInUseError) as exc_info:
            TipoImpuestoLicorService.delete_tipo_impuesto_licor(user, tipo.id)

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_005"

    def test_cuando_se_elimina_tipo_asociado_a_pap_producto_entonces_genera_error_tilic_005(
        self,
    ):
        """Cuando se elimina un tipo de impuesto asociado a un producto en papelera entonces genera error: TILIC_005"""
        user = self._create_user_with_permissions()
        tipo = DianTiposImpuestoLicorTipoFactory()
        PapProductoFactory(tipo_impuesto_licor=tipo)

        with pytest.raises(TipoImpuestoLicorInUseError) as exc_info:
            TipoImpuestoLicorService.delete_tipo_impuesto_licor(user, tipo.id)

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_005"

    def test_cuando_se_elimina_tipo_asociado_a_tarifa_entonces_genera_error_tilic_005(
        self,
    ):
        """Cuando se elimina un tipo de impuesto asociado a una tarifa entonces genera error: TILIC_005"""
        user = self._create_user_with_permissions()
        tipo = DianTiposImpuestoLicorTipoFactory()
        DianImpuestoLicorTarifaFactory(impuesto_licor_tipo=tipo)

        with pytest.raises(TipoImpuestoLicorInUseError) as exc_info:
            TipoImpuestoLicorService.delete_tipo_impuesto_licor(user, tipo.id)

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_005"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestTipoImpuestoLicorServiceList:
    """Pruebas unitarias para listar tipos de impuesto de licor."""

    def _create_user_with_permissions(self):
        """Crear usuario con permisos necesarios."""
        user = UserFactory()
        permission = Permission.objects.get(codename="view_diantiposimpuestolicortipo")
        user.user_permissions.add(permission)
        user.save()
        return user

    def test_cuando_usuario_sin_permisos_accede_entonces_retorna_error_tilic_001(self):
        """Cuando usuario sin permisos accede entonces retorna error: TILIC_001"""
        user = UserFactory()
        tipo = DianTiposImpuestoLicorTipoFactory()

        with pytest.raises(TipoImpuestoLicorPermissionError) as exc_info:
            TipoImpuestoLicorService.get_tipo_impuesto_licor_by_id(user, tipo.id)

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_001"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestTipoImpuestoLicorServiceRetrieve:
    """Pruebas unitarias para ver tipo de impuesto de licor."""

    def _create_user_with_permissions(self):
        """Crear usuario con permisos necesarios."""
        user = UserFactory()
        permission = Permission.objects.get(codename="view_diantiposimpuestolicortipo")
        user.user_permissions.add(permission)
        user.save()
        return user

    def test_cuando_usuario_sin_permisos_accede_entonces_retorna_error_tilic_001(self):
        """Cuando usuario sin permisos accede entonces retorna error: TILIC_001"""
        user = UserFactory()
        tipo = DianTiposImpuestoLicorTipoFactory()

        with pytest.raises(TipoImpuestoLicorPermissionError) as exc_info:
            TipoImpuestoLicorService.get_tipo_impuesto_licor_by_id(user, tipo.id)

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_001"

    def test_cuando_el_id_existe_entonces_retorna_los_datos_del_tipo(self):
        """Cuando el ID existe entonces retorna los datos del tipo de impuesto"""
        user = self._create_user_with_permissions()
        tipo = DianTiposImpuestoLicorTipoFactory(descripcion="Tipo test")

        resultado = TipoImpuestoLicorService.get_tipo_impuesto_licor_by_id(
            user, tipo.id
        )

        assert resultado.id == tipo.id
        assert resultado.descripcion == "Tipo test"

    def test_cuando_el_id_no_existe_entonces_retorna_error_tilic_003(self):
        """Cuando el ID no existe entonces retorna error: TILIC_003"""
        user = self._create_user_with_permissions()
        tipo_id_inexistente = 99999

        with pytest.raises(TipoImpuestoLicorNotFoundError) as exc_info:
            TipoImpuestoLicorService.get_tipo_impuesto_licor_by_id(
                user, tipo_id_inexistente
            )

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_003"
