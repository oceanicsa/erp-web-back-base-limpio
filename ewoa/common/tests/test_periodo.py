"""
Pruebas unitarias para el modelo Periodo.
"""

from unittest.mock import Mock

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError

from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.common.services.periodo_services import PeriodoService
from ewoa.common.tests.factories import PeriodoFactory

User = get_user_model()


@pytest.mark.django_db
class TestPeriodo:
    """Pruebas para el modelo Periodo."""

    def _create_test_object(self, **kwargs):
        """Crear un objeto de prueba con valores por defecto."""
        defaults = {
            "anio": 2024,
            "mes": 1,
            "estado": EstadoPeriodoChoices.ABIERTO,
        }
        defaults.update(kwargs)
        return PeriodoFactory(**defaults)

    def test_anio_required(self):
        """Prueba que año es requerido."""
        with pytest.raises(Exception):
            PeriodoFactory(anio=None)

    def test_anio_not_blank(self):
        """Prueba que año no puede estar en blanco."""
        with pytest.raises(Exception):
            PeriodoFactory(anio="")

    def test_anio_positive_integer(self):
        """Prueba que año debe ser un entero positivo."""
        periodo = self._create_test_object(anio=2024)
        assert isinstance(periodo.anio, int)
        assert periodo.anio > 0

    def test_anio_min_value_validation(self):
        """Prueba validación de valor mínimo para año."""
        with pytest.raises(ValidationError):
            periodo = PeriodoFactory.build(anio=1999)  # Menor a 2000
            periodo.full_clean()

    def test_anio_max_value_validation(self):
        """Prueba validación de valor máximo para año."""

        with pytest.raises(ValidationError):
            periodo = PeriodoFactory.build(anio=3001)  # Mayor a 3000
            periodo.full_clean()

    def test_mes_required(self):
        """Prueba que mes es requerido."""
        with pytest.raises(Exception):
            PeriodoFactory(mes=None)

    def test_mes_not_blank(self):
        """Prueba que mes no puede estar en blanco."""
        with pytest.raises(Exception):
            PeriodoFactory(mes="")

    def test_mes_positive_integer(self):
        """Prueba que mes debe ser un entero positivo."""
        periodo = self._create_test_object(mes=6)
        assert isinstance(periodo.mes, int)
        assert periodo.mes > 0

    def test_mes_min_value_validation(self):
        """Prueba validación de valor mínimo para mes."""
        from django.core.exceptions import ValidationError

        with pytest.raises(ValidationError):
            periodo = PeriodoFactory.build(mes=0)  # Menor a 1
            periodo.full_clean()

    def test_mes_max_value_validation(self):
        """Prueba validación de valor máximo para mes (permite 13 de cierre)."""
        from django.core.exceptions import ValidationError

        with pytest.raises(ValidationError):
            periodo = PeriodoFactory.build(mes=14)
            periodo.full_clean()

    def test_mes_13_cierre_contable_valido(self):
        """El mes 13 (cierre contable) es un valor válido en el modelo."""
        periodo = PeriodoFactory.build(mes=13)
        periodo.full_clean()

    def test_estado_default_value(self):
        """Prueba que estado tiene valor por defecto."""
        periodo = PeriodoFactory()
        assert periodo.estado == EstadoPeriodoChoices.ABIERTO

    def test_estado_choices_validation(self):
        """Prueba que estado debe ser una opción válida."""
        periodo = self._create_test_object(estado=EstadoPeriodoChoices.CERRADO)
        assert periodo.estado == EstadoPeriodoChoices.CERRADO

    def test_str_representation(self):
        """Prueba la representación string del modelo."""
        periodo = self._create_test_object(anio=2024, mes=3)
        expected_str = "2024 - 03"
        assert str(periodo) == expected_str

    def test_repr_representation(self):
        """Prueba la representación repr del modelo."""
        periodo = self._create_test_object(anio=2024, mes=3)
        expected_repr = f"Periodo(id={periodo.id}, anio=2024, mes=3)"
        assert repr(periodo) == expected_repr

    def test_display_name_property(self):
        """Prueba la propiedad display_name."""
        periodo = self._create_test_object(anio=2024, mes=12)
        expected_display = "2024 - 12"
        assert periodo.display_name == expected_display

    def test_unique_together_anio_mes(self):
        """Prueba que la combinación año-mes es única."""
        # Crear primer período
        periodo1 = self._create_test_object(anio=2024, mes=1)

        # Intentar crear segundo período con mismo año y mes
        with pytest.raises(Exception):
            PeriodoFactory(anio=2024, mes=1)

    def test_unique_together_different_combinations_allowed(self):
        """Prueba que diferentes combinaciones año-mes están permitidas."""
        periodo1 = self._create_test_object(anio=2024, mes=1)
        periodo2 = self._create_test_object(anio=2024, mes=2)
        periodo3 = self._create_test_object(anio=2025, mes=1)

        assert periodo1.anio == 2024 and periodo1.mes == 1
        assert periodo2.anio == 2024 and periodo2.mes == 2
        assert periodo3.anio == 2025 and periodo3.mes == 1

    def test_meta_ordering(self):
        """Prueba el ordenamiento por defecto (año/mes descendente)."""
        self._create_test_object(anio=2024, mes=3)
        self._create_test_object(anio=2024, mes=1)
        self._create_test_object(anio=2024, mes=2)

        periodos = list(Periodo.objects.all())
        assert len(periodos) >= 3
        assert Periodo._meta.ordering == ["-anio", "-mes"]
        assert periodos[0].anio >= periodos[1].anio
        if periodos[0].anio == periodos[1].anio:
            assert periodos[0].mes >= periodos[1].mes

    def test_meta_indexes(self):
        """Prueba que existe índice en año y mes."""
        # Verificar que el índice está definido en Meta
        indexes = Periodo._meta.indexes
        assert len(indexes) > 0

        # Verificar que existe índice en año y mes
        index_fields = [index.fields for index in indexes]
        assert ["anio", "mes"] in index_fields

    def test_db_table_name(self):
        """Prueba que el nombre de la tabla es correcto."""
        assert Periodo._meta.db_table == "ttp_periodo"

    def test_verbose_names(self):
        """Prueba que los nombres verbose están definidos."""
        assert Periodo._meta.verbose_name == "periodo"
        assert Periodo._meta.verbose_name_plural == "periodos"

    def test_app_label(self):
        """Prueba que el app_label es correcto."""
        assert Periodo._meta.app_label == "common"

    def test_mes_zero_padding_in_str(self):
        """Prueba que el mes se formatea con cero a la izquierda."""
        periodo = self._create_test_object(anio=2024, mes=1)
        expected_str = "2024 - 01"
        assert str(periodo) == expected_str

    def test_mes_double_digit_in_str(self):
        """Prueba que el mes de dos dígitos se muestra correctamente."""
        periodo = self._create_test_object(anio=2024, mes=12)
        expected_str = "2024 - 12"
        assert str(periodo) == expected_str

    def test_estado_periodo_choices_values(self):
        """Prueba que las opciones de estado tienen valores correctos."""
        assert EstadoPeriodoChoices.CERRADO == 0
        assert EstadoPeriodoChoices.ABIERTO == 1

    def test_periodo_with_different_estados(self):
        """Prueba crear períodos con diferentes estados."""
        periodo_activo = self._create_test_object(
            anio=2024, mes=2, estado=EstadoPeriodoChoices.ABIERTO
        )
        periodo_cerrado = self._create_test_object(
            anio=2024, mes=3, estado=EstadoPeriodoChoices.CERRADO
        )

        assert periodo_activo.estado == EstadoPeriodoChoices.ABIERTO
        assert periodo_cerrado.estado == EstadoPeriodoChoices.CERRADO

    def test_periodo_ordering_multiple_years(self):
        """Prueba ordenamiento con múltiples años."""
        periodo_2023_12 = self._create_test_object(anio=2023, mes=12)
        periodo_2024_1 = self._create_test_object(anio=2024, mes=1)
        periodo_2023_1 = self._create_test_object(anio=2023, mes=1)

        periodos = list(Periodo.objects.all())
        # Debería ordenarse por año primero, luego por mes
        anios_meses = [(p.anio, p.mes) for p in periodos]
        assert (2023, 1) in anios_meses
        assert (2023, 12) in anios_meses
        assert (2024, 1) in anios_meses


