"""Pruebas — proyección, progreso y validaciones depreciación."""

from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model

from ewoa.contabilidad.errors.errores_depreciacion import (
    DepreciacionDatosInvalidosError,
)
from ewoa.contabilidad.services.depreciacion_calculo_service import (
    proyectar_tabla_depreciacion,
)
from ewoa.contabilidad.services.depreciacion_constants import MetodoDepreciacionChoices
from ewoa.contabilidad.services.depreciacion_service import (
    ActivoFijoDepreciacionService,
    DepreciacionPeriodoService,
)
from ewoa.contabilidad.tests.factories import ActivoFijoDepreciacionFactory

User = get_user_model()


def _user_depreciacion():
    user = User.objects.create_user(
        username="dep_proj", email="dep_proj@test.com", password="test"
    )
    user.is_superuser = True
    user.save()
    return user


class TestProyeccionDepreciacion:
    def test_proyectar_linea_recta_vida_completa(self):
        lineas = proyectar_tabla_depreciacion(
            valor_inicial=Decimal("12000"),
            valor_residual=Decimal("0"),
            vida_util_meses=12,
            metodo=MetodoDepreciacionChoices.LINEA_RECTA,
            fecha_adquisicion=__import__("datetime").date(2025, 1, 1),
        )
        assert len(lineas) == 12
        assert lineas[0]["cuota_depreciacion"] == "1000.000000"
        assert lineas[-1]["valor_libros_final"] == "0.000000"
        assert lineas[-1]["depreciacion_acumulada"] == "12000.000000"

    @pytest.mark.django_db
    def test_proyectar_activo_existente(self):
        user = _user_depreciacion()
        activo = ActivoFijoDepreciacionFactory(
            valor_inicial=Decimal("6000"),
            valor_residual=Decimal("0"),
            vida_util_meses=6,
            valor_libros=Decimal("6000"),
        )
        data = DepreciacionPeriodoService.proyectar_activo(user, activo.id)
        assert data["total_periodos"] == 6
        assert len(data["lineas"]) == 6
        assert "asiento_sugerido" in data

    @pytest.mark.django_db
    def test_progreso_activo(self):
        activo = ActivoFijoDepreciacionFactory(
            valor_inicial=Decimal("100000"),
            valor_residual=Decimal("0"),
            vida_util_meses=10,
            valor_libros=Decimal("70000"),
            meses_depreciados=3,
        )
        data = ActivoFijoDepreciacionService.progreso_activo(activo.id)
        assert data["cuotas_generadas"] == 3
        assert data["cuotas_pendientes"] == 7
        assert Decimal(data["porcentaje_depreciado"]) == Decimal("30.0000")
        assert data["asiento_sugerido"]["naturaleza_gasto"] == "D"

    @pytest.mark.django_db
    def test_saldos_decrecientes_rechaza_residual_menor_10_porciento(self):
        user = _user_depreciacion()
        activo = ActivoFijoDepreciacionFactory(
            valor_inicial=Decimal("1000000"),
            valor_residual=Decimal("0"),
            metodo_depreciacion=MetodoDepreciacionChoices.SALDOS_DECRECIENTES,
        )
        with pytest.raises(DepreciacionDatosInvalidosError):
            DepreciacionPeriodoService.proyectar_parametros(
                user,
                {
                    "regla_depreciacion_id": activo.regla_depreciacion_id,
                    "descripcion": activo.descripcion,
                    "fecha_adquisicion": "2025-01-01",
                    "valor_inicial": "1000000",
                    "valor_residual": "50000",
                    "vida_util_meses": 60,
                    "metodo_depreciacion": MetodoDepreciacionChoices.SALDOS_DECRECIENTES,
                },
            )

    @pytest.mark.django_db
    def test_contabilizar_un_documento_por_activo(self):
        from ewoa.common.models.periodo import EstadoPeriodoChoices
        from ewoa.common.tests.factories import PeriodoFactory
        from ewoa.contabilidad.models.documento_ct import DocumentoCt
        from ewoa.contabilidad.models.tipo_comprobante import (
            ClaseDocumentoComprobanteChoices,
        )
        from ewoa.contabilidad.services.depreciacion_contabilizar_service import (
            DepreciacionContabilizarService,
        )
        from ewoa.contabilidad.tests.factories import (
            TipoComprobanteConsecutivoFactory,
            TipoComprobanteFactory,
        )
        from ewoa.contabilidad.tests.test_depreciacion_contabilizar import (
            _usuario_contador_depreciacion,
        )
        from ewoa.inventory.tests.factories import BodegaFactory

        user = _usuario_contador_depreciacion()
        PeriodoFactory(anio=2025, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        bodega = BodegaFactory(prefijo="DP2")
        tipo = TipoComprobanteFactory(
            codigo="DP",
            activo=True,
            clase_documento=ClaseDocumentoComprobanteChoices.DEPRECIACION,
        )
        TipoComprobanteConsecutivoFactory(
            tipo_comprobante=tipo, bodega=bodega, consecutivo=1
        )
        a1 = ActivoFijoDepreciacionFactory(
            valor_inicial=Decimal("12000"),
            valor_residual=Decimal("0"),
            vida_util_meses=12,
            valor_libros=Decimal("12000"),
        )
        a2 = ActivoFijoDepreciacionFactory(
            valor_inicial=Decimal("24000"),
            valor_residual=Decimal("0"),
            vida_util_meses=12,
            valor_libros=Decimal("24000"),
        )
        DepreciacionPeriodoService.guardar_periodo(
            user, anio=2025, mes=4, activo_ids=[a1.id, a2.id]
        )
        resultado = DepreciacionContabilizarService.contabilizar_periodo(
            user, anio=2025, mes=4, prefijo=bodega.prefijo
        )
        assert resultado["cantidad"] == 2
        assert len(resultado["documentos"]) == 2
        doc_ids = {d["documento_ct_id"] for d in resultado["documentos"]}
        assert len(doc_ids) == 2
        assert DocumentoCt.objects.filter(pk__in=doc_ids).count() == 2
