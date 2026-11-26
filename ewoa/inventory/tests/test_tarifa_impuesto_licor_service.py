"""
Pruebas unitarias para el servicio de tarifas de impuesto de licor.

Este archivo contiene las pruebas unitarias para el CRUD de tarifas de impuesto de licor,
según la especificación funcional: FUNCIONAL DOCUMENTO INVENTARIOS - IMPUESTO LICORES
"""

from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission

from ewoa.inventory.errors.errores_tipo_impuesto_licor import (
    TipoImpuestoLicorDuplicateError,
    TipoImpuestoLicorInvalidDataError,
    TipoImpuestoLicorNotFoundError,
    TipoImpuestoLicorPermissionError,
    TipoImpuestoLicorRequiredFieldError,
)
from ewoa.inventory.models.tasa_impuestos import DianImpuestoLicorTarifa
from ewoa.inventory.serializers.tasa_impuestos import DianImpuestoLicorTarifaSerializer
from ewoa.inventory.services.tarifa_impuesto_licor_services import (
    TarifaImpuestoLicorService,
)
from ewoa.inventory.tests.factories import (
    DianImpuestoLicorTarifaFactory,
    DianTiposImpuestoLicorTipoFactory,
)
from ewoa.users.tests.factories import UserFactory


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestTarifaImpuestoLicorServiceCreate:
    """Pruebas unitarias para crear tarifa de impuesto de licor."""

    def _create_user_with_permissions(self):
        """Crear usuario con permisos necesarios."""
        user = UserFactory()
        permission = Permission.objects.get(codename="add_dianimpuestolicortarifa")
        user.user_permissions.add(permission)
        user.save()
        return user

    def test_cuando_usuario_sin_permisos_intenta_crear_entonces_retorna_error_tilic_001(
        self,
    ):
        """Cuando usuario sin permisos intenta crear entonces retorna error: TILIC_001"""
        user = UserFactory()
        tipo = DianTiposImpuestoLicorTipoFactory()
        data = {"anio": 2025, "impuesto_licor_tipo": tipo.id, "tarifa": "342.00"}

        serializer = DianImpuestoLicorTarifaSerializer(data=data)

        with pytest.raises(TipoImpuestoLicorPermissionError) as exc_info:
            TarifaImpuestoLicorService.create_tarifa_impuesto_licor(user, serializer)

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_001"

    def test_cuando_se_envian_todos_los_datos_requeridos_entonces_se_crea_tarifa_exitosamente(
        self,
    ):
        """Cuando se envían todos los datos requeridos entonces se crea la tarifa de impuesto de licor exitosamente"""
        user = self._create_user_with_permissions()
        tipo = DianTiposImpuestoLicorTipoFactory()
        data = {"anio": 2025, "impuesto_licor_tipo": tipo.id, "tarifa": "342.00"}

        serializer = DianImpuestoLicorTarifaSerializer(data=data)
        resultado = TarifaImpuestoLicorService.create_tarifa_impuesto_licor(
            user, serializer
        )

        assert resultado["message"] == "Tarifa de impuesto de licor creada exitosamente"
        assert "data" in resultado
        assert resultado["data"]["anio"] == 2025
        assert Decimal(str(resultado["data"]["tarifa"])) == Decimal("342.00")

        # Verificar que se creó en la base de datos
        tarifa = DianImpuestoLicorTarifa.objects.filter(
            anio=2025, impuesto_licor_tipo=tipo
        ).first()
        assert tarifa is not None

    def test_cuando_se_envia_anio_y_tipo_ya_existente_entonces_retorna_error_tilic_002(
        self,
    ):
        """Cuando se envía un año y tipo de impuesto ya existente entonces retorna error: TILIC_002"""
        user = self._create_user_with_permissions()
        tipo = DianTiposImpuestoLicorTipoFactory()
        DianImpuestoLicorTarifaFactory(
            anio=2025, impuesto_licor_tipo=tipo, tarifa=Decimal("342.00")
        )

        data = {"anio": 2025, "impuesto_licor_tipo": tipo.id, "tarifa": "360.00"}

        serializer = DianImpuestoLicorTarifaSerializer(data=data)

        with pytest.raises(TipoImpuestoLicorDuplicateError) as exc_info:
            TarifaImpuestoLicorService.create_tarifa_impuesto_licor(user, serializer)

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_002"
        assert "existente" in exc_info.value.detail["errors"][0]["message"].lower()

    def test_cuando_faltan_datos_requeridos_entonces_retorna_error_tilic_004(self):
        """Cuando faltan datos requeridos entonces retorna error: TILIC_004"""
        user = self._create_user_with_permissions()
        data = {}

        serializer = DianImpuestoLicorTarifaSerializer(data=data)

        with pytest.raises(TipoImpuestoLicorRequiredFieldError) as exc_info:
            TarifaImpuestoLicorService.create_tarifa_impuesto_licor(user, serializer)

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_004"

    def test_cuando_se_intenta_crear_con_anio_no_valido_entonces_genera_error_tilic_006(
        self,
    ):
        """Cuando se intenta crear una tarifa con año no válido, entonces se genera error: TILIC_006"""
        user = self._create_user_with_permissions()
        tipo = DianTiposImpuestoLicorTipoFactory()
        data = {"anio": 2020, "impuesto_licor_tipo": tipo.id, "tarifa": "342.00"}

        serializer = DianImpuestoLicorTarifaSerializer(data=data)

        with pytest.raises(TipoImpuestoLicorInvalidDataError) as exc_info:
            TarifaImpuestoLicorService.create_tarifa_impuesto_licor(user, serializer)

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_006"

    def test_cuando_se_intenta_crear_con_tarifa_no_valida_entonces_genera_error_tilic_006(
        self,
    ):
        """Cuando se intenta crear una tarifa con un valor de tarifa no válida, entonces se genera error: TILIC_006"""
        user = self._create_user_with_permissions()
        tipo = DianTiposImpuestoLicorTipoFactory()
        data = {"anio": 2025, "impuesto_licor_tipo": tipo.id, "tarifa": "-100.00"}

        serializer = DianImpuestoLicorTarifaSerializer(data=data)

        with pytest.raises(TipoImpuestoLicorInvalidDataError) as exc_info:
            TarifaImpuestoLicorService.create_tarifa_impuesto_licor(user, serializer)

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_006"

    def test_cuando_se_intenta_crear_con_tipo_no_existente_entonces_genera_error_tilic_003(
        self,
    ):
        """Cuando se intenta crear una tarifa con tipo de tarifa licor no existente, entonces se genera error: TILIC_003"""
        user = self._create_user_with_permissions()
        tipo_id_inexistente = 99999
        data = {
            "anio": 2025,
            "impuesto_licor_tipo": tipo_id_inexistente,
            "tarifa": "342.00",
        }

        serializer = DianImpuestoLicorTarifaSerializer(data=data)

        with pytest.raises(TipoImpuestoLicorNotFoundError) as exc_info:
            TarifaImpuestoLicorService.create_tarifa_impuesto_licor(user, serializer)

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_003"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestTarifaImpuestoLicorServiceUpdate:
    """Pruebas unitarias para modificar tarifa de impuesto de licor."""

    def _create_user_with_permissions(self):
        """Crear usuario con permisos necesarios."""
        user = UserFactory()
        permission = Permission.objects.get(codename="change_dianimpuestolicortarifa")
        user.user_permissions.add(permission)
        user.save()
        return user

    def test_cuando_usuario_sin_permisos_intenta_modificar_entonces_retorna_error_tilic_001(
        self,
    ):
        """Cuando usuario sin permisos intenta modificar entonces retorna error: TILIC_001"""
        user = UserFactory()
        tarifa = DianImpuestoLicorTarifaFactory()
        data = {"tarifa": "360.00"}

        serializer = DianImpuestoLicorTarifaSerializer(
            instance=tarifa, data=data, partial=True
        )

        with pytest.raises(TipoImpuestoLicorPermissionError) as exc_info:
            TarifaImpuestoLicorService.update_tarifa_impuesto_licor(
                user, tarifa.id, serializer
            )

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_001"

    def test_cuando_se_modifican_con_datos_validos_entonces_se_actualiza_tarifa_exitosamente(
        self,
    ):
        """Cuando se modifican con datos válidos entonces se actualiza la tarifa de impuesto de licor exitosamente"""
        user = self._create_user_with_permissions()
        tarifa = DianImpuestoLicorTarifaFactory(tarifa=Decimal("342.00"))
        data = {"tarifa": "360.00"}

        serializer = DianImpuestoLicorTarifaSerializer(
            instance=tarifa, data=data, partial=True
        )
        resultado = TarifaImpuestoLicorService.update_tarifa_impuesto_licor(
            user, tarifa.id, serializer
        )

        assert (
            resultado["message"]
            == "Tarifa de impuesto de licor modificada exitosamente"
        )
        assert Decimal(str(resultado["data"]["tarifa"])) == Decimal("360.00")

        # Verificar que se actualizó en la base de datos
        tarifa.refresh_from_db()
        assert tarifa.tarifa == Decimal("360.00")

    def test_cuando_el_id_no_existe_entonces_retorna_error_tilic_003(self):
        """Cuando el ID no existe entonces retorna error: TILIC_003"""
        user = self._create_user_with_permissions()
        tarifa_id_inexistente = 99999
        tarifa = DianImpuestoLicorTarifaFactory()
        data = {"tarifa": "360.00"}

        serializer = DianImpuestoLicorTarifaSerializer(
            instance=tarifa, data=data, partial=True
        )

        with pytest.raises(TipoImpuestoLicorNotFoundError) as exc_info:
            TarifaImpuestoLicorService.update_tarifa_impuesto_licor(
                user, tarifa_id_inexistente, serializer
            )

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_003"

    def test_cuando_se_recibe_tarifa_no_valida_entonces_retorna_error_tilic_006(self):
        """Cuando se recibe una tarifa no válida, entonces retorna error TILIC_006 - Tarifa no válida"""
        user = self._create_user_with_permissions()
        tarifa = DianImpuestoLicorTarifaFactory()
        data = {"tarifa": "-100.00"}

        serializer = DianImpuestoLicorTarifaSerializer(
            instance=tarifa, data=data, partial=True
        )

        with pytest.raises(TipoImpuestoLicorInvalidDataError) as exc_info:
            TarifaImpuestoLicorService.update_tarifa_impuesto_licor(
                user, tarifa.id, serializer
            )

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_006"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestTarifaImpuestoLicorServiceDelete:
    """Pruebas unitarias para eliminar tarifa de impuesto de licor."""

    def _create_user_with_permissions(self):
        """Crear usuario con permisos necesarios."""
        user = UserFactory()
        permission = Permission.objects.get(codename="delete_dianimpuestolicortarifa")
        user.user_permissions.add(permission)
        user.save()
        return user

    def test_cuando_usuario_sin_permisos_intenta_eliminar_entonces_retorna_error_tilic_001(
        self,
    ):
        """Cuando usuario sin permisos intenta eliminar entonces retorna error: TILIC_001"""
        user = UserFactory()
        tarifa = DianImpuestoLicorTarifaFactory()

        with pytest.raises(TipoImpuestoLicorPermissionError) as exc_info:
            TarifaImpuestoLicorService.delete_tarifa_impuesto_licor(user, tarifa.id)

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_001"

    def test_cuando_el_id_existe_entonces_se_elimina_la_tarifa_exitosamente(self):
        """Cuando el ID existe entonces se elimina la tarifa de impuesto exitosamente"""
        user = self._create_user_with_permissions()
        tarifa = DianImpuestoLicorTarifaFactory()
        tarifa_id = tarifa.id
        anio = tarifa.anio
        tipo_impuesto_id = tarifa.impuesto_licor_tipo_id
        tarifa_valor = tarifa.tarifa

        resultado = TarifaImpuestoLicorService.delete_tarifa_impuesto_licor(
            user, tarifa_id
        )

        assert (
            resultado["message"] == "Tarifa de impuesto de licor eliminada exitosamente"
        )
        assert resultado["data"]["id"] == tarifa_id
        assert resultado["data"]["anio"] == anio
        assert resultado["data"]["impuesto_licor_tipo"] == tipo_impuesto_id
        assert Decimal(str(resultado["data"]["tarifa"])) == tarifa_valor

        # Verificar que se eliminó de la base de datos
        assert not DianImpuestoLicorTarifa.objects.filter(id=tarifa_id).exists()

    def test_cuando_el_id_no_existe_entonces_retorna_error_tilic_003(self):
        """Cuando el ID no existe entonces retorna error: TILIC_003"""
        user = self._create_user_with_permissions()
        tarifa_id_inexistente = 99999

        with pytest.raises(TipoImpuestoLicorNotFoundError) as exc_info:
            TarifaImpuestoLicorService.delete_tarifa_impuesto_licor(
                user, tarifa_id_inexistente
            )

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_003"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestTarifaImpuestoLicorServiceRetrieve:
    """Pruebas unitarias para ver tarifa de impuesto de licor."""

    def _create_user_with_permissions(self):
        """Crear usuario con permisos necesarios."""
        user = UserFactory()
        permission = Permission.objects.get(codename="view_dianimpuestolicortarifa")
        user.user_permissions.add(permission)
        user.save()
        return user

    def test_cuando_usuario_sin_permisos_accede_entonces_retorna_error_tilic_001(self):
        """Cuando usuario sin permisos accede entonces retorna error: TILIC_001"""
        user = UserFactory()
        tarifa = DianImpuestoLicorTarifaFactory()

        with pytest.raises(TipoImpuestoLicorPermissionError) as exc_info:
            TarifaImpuestoLicorService.get_tarifa_impuesto_licor_by_id(user, tarifa.id)

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_001"

    def test_cuando_el_id_existe_entonces_retorna_los_datos_de_la_tarifa(self):
        """Cuando el ID existe entonces retorna los datos de la tarifa de impuesto cigarrillo"""
        user = self._create_user_with_permissions()
        tarifa = DianImpuestoLicorTarifaFactory(anio=2025, tarifa=Decimal("342.00"))

        resultado = TarifaImpuestoLicorService.get_tarifa_impuesto_licor_by_id(
            user, tarifa.id
        )

        assert resultado.id == tarifa.id
        assert resultado.anio == 2025
        assert resultado.tarifa == Decimal("342.00")

    def test_cuando_el_id_no_existe_entonces_retorna_error_tilic_003(self):
        """Cuando el ID no existe entonces retorna error: TILIC_003"""
        user = self._create_user_with_permissions()
        tarifa_id_inexistente = 99999

        with pytest.raises(TipoImpuestoLicorNotFoundError) as exc_info:
            TarifaImpuestoLicorService.get_tarifa_impuesto_licor_by_id(
                user, tarifa_id_inexistente
            )

        assert exc_info.value.detail["errors"][0]["code"] == "TILIC_003"