@pytest.mark.django_db
class TestPeriodoAperturaService:
    """Pruebas de negocio para apertura de períodos."""

    def _create_user_with_permissions(self):
        """Crear usuario con permisos."""
        user = User.objects.create_user(
            username="testuser", email="test@test.com", password="testpass"
        )
        user.is_superuser = True
        user.save()
        return user

    def _create_user_without_permissions(self):
        """Crear usuario sin permisos."""
        user = User.objects.create_user(
            username="nopermuser", email="noperm@test.com", password="testpass"
        )
        return user

    def test_apertura_periodo_sin_permisos(self):
        """Cuando intenta apertura periodo y no tiene permisos, entonces se genera error."""
        user = self._create_user_without_permissions()
        data = {"anio": 2024, "mes": 1}

        with pytest.raises(Exception):
            PeriodoService.abrir_periodo(user, data)

    def test_apertura_periodo_sin_anio_mes_sin_periodos_existentes(self):
        """Cuando no se envía año y mes y no existen periodos entonces se genera error."""
        user = self._create_user_with_permissions()
        data = {}

        with pytest.raises(Exception):
            PeriodoService.abrir_periodo(user, data)

    def test_apertura_periodo_con_anio_mes_sin_periodos_existentes(self):
        """Cuando se envía año y mes y no existen periodos entonces crea el periodo con el año y mes dado."""
        user = self._create_user_with_permissions()
        data = {"anio": 2024, "mes": 1}

        result = PeriodoService.abrir_periodo(user, data)

        assert result["message"] == "Período creado exitosamente"
        assert result["data"]["anio"] == 2024
        assert result["data"]["mes"] == 1
        assert result["data"]["estado"] == EstadoPeriodoChoices.ABIERTO

    def test_apertura_periodo_con_anio_mes_con_periodos_existentes(self):
        """Cuando se envía año y mes y existen periodos entonces se genera error PER_007."""
        user = self._create_user_with_permissions()
        PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)

        data = {"anio": 2024, "mes": 2}

        with pytest.raises(Exception) as exc_info:
            PeriodoService.abrir_periodo(user, data)

        # Verificar que el error contiene información del último período
        assert "Ya existen períodos" in str(exc_info.value) or "PER_007" in str(
            exc_info.value
        )

    def test_apertura_periodo_sin_anio_mes_con_periodos_existentes(self):
        """Cuando se abre periodo entonces crea el periodo siguiente al último existente."""
        user = self._create_user_with_permissions()
        PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)

        data = {}
        result = PeriodoService.abrir_periodo(user, data)

        assert result["message"] == "Período creado exitosamente"
        assert result["data"]["anio"] == 2024
        assert result["data"]["mes"] == 2

    def test_apertura_periodo_anio_invalido(self):
        """Cuando envía año 1980 y mes y no existen periodos entonces se genera error."""
        user = self._create_user_with_permissions()
        data = {"anio": 1980, "mes": 1}

        with pytest.raises(Exception):
            PeriodoService.abrir_periodo(user, data)

    def test_apertura_periodo_mes_invalido(self):
        """Cuando envía año y mes 15 y no existen periodos entonces se genera error."""
        user = self._create_user_with_permissions()
        data = {"anio": 2024, "mes": 15}

        with pytest.raises(Exception):
            PeriodoService.abrir_periodo(user, data)

    def test_apertura_sin_periodos_mes_12_crea_mes_13(self):
        """Sin períodos previos, mes 12 crea también el período 13 del mismo año."""
        user = self._create_user_with_permissions()
        result = PeriodoService.abrir_periodo(user, {"anio": 2024, "mes": 12})

        assert result["data"]["anio"] == 2024
        assert result["data"]["mes"] == 12
        assert result["data"]["periodo_13_creado"] is True
        assert Periodo.objects.filter(anio=2024, mes=13).exists()

    def test_apertura_ultimo_mes_menor_10_crea_siguiente(self):
        """Con último operativo < 10, abre el mes siguiente al último."""
        user = self._create_user_with_permissions()
        PeriodoFactory(anio=2024, mes=9, estado=EstadoPeriodoChoices.ABIERTO)

        result = PeriodoService.abrir_periodo(user, {})

        assert result["data"]["anio"] == 2024
        assert result["data"]["mes"] == 10
        assert result["data"]["periodo_13_creado"] is False

    def test_apertura_ultimo_mes_11_crea_12_y_13(self):
        """Con último operativo en noviembre, abre diciembre y crea mes 13."""
        user = self._create_user_with_permissions()
        PeriodoFactory(anio=2024, mes=11, estado=EstadoPeriodoChoices.ABIERTO)

        result = PeriodoService.abrir_periodo(user, {})

        assert result["data"]["mes"] == 12
        assert result["data"]["periodo_13_creado"] is True
        assert Periodo.objects.filter(anio=2024, mes=13).exists()

    def test_apertura_ultimo_mes_12_crea_enero_siguiente_anio(self):
        """Con último operativo en diciembre, abre enero del año siguiente."""
        user = self._create_user_with_permissions()
        PeriodoFactory(anio=2024, mes=12, estado=EstadoPeriodoChoices.ABIERTO)
        PeriodoFactory(anio=2024, mes=13, estado=EstadoPeriodoChoices.ABIERTO)

        result = PeriodoService.abrir_periodo(user, {})

        assert result["data"]["anio"] == 2025
        assert result["data"]["mes"] == 1
        assert result["data"]["periodo_13_creado"] is False

    def test_respuesta_incluye_estado_desc(self):
        """La respuesta de apertura incluye estado_desc en minúsculas."""
        user = self._create_user_with_permissions()
        result = PeriodoService.abrir_periodo(user, {"anio": 2024, "mes": 1})

        assert result["data"]["estado_desc"] == "abierto"


