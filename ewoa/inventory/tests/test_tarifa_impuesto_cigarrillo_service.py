"""
Pruebas unitarias para el servicio de tarifas de impuesto de cigarrillo.

Este archivo contiene las pruebas unitarias para el CRUD de tarifas de impuesto de cigarrillo,
según la especificación funcional: FUNCIONAL DOCUMENTO INVENTARIOS - IMPUESTO LICORES
"""

from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission

from ewoa.inventory.errors.errores_tarifa_impuesto_cigarrillo import (
    TarifaImpuestoCigarrilloDuplicateError,
    TarifaImpuestoCigarrilloInvalidDataError,
    TarifaImpuestoCigarrilloNotFoundError,
    TarifaImpuestoCigarrilloPermissionError,
    TarifaImpuestoCigarrilloRequiredFieldError,
)
from ewoa.inventory.models.tasa_impuestos import DianImpuestoCigarrilloTarifa
from ewoa.inventory.serializers.tasa_impuestos import (
    DianImpuestoCigarrilloTarifaSerializer,
)
from ewoa.inventory.services.tarifa_impuesto_cigarrillo_services import (
    TarifaImpuestoCigarrilloService,
)
from ewoa.inventory.tests.factories import DianImpuestoCigarrilloTarifaFactory
from ewoa.users.tests.factories import UserFactory


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestTarifaImpuestoCigarrilloServiceCreate:
    """Pruebas unitarias para crear tarifa de impuesto de cigarrillo."""

    def _create_user_with_permissions(self):
        """Crear usuario con permisos necesarios."""
        user = UserFactory()
        permission = Permission.objects.get(codename="add_dianimpuestocigarrillotarifa")
        user.user_permissions.add(permission)
        user.save()
        return user

    def test_cuando_usuario_sin_permisos_intenta_crear_entonces_retorna_error_ticig_001(
        self,
    ):
        """Cuando usuario sin permisos intenta crear entonces retorna error: TICIG_001"""
        user = UserFactory()
        data = {"anio": 2025, "tarifa": "446.00"}

        serializer = DianImpuestoCigarrilloTarifaSerializer(data=data)

        with pytest.raises(TarifaImpuestoCigarrilloPermissionError) as exc_info:
            TarifaImpuestoCigarrilloService.create_tarifa_impuesto_cigarrillo(
                user, serializer
            )

        assert exc_info.value.detail["errors"][0]["code"] == "TICIG_001"

    def test_cuando_se_envian_todos_los_datos_requeridos_entonces_se_crea_tarifa_exitosamente(
        self,
    ):
        """Cuando se envían todos los datos requeridos entonces se crea la tarifa de impuesto de cigarrillo exitosamente"""
        user = self._create_user_with_permissions()
        data = {"anio": 2095, "tarifa": "446.00"}

        serializer = DianImpuestoCigarrilloTarifaSerializer(data=data)
        resultado = TarifaImpuestoCigarrilloService.create_tarifa_impuesto_cigarrillo(
            user, serializer
        )

        assert (
            resultado["message"] == "Tarifa de impuesto cigarrillo creada exitosamente"
        )
        assert "data" in resultado
        assert resultado["data"]["anio"] == 2095
        assert Decimal(str(resultado["data"]["tarifa"])) == Decimal("446.00")

        # Verificar que se creó en la base de datos
        tarifa = DianImpuestoCigarrilloTarifa.objects.filter(anio=2095).first()
        assert tarifa is not None

    def test_cuando_se_envia_anio_ya_existente_entonces_retorna_error_ticig_002(self):
        """Cuando se envía un año ya existente entonces retorna error: TICIG_002"""
        user = self._create_user_with_permissions()
        DianImpuestoCigarrilloTarifaFactory(anio=2025, tarifa=Decimal("446.00"))

        data = {"anio": 2025, "tarifa": "500.00"}

        serializer = DianImpuestoCigarrilloTarifaSerializer(data=data)

        with pytest.raises(TarifaImpuestoCigarrilloDuplicateError) as exc_info:
            TarifaImpuestoCigarrilloService.create_tarifa_impuesto_cigarrillo(
                user, serializer
            )

        assert exc_info.value.detail["errors"][0]["code"] == "TICIG_002"
        assert "existente" in exc_info.value.detail["errors"][0]["message"].lower()

    def test_cuando_faltan_datos_requeridos_entonces_retorna_error_ticig_004(self):
        """Cuando faltan datos requeridos entonces retorna error: TICIG_004"""
        user = self._create_user_with_permissions()
        data = {}

        serializer = DianImpuestoCigarrilloTarifaSerializer(data=data)

        with pytest.raises(TarifaImpuestoCigarrilloRequiredFieldError) as exc_info:
            TarifaImpuestoCigarrilloService.create_tarifa_impuesto_cigarrillo(
                user, serializer
            )

        assert exc_info.value.detail["errors"][0]["code"] == "TICIG_004"

    def test_cuando_se_intenta_crear_con_anio_no_valido_entonces_genera_error_ticig_006(
        self,
    ):
        """Cuando se intenta crear una tarifa con año no válido, entonces se genera error: TICIG_006"""
        user = self._create_user_with_permissions()
        data = {"anio": 2020, "tarifa": "446.00"}

        serializer = DianImpuestoCigarrilloTarifaSerializer(data=data)

        with pytest.raises(TarifaImpuestoCigarrilloInvalidDataError) as exc_info:
            TarifaImpuestoCigarrilloService.create_tarifa_impuesto_cigarrillo(
                user, serializer
            )

        assert exc_info.value.detail["errors"][0]["code"] == "TICIG_006"

    def test_cuando_se_intenta_crear_con_tarifa_no_valida_entonces_genera_error_ticig_006(
        self,
    ):
        """Cuando se intenta crear una tarifa con un valor de tarifa no válida, entonces se genera error: TICIG_006"""
        user = self._create_user_with_permissions()
        data = {"anio": 2025, "tarifa": "-100.00"}

        serializer = DianImpuestoCigarrilloTarifaSerializer(data=data)

        with pytest.raises(TarifaImpuestoCigarrilloInvalidDataError) as exc_info:
            TarifaImpuestoCigarrilloService.create_tarifa_impuesto_cigarrillo(
                user, serializer
            )

        assert exc_info.value.detail["errors"][0]["code"] == "TICIG_006"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestTarifaImpuestoCigarrilloServiceUpdate:
    """Pruebas unitarias para modificar tarifa de impuesto de cigarrillo."""

    def _create_user_with_permissions(self):
        """Crear usuario con permisos necesarios."""
        user = UserFactory()
        permission = Permission.objects.get(
            codename="change_dianimpuestocigarrillotarifa"
        )
        user.user_permissions.add(permission)
        user.save()
        return user

    def test_cuando_usuario_sin_permisos_intenta_modificar_entonces_retorna_error_ticig_001(
        self,
    ):
        """Cuando usuario sin permisos intenta modificar entonces retorna error: TICIG_001"""
        user = UserFactory()
        tarifa = DianImpuestoCigarrilloTarifaFactory()
        data = {"tarifa": "5000.00"}

        serializer = DianImpuestoCigarrilloTarifaSerializer(
            instance=tarifa, data=data, partial=True
        )

        with pytest.raises(TarifaImpuestoCigarrilloPermissionError) as exc_info:
            TarifaImpuestoCigarrilloService.update_tarifa_impuesto_cigarrillo(
                user, tarifa.id, serializer
            )

        assert exc_info.value.detail["errors"][0]["code"] == "TICIG_001"

    def test_cuando_se_modifican_con_datos_validos_entonces_se_actualiza_tarifa_exitosamente(
        self,
    ):
        """Cuando se modifican con datos válidos entonces se actualiza la tarifa de impuesto de cigarrillo exitosamente"""
        user = self._create_user_with_permissions()
        tarifa = DianImpuestoCigarrilloTarifaFactory(tarifa=Decimal("446.00"))
        data = {"tarifa": "500.00"}

        serializer = DianImpuestoCigarrilloTarifaSerializer(
            instance=tarifa, data=data, partial=True
        )
        resultado = TarifaImpuestoCigarrilloService.update_tarifa_impuesto_cigarrillo(
            user, tarifa.id, serializer
        )

        assert (
            resultado["message"]
            == "Tarifa de impuesto cigarrillo modificada exitosamente"
        )
        assert Decimal(str(resultado["data"]["tarifa"])) == Decimal("500.00")

        # Verificar que se actualizó en la base de datos
        tarifa.refresh_from_db()
        assert tarifa.tarifa == Decimal("500.00")

    def test_cuando_el_id_no_existe_entonces_retorna_error_ticig_003(self):
        """Cuando el ID no existe entonces retorna error: TICIG_003"""
        user = self._create_user_with_permissions()
        tarifa_id_inexistente = 99999
        tarifa = DianImpuestoCigarrilloTarifaFactory()
        data = {"tarifa": "5000.00"}

        serializer = DianImpuestoCigarrilloTarifaSerializer(
            instance=tarifa, data=data, partial=True
        )

        with pytest.raises(TarifaImpuestoCigarrilloNotFoundError) as exc_info:
            TarifaImpuestoCigarrilloService.update_tarifa_impuesto_cigarrillo(
                user, tarifa_id_inexistente, serializer
            )

        assert exc_info.value.detail["errors"][0]["code"] == "TICIG_003"

    def test_cuando_se_recibe_tarifa_no_valida_entonces_retorna_error_ticig_006(self):
        """Cuando se recibe una tarifa no válida, entonces retorna error TICIG_006 - Tarifa no válida"""
        user = self._create_user_with_permissions()
        tarifa = DianImpuestoCigarrilloTarifaFactory()
        data = {"tarifa": "-100.00"}

        serializer = DianImpuestoCigarrilloTarifaSerializer(
            instance=tarifa, data=data, partial=True
        )

        with pytest.raises(TarifaImpuestoCigarrilloInvalidDataError) as exc_info:
            TarifaImpuestoCigarrilloService.update_tarifa_impuesto_cigarrillo(
                user, tarifa.id, serializer
            )

        assert exc_info.value.detail["errors"][0]["code"] == "TICIG_006"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestTarifaImpuestoCigarrilloServiceDelete:
    """Pruebas unitarias para eliminar tarifa de impuesto de cigarrillo."""

    def _create_user_with_permissions(self):
        """Crear usuario con permisos necesarios."""
        user = UserFactory()
        permission = Permission.objects.get(
            codename="delete_dianimpuestocigarrillotarifa"
        )
        user.user_permissions.add(permission)
        user.save()
        return user

    def test_cuando_usuario_sin_permisos_intenta_eliminar_entonces_retorna_error_ticig_001(
        self,
    ):
        """Cuando usuario sin permisos intenta eliminar entonces retorna error: TICIG_001"""
        user = UserFactory()
        tarifa = DianImpuestoCigarrilloTarifaFactory()

        with pytest.raises(TarifaImpuestoCigarrilloPermissionError) as exc_info:
            TarifaImpuestoCigarrilloService.delete_tarifa_impuesto_cigarrillo(
                user, tarifa.id
            )

        assert exc_info.value.detail["errors"][0]["code"] == "TICIG_001"

    def test_cuando_el_id_existe_entonces_se_elimina_la_tarifa_exitosamente(self):
        """Cuando el ID existe entonces se elimina la tarifa de impuesto exitosamente"""
        user = self._create_user_with_permissions()
        tarifa = DianImpuestoCigarrilloTarifaFactory()
        tarifa_id = tarifa.id
        anio = tarifa.anio
        tarifa_valor = tarifa.tarifa

        resultado = TarifaImpuestoCigarrilloService.delete_tarifa_impuesto_cigarrillo(
            user, tarifa_id
        )

        assert (
            resultado["message"]
            == "Tarifa de impuesto cigarrillo eliminada exitosamente"
        )
        assert resultado["data"]["id"] == tarifa_id
        assert resultado["data"]["anio"] == anio
        assert Decimal(str(resultado["data"]["tarifa"])) == tarifa_valor

        # Verificar que se eliminó de la base de datos
        assert not DianImpuestoCigarrilloTarifa.objects.filter(id=tarifa_id).exists()

    def test_cuando_el_id_no_existe_entonces_retorna_error_ticig_003(self):
        """Cuando el ID no existe entonces retorna error: TICIG_003"""
        user = self._create_user_with_permissions()
        tarifa_id_inexistente = 99999

        with pytest.raises(TarifaImpuestoCigarrilloNotFoundError) as exc_info:
            TarifaImpuestoCigarrilloService.delete_tarifa_impuesto_cigarrillo(
                user, tarifa_id_inexistente
            )

        assert exc_info.value.detail["errors"][0]["code"] == "TICIG_003"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestTarifaImpuestoCigarrilloServiceRetrieve:
    """Pruebas unitarias para ver tarifa de impuesto de cigarrillo."""

    def _create_user_with_permissions(self):
        """Crear usuario con permisos necesarios."""
        user = UserFactory()
        permission = Permission.objects.get(
            codename="view_dianimpuestocigarrillotarifa"
        )
        user.user_permissions.add(permission)
        user.save()
        return user

    def test_cuando_usuario_sin_permisos_accede_entonces_retorna_error_ticig_001(self):
        """Cuando usuario sin permisos accede entonces retorna error: TICIG_001"""
        user = UserFactory()
        tarifa = DianImpuestoCigarrilloTarifaFactory()

        with pytest.raises(TarifaImpuestoCigarrilloPermissionError) as exc_info:
            TarifaImpuestoCigarrilloService.get_tarifa_impuesto_cigarrillo_by_id(
                user, tarifa.id
            )

        assert exc_info.value.detail["errors"][0]["code"] == "TICIG_001"

    def test_cuando_el_id_existe_entonces_retorna_los_datos_de_la_tarifa(self):
        """Cuando el ID existe entonces retorna los datos de la tarifa de impuesto cigarrillo"""
        user = self._create_user_with_permissions()
        tarifa = DianImpuestoCigarrilloTarifaFactory(
            anio=2025, tarifa=Decimal("446.00")
        )

        resultado = (
            TarifaImpuestoCigarrilloService.get_tarifa_impuesto_cigarrillo_by_id(
                user, tarifa.id
            )
        )

        assert resultado.id == tarifa.id
        assert resultado.anio == 2025
        assert resultado.tarifa == Decimal("446.00")

    def test_cuando_el_id_no_existe_entonces_retorna_error_ticig_003(self):
        """Cuando el ID no existe entonces retorna error: TICIG_003"""
        user = self._create_user_with_permissions()
        tarifa_id_inexistente = 99999

        with pytest.raises(TarifaImpuestoCigarrilloNotFoundError) as exc_info:
            TarifaImpuestoCigarrilloService.get_tarifa_impuesto_cigarrillo_by_id(
                user, tarifa_id_inexistente
            )

        assert exc_info.value.detail["errors"][0]["code"] == "TICIG_003"