@pytest.mark.django_db
class TestPeriodoCierreService:
    """Pruebas de negocio para cierre de períodos."""

    def _create_user_with_permissions(self):
        """Crear usuario con permisos."""
        user = User.objects.create_user(
            username="testuser", email="test@test.com", password="testpass"
        )
        user.is_superuser = True
        user.save()
        return user

    def _create_user_without_permissions(self):
        """Crear usuario sin permisos."""
        user = User.objects.create_user(
            username="nopermuser", email="noperm@test.com", password="testpass"
        )
        return user

    def test_cierre_periodo_sin_permisos(self):
        """Cuando intenta cerrar periodo y no tiene permisos, entonces se genera error."""
        user = self._create_user_without_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)

        with pytest.raises(Exception):
            PeriodoService.cerrar_periodo(user, periodo.id, {})

    def test_cierre_periodo_no_existe(self):
        """Cuando no hay periodos y se intenta cerrar un periodo entonces se genera error."""
        user = self._create_user_with_permissions()

        with pytest.raises(Exception):
            PeriodoService.cerrar_periodo(user, 99999, {})

    def test_cierre_periodo_abierto(self):
        """Cuando se cierra un periodo en estado abierto, entonces el periodo queda en estado cerrado."""
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)

        result = PeriodoService.cerrar_periodo(user, periodo.id, {})

        periodo.refresh_from_db()
        assert periodo.estado == EstadoPeriodoChoices.CERRADO
        assert result["message"] == "Período cerrado"

    def test_cierre_periodo_distinto_diciembre_abierto(self):
        """Cierra un período distinto al mes 12 en abierto y solo ese queda cerrado."""
        user = self._create_user_with_permissions()
        periodo_junio = PeriodoFactory(
            anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO
        )
        periodo_julio = PeriodoFactory(
            anio=2024, mes=7, estado=EstadoPeriodoChoices.ABIERTO
        )

        PeriodoService.cerrar_periodo(user, periodo_junio.id, {})

        periodo_junio.refresh_from_db()
        periodo_julio.refresh_from_db()
        assert periodo_junio.estado == EstadoPeriodoChoices.CERRADO
        assert periodo_julio.estado == EstadoPeriodoChoices.ABIERTO

    def test_cierre_diciembre_cierra_tambien_mes_13(self):
        """Al cerrar el período 12 abierto, cierra el 12 y el 13 del mismo año."""
        user = self._create_user_with_permissions()
        periodo_12 = PeriodoFactory(
            anio=2024, mes=12, estado=EstadoPeriodoChoices.ABIERTO
        )
        periodo_13 = PeriodoFactory(
            anio=2024, mes=13, estado=EstadoPeriodoChoices.ABIERTO
        )

        PeriodoService.cerrar_periodo(user, periodo_12.id, {})

        periodo_12.refresh_from_db()
        periodo_13.refresh_from_db()
        assert periodo_12.estado == EstadoPeriodoChoices.CERRADO
        assert periodo_13.estado == EstadoPeriodoChoices.CERRADO

    def test_cierre_periodo_ya_cerrado(self):
        """Cuando se cierra un periodo en estado cerrado, entonces se genera error."""
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.CERRADO)

        with pytest.raises(Exception):
            PeriodoService.cerrar_periodo(user, periodo.id, {})

    def test_cierre_periodo_con_anteriores(self):
        """Cuando se cierra un periodo e indicar cerrar periodos anteriores, entonces los periodos anteriores y el periodo a cerrar quedan en estado cerrado."""
        user = self._create_user_with_permissions()
        periodo1 = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        periodo2 = PeriodoFactory(anio=2024, mes=2, estado=EstadoPeriodoChoices.ABIERTO)
        periodo3 = PeriodoFactory(anio=2024, mes=3, estado=EstadoPeriodoChoices.ABIERTO)

        result = PeriodoService.cerrar_periodo(
            user, periodo3.id, {"cerrar_periodos_anteriores": True}
        )

        periodo1.refresh_from_db()
        periodo2.refresh_from_db()
        periodo3.refresh_from_db()

        assert periodo1.estado == EstadoPeriodoChoices.CERRADO
        assert periodo2.estado == EstadoPeriodoChoices.CERRADO
        assert periodo3.estado == EstadoPeriodoChoices.CERRADO

    def test_cierre_diciembre_con_anteriores_incluye_mes_13(self):
        """Con cerrar_periodos_anteriores al cerrar diciembre, también cierra el mes 13."""
        user = self._create_user_with_permissions()
        periodo1 = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        periodo12 = PeriodoFactory(
            anio=2024, mes=12, estado=EstadoPeriodoChoices.ABIERTO
        )
        periodo13 = PeriodoFactory(
            anio=2024, mes=13, estado=EstadoPeriodoChoices.ABIERTO
        )

        PeriodoService.cerrar_periodo(
            user, periodo12.id, {"cerrar_periodos_anteriores": True}
        )

        periodo1.refresh_from_db()
        periodo12.refresh_from_db()
        periodo13.refresh_from_db()

        assert periodo1.estado == EstadoPeriodoChoices.CERRADO
        assert periodo12.estado == EstadoPeriodoChoices.CERRADO
        assert periodo13.estado == EstadoPeriodoChoices.CERRADO


@pytest.mark.django_db
class TestPeriodoReaperturaService:
    """Pruebas de negocio para reapertura de períodos."""

    def _create_user_with_permissions(self):
        """Crear usuario con permisos."""
        user = User.objects.create_user(
            username="testuser", email="test@test.com", password="testpass"
        )
        user.is_superuser = True
        user.save()
        return user

    def _create_user_without_permissions(self):
        """Crear usuario sin permisos."""
        user = User.objects.create_user(
            username="nopermuser", email="noperm@test.com", password="testpass"
        )
        return user

    def test_reapertura_periodo_sin_permisos(self):
        """Cuando intenta re-aperturar periodo y no tiene permisos, entonces se genera error."""
        user = self._create_user_without_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.CERRADO)

        with pytest.raises(Exception):
            PeriodoService.reaperturar_periodo(user, periodo.id, {})

    def test_reapertura_periodo_no_existe(self):
        """Cuando no hay periodos y se intenta re-aperturar un periodo entonces se genera error."""
        user = self._create_user_with_permissions()

        with pytest.raises(Exception):
            PeriodoService.reaperturar_periodo(user, 99999, {})

    def test_reapertura_periodo_cerrado(self):
        """Cuando se re-apertura un periodo en estado cerrado, entonces el periodo queda en estado abierto."""
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.CERRADO)

        result = PeriodoService.reaperturar_periodo(user, periodo.id, {})

        periodo.refresh_from_db()
        assert periodo.estado == EstadoPeriodoChoices.ABIERTO
        assert result["message"] == "Período reaperturado"

    def test_reapertura_periodo_ya_abierto(self):
        """Cuando se re-apertura un periodo en estado abierto, entonces se genera error."""
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)

        with pytest.raises(Exception):
            PeriodoService.reaperturar_periodo(user, periodo.id, {})

    def test_reapertura_periodo_con_posteriores(self):
        """Cuando se re-apertura un periodo y existen periodos posteriores, entonces los periodos posteriores y el periodo a re-apertura quedan en estado abierto."""
        user = self._create_user_with_permissions()
        periodo1 = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.CERRADO)
        periodo2 = PeriodoFactory(anio=2024, mes=2, estado=EstadoPeriodoChoices.CERRADO)
        periodo3 = PeriodoFactory(anio=2024, mes=3, estado=EstadoPeriodoChoices.CERRADO)

        result = PeriodoService.reaperturar_periodo(user, periodo1.id, {})

        periodo1.refresh_from_db()
        periodo2.refresh_from_db()
        periodo3.refresh_from_db()

        assert periodo1.estado == EstadoPeriodoChoices.ABIERTO
        assert periodo2.estado == EstadoPeriodoChoices.ABIERTO
        assert periodo3.estado == EstadoPeriodoChoices.ABIERTO

    def test_reapertura_con_posteriores_hasta_anio_siguiente_incluye_mes_13(self):
        """Reapertura con posteriores hasta el año siguiente deja todo abierto, incluido mes 13."""
        user = self._create_user_with_permissions()
        periodo_junio = PeriodoFactory(
            anio=2024, mes=6, estado=EstadoPeriodoChoices.CERRADO
        )
        for mes in range(7, 13):
            PeriodoFactory(anio=2024, mes=mes, estado=EstadoPeriodoChoices.CERRADO)
        periodo_diciembre = Periodo.objects.get(anio=2024, mes=12)
        periodo_cierre = PeriodoFactory(
            anio=2024, mes=13, estado=EstadoPeriodoChoices.CERRADO
        )
        periodo_enero_2025 = PeriodoFactory(
            anio=2025, mes=1, estado=EstadoPeriodoChoices.CERRADO
        )

        PeriodoService.reaperturar_periodo(user, periodo_junio.id, {})

        periodo_junio.refresh_from_db()
        periodo_diciembre.refresh_from_db()
        periodo_cierre.refresh_from_db()
        periodo_enero_2025.refresh_from_db()

        assert periodo_junio.estado == EstadoPeriodoChoices.ABIERTO
        assert periodo_diciembre.estado == EstadoPeriodoChoices.ABIERTO
        assert periodo_cierre.estado == EstadoPeriodoChoices.ABIERTO
        assert periodo_enero_2025.estado == EstadoPeriodoChoices.ABIERTO
        assert all(
            p.estado == EstadoPeriodoChoices.ABIERTO
            for p in Periodo.objects.filter(anio=2024, mes__gte=7)
        )


@pytest.mark.django_db
class TestEnsurePeriodoAbierto:
    """Apertura automática de período (uso interno en documentos)."""

    def test_crea_periodo_si_no_existe(self):
        periodo = PeriodoService.ensure_periodo_abierto(2025, 6)
        assert periodo.anio == 2025
        assert periodo.mes == 6
        assert periodo.estado == EstadoPeriodoChoices.ABIERTO
        assert Periodo.objects.filter(anio=2025, mes=6).exists()

    def test_reapertura_periodo_cerrado(self):
        PeriodoFactory(anio=2024, mes=8, estado=EstadoPeriodoChoices.CERRADO)
        periodo = PeriodoService.ensure_periodo_abierto(2024, 8)
        assert periodo.estado == EstadoPeriodoChoices.ABIERTO

    def test_periodo_ya_abierto_no_cambia(self):
        existente = PeriodoFactory(
            anio=2024, mes=9, estado=EstadoPeriodoChoices.ABIERTO
        )
        periodo = PeriodoService.ensure_periodo_abierto(2024, 9)
        assert periodo.id == existente.id
        assert periodo.estado == EstadoPeriodoChoices.ABIERTO


@pytest.mark.django_db
class TestEnsurePeriodoAbierto:
    """Apertura automática de período (uso interno en documentos)."""

    def test_crea_periodo_si_no_existe(self):
        periodo = PeriodoService.ensure_periodo_abierto(2025, 6)
        assert periodo.anio == 2025
        assert periodo.mes == 6
        assert periodo.estado == EstadoPeriodoChoices.ABIERTO
        assert Periodo.objects.filter(anio=2025, mes=6).exists()

    def test_reapertura_periodo_cerrado(self):
        PeriodoFactory(anio=2024, mes=8, estado=EstadoPeriodoChoices.CERRADO)
        periodo = PeriodoService.ensure_periodo_abierto(2024, 8)
        assert periodo.estado == EstadoPeriodoChoices.ABIERTO

    def test_periodo_ya_abierto_no_cambia(self):
        existente = PeriodoFactory(
            anio=2024, mes=9, estado=EstadoPeriodoChoices.ABIERTO
        )
        periodo = PeriodoService.ensure_periodo_abierto(2024, 9)
        assert periodo.id == existente.id
        assert periodo.estado == EstadoPeriodoChoices.ABIERTO


@pytest.mark.django_db
class TestPeriodoConsultaService:
    """Pruebas de negocio para consulta de períodos."""

    def _create_user_with_permissions(self):
        """Crear usuario con permisos."""
        user = User.objects.create_user(
            username="testuser", email="test@test.com", password="testpass"
        )
        user.is_superuser = True
        user.save()
        return user

    def _create_user_without_permissions(self):
        """Crear usuario sin permisos."""
        user = User.objects.create_user(
            username="nopermuser", email="noperm@test.com", password="testpass"
        )
        return user

    def test_consulta_periodos_sin_permisos(self):
        """Cuando intenta acceder a periodos y no tiene permisos, entonces se genera error."""
        user = self._create_user_without_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1)

        with pytest.raises(Exception):
            PeriodoService.get_periodo_by_id(user, periodo.id)

    def test_consulta_todos_los_periodos(self):
        """Cuando se consulta entonces retorna listado de todos los periodos."""
        user = self._create_user_with_permissions()
        PeriodoFactory(anio=2024, mes=1)
        PeriodoFactory(anio=2024, mes=2)
        PeriodoFactory(anio=2024, mes=3)

        periodos = Periodo.objects.all()
        assert periodos.count() == 3

    def test_consulta_periodos_filtro_anio(self):
        """Cuando se consulta con filtro de año entonces obtiene los periodos del año indicado."""
        user = self._create_user_with_permissions()
        PeriodoFactory(anio=2023, mes=1)
        PeriodoFactory(anio=2024, mes=1)
        PeriodoFactory(anio=2024, mes=2)

        periodos_2024 = Periodo.objects.filter(anio=2024)
        assert periodos_2024.count() == 2
        assert all(p.anio == 2024 for p in periodos_2024)


@pytest.mark.django_db
class TestPeriodoPeriodosAnteriores:
    """Pruebas para get_periodos_anteriores_by_id."""

    def _create_user_with_permissions(self):
        user = User.objects.create_user(
            username="periodos_ant_user",
            email="periodos_ant@test.com",
            password="testpass",
        )
        user.is_superuser = True
        user.save()
        return user

    def test_solo_periodos_cerrados_en_anios_anteriores_no_cuentan(self):
        """Períodos cerrados en años anteriores no deben marcar data=True."""
        user = self._create_user_with_permissions()
        PeriodoFactory(anio=2023, mes=12, estado=EstadoPeriodoChoices.CERRADO)
        periodo_actual = PeriodoFactory(
            anio=2024, mes=3, estado=EstadoPeriodoChoices.ABIERTO
        )

        result = PeriodoService.get_periodos_anteriores_by_id(user, periodo_actual.id)

        assert result["data"] is False
        assert result["message"] == "No tiene períodos anteriores"

    def test_periodo_abierto_mismo_anio_anterior_si_cuenta(self):
        """Un período abierto anterior en el mismo año sí debe marcar data=True."""
        user = self._create_user_with_permissions()
        PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        periodo_actual = PeriodoFactory(
            anio=2024, mes=3, estado=EstadoPeriodoChoices.ABIERTO
        )

        result = PeriodoService.get_periodos_anteriores_by_id(user, periodo_actual.id)

        assert result["data"] is True
        assert result["message"] == "Tiene períodos anteriores"

    def test_periodo_abierto_anio_anterior_si_cuenta(self):
        """Un período abierto en un año anterior también debe marcar data=True."""
        user = self._create_user_with_permissions()
        PeriodoFactory(anio=2023, mes=11, estado=EstadoPeriodoChoices.ABIERTO)
        periodo_actual = PeriodoFactory(
            anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO
        )

        result = PeriodoService.get_periodos_anteriores_by_id(user, periodo_actual.id)

        assert result["data"] is True
        assert result["message"] == "Tiene períodos anteriores"


@pytest.mark.django_db
class TestPeriodoExisteYEstaAbierto:
    def test_no_lanza_si_periodo_abierto(self):
        from ewoa.common.utils.periodo_utils import periodo_existe_y_esta_abierto

        PeriodoFactory(anio=2024, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
        periodo_existe_y_esta_abierto(2024, 5)

    def test_lanza_si_periodo_no_existe(self):
        from ewoa.common.errors.errores_periodo import PeriodoNotFoundError
        from ewoa.common.utils.periodo_utils import periodo_existe_y_esta_abierto

        with pytest.raises(PeriodoNotFoundError):
            periodo_existe_y_esta_abierto(2099, 12)

    def test_lanza_si_periodo_cerrado(self):
        from ewoa.common.errors.errores_periodo import PeriodoClosedError
        from ewoa.common.utils.periodo_utils import periodo_existe_y_esta_abierto

        PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.CERRADO)
        with pytest.raises(PeriodoClosedError):
            periodo_existe_y_esta_abierto(2024, 6)
