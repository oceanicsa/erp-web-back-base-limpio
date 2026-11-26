"""Pruebas del proceso CxC: borrador y lote."""

from datetime import date
from decimal import Decimal

import pytest

from ewoa.nomina.errors.errores_nomina import (
    NominaRequiredFieldError,
    NominaValidationError,
    NominaYaLiquidadaError,
)
from ewoa.nomina.models import (
    ContratoEmpleado,
    EstadoContratoChoices,
    EstadoNominaChoices,
    NominaConcepto,
    NominaDeduccionAplicada,
    NominaDetalle,
    NominaEncabezado,
    NominaNovedad,
    Prestamo,
    ValorLey,
)
from ewoa.nomina.services.liquidacion_service import LiquidacionService
from ewoa.nomina.tests.conftest import (
    crear_contrato,
    crear_empleado,
    grant_nomina_permissions,
)
from ewoa.nomina.tests.factories import TipoNominaFactory
from ewoa.nomina.tests.helpers_liquidacion import seed_catalogos_liquidacion


def _grant_liquidar(user):
    return grant_nomina_permissions(
        user,
        "liquidar",
        "view_nominaencabezado",
        "view_nominadetalle",
        "add_nominaencabezado",
    )


@pytest.fixture
def catalogos_mensual(contrato_catalogos):
    contrato_catalogos["tipo_nomina"] = TipoNominaFactory(
        descripcion="Administración test",
        numero_periodos_mes=1,
    )
    return contrato_catalogos


@pytest.mark.django_db
class TestCrearBorrador:
    def test_crea_detalles_del_tipo(self, nomina_user, catalogos_mensual):
        user = _grant_liquidar(nomina_user)
        a = crear_empleado(user, "200100101", nombre1="Ana")
        b = crear_empleado(user, "200100102", nombre1="Luis")
        otro_tipo = {
            **catalogos_mensual,
            "tipo_nomina": TipoNominaFactory(
                descripcion="Ventas test", numero_periodos_mes=1
            ),
        }
        crear_contrato(user, a, catalogos_mensual, salario_basico=Decimal("1500000"))
        crear_contrato(user, b, catalogos_mensual, salario_basico=Decimal("1500000"))
        extra = crear_empleado(user, "200100103", nombre1="Otro")
        crear_contrato(user, extra, otro_tipo, salario_basico=Decimal("1500000"))
        tarde = crear_empleado(user, "200100104", nombre1="Tarde")
        crear_contrato(
            user,
            tarde,
            catalogos_mensual,
            salario_basico=Decimal("1500000"),
            fecha_ingreso=date(2026, 10, 1),
        )

        encabezado = LiquidacionService.crear_borrador(
            user,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
            nombre="Nomina prueba",
        )
        ids = set(encabezado.detalles.values_list("empleado_id", flat=True))
        assert encabezado.fecha_inicio == date(2026, 9, 1)
        assert encabezado.fecha_fin == date(2026, 9, 30)
        assert encabezado.nombre == "Nomina prueba"
        assert encabezado.estado == "borrador"
        assert ids == {a.pk, b.pk}

    def test_nombre_vacio_no_crea(self, nomina_user, catalogos_mensual):
        user = _grant_liquidar(nomina_user)
        empleado = crear_empleado(user, "200100199", nombre1="Sin")
        crear_contrato(
            user,
            empleado,
            catalogos_mensual,
            salario_basico=Decimal("1500000"),
        )
        with pytest.raises(NominaRequiredFieldError) as exc:
            LiquidacionService.crear_borrador(
                user,
                tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
                anio=2026,
                mes=9,
                quincena=None,
                nombre="  ",
            )
        assert NominaEncabezado.objects.count() == 0
        assert exc.value.detail["errors"][0]["field"] == "nombre"

    def test_sin_empleados_no_crea(self, nomina_user, catalogos_mensual):
        user = _grant_liquidar(nomina_user)
        with pytest.raises(NominaValidationError) as exc:
            LiquidacionService.crear_borrador(
                user,
                tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
                anio=2026,
                mes=9,
                quincena=None,
                nombre="Nomina prueba",
            )
        assert NominaEncabezado.objects.count() == 0
        assert exc.value.detail["errors"][0]["field"] == "empleados"

    def test_segundo_post_reusa(self, nomina_user, catalogos_mensual):
        user = _grant_liquidar(nomina_user)
        emp = crear_empleado(user, "200100105")
        crear_contrato(user, emp, catalogos_mensual, salario_basico=Decimal("1500000"))
        primero = LiquidacionService.crear_borrador(
            user,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
            nombre="Uno",
        )
        segundo = LiquidacionService.crear_borrador(
            user,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
            nombre="Dos",
        )
        assert primero.pk == segundo.pk
        assert NominaEncabezado.objects.count() == 1
        assert segundo.nombre == "Dos"

    def test_periodo_existente_agrega_empleado_faltante(
        self, nomina_user, contrato_catalogos
    ):
        user = _grant_liquidar(nomina_user)
        tipo = TipoNominaFactory(
            descripcion="Comercial quincenal",
            numero_periodos_mes=2,
        )
        catalogos = {**contrato_catalogos, "tipo_nomina": tipo}
        marta = crear_empleado(user, "200100201", nombre1="Marta")
        monica = crear_empleado(user, "200100202", nombre1="Monica")
        crear_contrato(user, marta, catalogos, salario_basico=Decimal("1500000"))
        crear_contrato(user, monica, catalogos, salario_basico=Decimal("1750905"))
        encabezado = NominaEncabezado.objects.create(
            tipo_nomina=tipo,
            fecha_inicio=date(2026, 10, 1),
            fecha_fin=date(2026, 10, 15),
            nombre="Nómina Octubre 2026 Q1",
            estado=EstadoNominaChoices.LIQUIDADA_PARCIAL,
        )
        previa = NominaDetalle.objects.create(
            encabezado=encabezado,
            empleado=marta,
            estado=EstadoNominaChoices.LIQUIDADA,
            neto=Decimal("1000000"),
        )

        resultado = LiquidacionService.crear_borrador(
            user,
            tipo_nomina_id=tipo.pk,
            anio=2026,
            mes=10,
            quincena=1,
            nombre="Otra",
        )
        previa.refresh_from_db()
        resultado.refresh_from_db()

        assert resultado.pk == encabezado.pk
        assert resultado.nombre == "Otra"
        assert previa.estado == EstadoNominaChoices.LIQUIDADA
        assert previa.neto == Decimal("1000000")
        assert set(resultado.detalles.values_list("empleado_id", flat=True)) == {
            marta.pk,
            monica.pk,
        }
        nueva = resultado.detalles.get(empleado=monica)
        assert nueva.estado == EstadoNominaChoices.BORRADOR
        assert resultado.estado == EstadoNominaChoices.LIQUIDADA_PARCIAL

    def test_nomina_liquidada_no_cambia(self, nomina_user, contrato_catalogos):
        user = _grant_liquidar(nomina_user)
        tipo = TipoNominaFactory(
            descripcion="Comercial quincenal",
            numero_periodos_mes=2,
        )
        catalogos = {**contrato_catalogos, "tipo_nomina": tipo}
        marta = crear_empleado(user, "200100203", nombre1="Marta")
        monica = crear_empleado(user, "200100204", nombre1="Monica")
        crear_contrato(user, marta, catalogos, salario_basico=Decimal("1500000"))
        crear_contrato(user, monica, catalogos, salario_basico=Decimal("1750905"))
        encabezado = NominaEncabezado.objects.create(
            tipo_nomina=tipo,
            fecha_inicio=date(2026, 10, 1),
            fecha_fin=date(2026, 10, 15),
            nombre="Nómina Octubre 2026 Q1",
            descripcion="Cerrada",
            fecha_pago=date(2026, 10, 15),
            estado=EstadoNominaChoices.LIQUIDADA,
        )
        NominaDetalle.objects.create(
            encabezado=encabezado,
            empleado=marta,
            estado=EstadoNominaChoices.LIQUIDADA,
            neto=Decimal("1000000"),
        )

        with pytest.raises(NominaYaLiquidadaError):
            LiquidacionService.crear_borrador(
                user,
                tipo_nomina_id=tipo.pk,
                anio=2026,
                mes=10,
                quincena=1,
                nombre="Otra",
                fecha_pago=date(2026, 10, 20),
                descripcion="Nueva",
            )

        encabezado.refresh_from_db()
        assert encabezado.nombre == "Nómina Octubre 2026 Q1"
        assert encabezado.descripcion == "Cerrada"
        assert encabezado.fecha_pago == date(2026, 10, 15)
        assert encabezado.estado == EstadoNominaChoices.LIQUIDADA
        assert list(encabezado.detalles.values_list("empleado_id", flat=True)) == [
            marta.pk
        ]

    def test_incluye_retirado_con_dias_en_ambos_periodos(
        self, nomina_user, catalogos_mensual
    ):
        user = _grant_liquidar(nomina_user)
        emp = crear_empleado(user, "12341234", nombre1="Retirado")
        contrato = crear_contrato(
            user, emp, catalogos_mensual, salario_basico=Decimal("1500000")
        )
        contrato.fecha_retiro = date(2026, 10, 5)
        contrato.estado_contrato = EstadoContratoChoices.RETIRADO
        contrato.save(update_fields=["fecha_retiro", "estado_contrato"])

        agosto = LiquidacionService.crear_borrador(
            user,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=8,
            quincena=None,
            nombre="Nomina prueba",
        )
        septiembre = LiquidacionService.crear_borrador(
            user,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
            nombre="Nomina prueba",
        )
        assert emp.pk in set(agosto.detalles.values_list("empleado_id", flat=True))
        assert emp.pk in set(septiembre.detalles.values_list("empleado_id", flat=True))

    def test_excluye_retirado_sin_dias_en_periodo(self, nomina_user, catalogos_mensual):
        user = _grant_liquidar(nomina_user)
        emp = crear_empleado(user, "12341236", nombre1="Fuera")
        contrato = crear_contrato(
            user, emp, catalogos_mensual, salario_basico=Decimal("1500000")
        )
        contrato.fecha_retiro = date(2026, 8, 31)
        contrato.estado_contrato = EstadoContratoChoices.RETIRADO
        contrato.save(update_fields=["fecha_retiro", "estado_contrato"])

        with pytest.raises(NominaValidationError):
            LiquidacionService.crear_borrador(
                user,
                tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
                anio=2026,
                mes=9,
                quincena=None,
                nombre="Nomina prueba",
            )
        assert NominaEncabezado.objects.count() == 0

    def test_borrador_no_liquida_retirado_antes_del_periodo(
        self, nomina_user, catalogos_mensual
    ):
        user = _grant_liquidar(nomina_user)
        seed_catalogos_liquidacion()
        cierre = crear_empleado(user, "200100431", nombre1="Anio", apellido1="Cierre")
        activo = crear_empleado(user, "200100432", nombre1="Activo", apellido1="Mes")
        contrato = crear_contrato(
            user, cierre, catalogos_mensual, salario_basico=Decimal("1500000")
        )
        crear_contrato(
            user, activo, catalogos_mensual, salario_basico=Decimal("1500000")
        )
        encabezado = LiquidacionService.crear_borrador(
            user,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
            nombre="Nomina prueba",
        )
        presentes = set(encabezado.detalles.values_list("empleado_id", flat=True))
        assert presentes == {cierre.pk, activo.pk}
        contrato.fecha_retiro = date(2026, 8, 31)
        contrato.estado_contrato = EstadoContratoChoices.RETIRADO
        contrato.save(update_fields=["fecha_retiro", "estado_contrato"])

        preview = LiquidacionService.previsualizar_empleados(
            user,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
        )
        assert cierre.pk not in {fila["id"] for fila in preview["empleados"]}

        LiquidacionService.liquidar_siguiente(user, encabezado.pk)
        ids = set(
            NominaDetalle.objects.filter(encabezado_id=encabezado.pk).values_list(
                "empleado_id", flat=True
            )
        )
        assert cierre.pk not in ids
        detalle = NominaDetalle.objects.get(
            encabezado_id=encabezado.pk, empleado=activo
        )
        assert detalle.estado == EstadoNominaChoices.LIQUIDADA
        assert not detalle.error_liquidacion
        encabezado.refresh_from_db()
        assert encabezado.estado == EstadoNominaChoices.LIQUIDADA


@pytest.mark.django_db
class TestPrevisualizarEmpleados:
    def test_preview_cuenta_sin_crear(self, nomina_user, catalogos_mensual):
        user = _grant_liquidar(nomina_user)
        a = crear_empleado(user, "200100401", nombre1="Ana")
        b = crear_empleado(user, "200100402", nombre1="Luis")
        crear_contrato(user, a, catalogos_mensual, salario_basico=Decimal("1500000"))
        crear_contrato(user, b, catalogos_mensual, salario_basico=Decimal("1500000"))

        resultado = LiquidacionService.previsualizar_empleados(
            user,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
        )
        assert resultado["count"] == 2
        assert resultado["fecha_inicio"] == date(2026, 9, 1)
        assert resultado["fecha_fin"] == date(2026, 9, 30)
        assert resultado["encabezado_existente_id"] is None
        assert {e["id"] for e in resultado["empleados"]} == {a.pk, b.pk}
        assert NominaEncabezado.objects.count() == 0

    def test_preview_cero_sin_empleados(self, nomina_user, catalogos_mensual):
        user = _grant_liquidar(nomina_user)
        resultado = LiquidacionService.previsualizar_empleados(
            user,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
        )
        assert resultado["count"] == 0
        assert resultado["empleados"] == []
        assert NominaEncabezado.objects.count() == 0

    def test_preview_inactiva_queda_fuera(self, nomina_user, catalogos_mensual):
        user = _grant_liquidar(nomina_user)
        activa = crear_empleado(user, "200100411", nombre1="Ana")
        inactiva = crear_empleado(user, "200100412", nombre1="Ines")
        crear_contrato(
            user, activa, catalogos_mensual, salario_basico=Decimal("1500000")
        )
        crear_contrato(
            user, inactiva, catalogos_mensual, salario_basico=Decimal("1500000")
        )
        inactiva.activo = False
        inactiva.save(update_fields=["activo"])

        resultado = LiquidacionService.previsualizar_empleados(
            user,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
        )
        por_id = {fila["id"]: fila for fila in resultado["empleados"]}
        assert resultado["count"] == 1
        assert resultado["total"] == 2
        assert por_id[activa.pk]["incluido"] is True
        assert por_id[inactiva.pk]["incluido"] is False
        assert por_id[inactiva.pk]["motivo_exclusion"] == "inactiva"
        assert NominaEncabezado.objects.count() == 0

    def test_inactiva_en_borrador_queda_deshabilitada(
        self, nomina_user, catalogos_mensual
    ):
        user = _grant_liquidar(nomina_user)
        inactiva = crear_empleado(user, "200100413", nombre1="Nora")
        crear_contrato(
            user, inactiva, catalogos_mensual, salario_basico=Decimal("1500000")
        )
        LiquidacionService.crear_borrador(
            user,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
            nombre="Nomina prueba",
        )
        inactiva.activo = False
        inactiva.save(update_fields=["activo"])

        resultado = LiquidacionService.previsualizar_empleados(
            user,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
        )
        fila = resultado["empleados"][0]
        assert fila["incluido"] is True
        assert fila["deshabilitado"] is True
        assert fila["motivo_exclusion"] == "inactiva"
        assert resultado["count"] == 0
        assert resultado["incluidos"] == 0
        assert resultado["total"] == 1

    def test_licencia_total_queda_fuera(self, nomina_user, catalogos_mensual):
        user = _grant_liquidar(nomina_user)
        seed_catalogos_liquidacion()
        empleado = crear_empleado(user, "200100414", nombre1="Lina")
        crear_contrato(
            user, empleado, catalogos_mensual, salario_basico=Decimal("1500000")
        )
        concepto, _ = NominaConcepto.objects.update_or_create(
            codigo="LICENCIA_NO_REMUNERADA",
            defaults={
                "nombre": "Licencia no remunerada",
                "descripcion": "Licencia no remunerada",
                "tipo": NominaConcepto.Tipo.DEVENGO,
                "clase": NominaConcepto.Clase.EMPLEADO,
                "salarial": False,
                "afecta_ibc": False,
                "tipo_valor": NominaConcepto.TipoValor.CANTIDAD,
                "es_sistema": True,
                "emite_d2": False,
                "activo": True,
            },
        )
        NominaNovedad.objects.create(
            empleado=empleado,
            concepto=concepto,
            fecha_inicio=date(2026, 9, 1),
            fecha_fin=date(2026, 9, 30),
            cantidad=Decimal("30"),
        )
        resultado = LiquidacionService.previsualizar_empleados(
            user,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
        )
        fila = resultado["empleados"][0]
        assert fila["incluido"] is False
        assert fila["motivo_exclusion"] == "licencia no remunerada"
        assert resultado["count"] == 0
        with pytest.raises(NominaValidationError):
            LiquidacionService.crear_borrador(
                user,
                tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
                anio=2026,
                mes=9,
                quincena=None,
                nombre="Nomina prueba",
            )

    def test_preview_simula_neto_sin_guardar(self, nomina_user, catalogos_mensual):
        user = _grant_liquidar(nomina_user)
        seed_catalogos_liquidacion()
        empleado = crear_empleado(user, "200100415", nombre1="Ana", apellido1="Ruiz")
        crear_contrato(
            user, empleado, catalogos_mensual, salario_basico=Decimal("1500000")
        )
        resultado = LiquidacionService.previsualizar_empleados(
            user,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
        )
        fila = resultado["empleados"][0]
        assert fila["iniciales"] == "RA"
        assert fila["neto"] not in (None, "")
        assert fila["devengado"] not in (None, "")
        assert NominaEncabezado.objects.count() == 0

    def test_preview_con_prestamo_no_mueve_saldo(self, nomina_user, catalogos_mensual):
        user = _grant_liquidar(nomina_user)
        seed_catalogos_liquidacion()
        empleado = crear_empleado(user, "200100416", nombre1="Ana", apellido1="Ruiz")
        crear_contrato(
            user, empleado, catalogos_mensual, salario_basico=Decimal("1500000")
        )
        prestamo = Prestamo.objects.create(
            empleado=empleado,
            monto=Decimal("500000"),
            saldo=Decimal("500000"),
            cuota=Decimal("100000"),
        )
        resultado = LiquidacionService.previsualizar_empleados(
            user,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
        )
        prestamo.refresh_from_db()
        assert prestamo.saldo == Decimal("500000")
        assert NominaDeduccionAplicada.objects.count() == 0
        assert Decimal(resultado["empleados"][0]["neto"]) < Decimal("1500000")
        assert NominaEncabezado.objects.count() == 0


URL_BORRADOR = "/api/nomina/liquidaciones/"
URL_PREVIEW = "/api/nomina/liquidaciones/preview/"


@pytest.mark.django_db
class TestLiquidarLote:
    def test_lote_mixto_no_tumba_exito(self, nomina_user, catalogos_mensual):
        user = _grant_liquidar(nomina_user)
        seed_catalogos_liquidacion()
        ok = crear_empleado(user, "200100201", nombre1="Ok", apellido1="Lote")
        fail = crear_empleado(user, "200100202", nombre1="Fail", apellido1="Lote")
        crear_contrato(user, ok, catalogos_mensual, salario_basico=Decimal("1500000"))
        crear_contrato(user, fail, catalogos_mensual, salario_basico=Decimal("1500000"))
        encabezado = LiquidacionService.crear_borrador(
            user,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
            nombre="Nomina prueba",
        )
        LiquidacionService.liquidar_empleado(
            user,
            empleado_id=ok.pk,
            fecha_inicio=encabezado.fecha_inicio,
            fecha_fin=encabezado.fecha_fin,
        )
        ValorLey.objects.filter(codigo=ValorLey.Codigo.SMLV).delete()
        encabezado = LiquidacionService.liquidar_lote(user, encabezado.pk)
        encabezado.refresh_from_db()
        det_ok = encabezado.detalles.get(empleado=ok)
        det_fail = encabezado.detalles.get(empleado=fail)
        assert det_ok.estado == EstadoNominaChoices.LIQUIDADA
        assert det_ok.neto == Decimal("1580000.00")
        assert det_fail.estado == EstadoNominaChoices.BORRADOR
        assert det_fail.error_liquidacion
        assert "smlv" in det_fail.error_liquidacion.lower()
        assert "contacte a soporte" in det_fail.error_liquidacion.lower()
        assert encabezado.estado == EstadoNominaChoices.LIQUIDADA_PARCIAL

    def test_lote_completo_encabezado_liquidada(self, nomina_user, catalogos_mensual):
        user = _grant_liquidar(nomina_user)
        seed_catalogos_liquidacion()
        emp = crear_empleado(user, "200100203", nombre1="Solo", apellido1="Lote")
        crear_contrato(user, emp, catalogos_mensual, salario_basico=Decimal("1500000"))
        encabezado = LiquidacionService.crear_borrador(
            user,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
            nombre="Nomina prueba",
        )
        encabezado = LiquidacionService.liquidar_lote(user, encabezado.pk)
        encabezado.refresh_from_db()
        assert encabezado.estado == EstadoNominaChoices.LIQUIDADA
        detalle = encabezado.detalles.get()
        assert detalle.neto == Decimal("1580000.00")
        assert detalle.error_liquidacion is None

    def test_lote_liquida_retirado_con_dias_en_periodo(
        self, nomina_user, catalogos_mensual
    ):
        user = _grant_liquidar(nomina_user)
        seed_catalogos_liquidacion()
        emp = crear_empleado(user, "12341234", nombre1="Retirado", apellido1="Lote")
        contrato = crear_contrato(
            user, emp, catalogos_mensual, salario_basico=Decimal("1500000")
        )
        contrato.fecha_retiro = date(2026, 10, 5)
        contrato.estado_contrato = EstadoContratoChoices.RETIRADO
        contrato.save(update_fields=["fecha_retiro", "estado_contrato"])

        encabezado = LiquidacionService.crear_borrador(
            user,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
            nombre="Nomina prueba",
        )
        encabezado = LiquidacionService.liquidar_lote(user, encabezado.pk)
        encabezado.refresh_from_db()
        detalle = encabezado.detalles.get()
        assert encabezado.estado == EstadoNominaChoices.LIQUIDADA
        assert detalle.estado == EstadoNominaChoices.LIQUIDADA
        assert detalle.error_liquidacion is None
        assert detalle.neto == Decimal("1580000.00")

    def test_empleado_no_cierra_encabezado_si_queda_borrador(
        self, nomina_user, catalogos_mensual
    ):
        user = _grant_liquidar(nomina_user)
        seed_catalogos_liquidacion()
        a = crear_empleado(user, "200100204", nombre1="Primero", apellido1="Lote")
        b = crear_empleado(user, "200100205", nombre1="Segundo", apellido1="Lote")
        crear_contrato(user, a, catalogos_mensual, salario_basico=Decimal("1500000"))
        crear_contrato(user, b, catalogos_mensual, salario_basico=Decimal("1500000"))
        encabezado = LiquidacionService.crear_borrador(
            user,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
            nombre="Nomina prueba",
        )
        LiquidacionService.liquidar_empleado(
            user,
            empleado_id=a.pk,
            fecha_inicio=encabezado.fecha_inicio,
            fecha_fin=encabezado.fecha_fin,
        )
        encabezado.refresh_from_db()
        assert encabezado.estado == EstadoNominaChoices.LIQUIDADA_PARCIAL
        assert (
            encabezado.detalles.get(empleado=a).estado == EstadoNominaChoices.LIQUIDADA
        )
        assert (
            encabezado.detalles.get(empleado=b).estado == EstadoNominaChoices.BORRADOR
        )


@pytest.mark.django_db
class TestProcesoAPI:
    def test_post_borrador_y_liquidar(self, api_client, nomina_user, catalogos_mensual):
        user = _grant_liquidar(nomina_user)
        seed_catalogos_liquidacion()
        emp = crear_empleado(user, "200100301", nombre1="Api", apellido1="Lote")
        crear_contrato(user, emp, catalogos_mensual, salario_basico=Decimal("1500000"))
        api_client.force_authenticate(user=user)
        res = api_client.post(
            URL_BORRADOR,
            {
                "tipo_nomina_id": catalogos_mensual["tipo_nomina"].pk,
                "anio": 2026,
                "mes": 9,
                "nombre": "Nomina prueba",
            },
            format="json",
        )
        assert res.status_code in (200, 201), res.data
        pk = res.data["id"]
        assert res.data["nombre"] == "Nomina prueba"
        assert len(res.data["detalles"]) == 1
        liq = api_client.post(f"{URL_BORRADOR}{pk}/liquidar/", format="json")
        assert liq.status_code == 200, liq.data
        assert liq.data["estado"] == "liquidada"
        assert Decimal(str(liq.data["total_neto"])) == Decimal("1580000")

    def test_post_sin_permiso_liquidar_403(
        self, api_client, nomina_user, catalogos_mensual
    ):
        emp = crear_empleado(
            nomina_user, "200100302", nombre1="Sin", apellido1="Permiso"
        )
        crear_contrato(
            nomina_user, emp, catalogos_mensual, salario_basico=Decimal("1500000")
        )
        api_client.force_authenticate(user=nomina_user)
        res = api_client.post(
            URL_BORRADOR,
            {
                "tipo_nomina_id": catalogos_mensual["tipo_nomina"].pk,
                "anio": 2026,
                "mes": 9,
            },
            format="json",
        )
        assert res.status_code == 403

    def test_post_preview_cuenta_empleados(
        self, api_client, nomina_user, catalogos_mensual
    ):
        user = _grant_liquidar(nomina_user)
        emp = crear_empleado(user, "200100303", nombre1="Prev", apellido1="View")
        crear_contrato(user, emp, catalogos_mensual, salario_basico=Decimal("1500000"))
        api_client.force_authenticate(user=user)
        res = api_client.post(
            URL_PREVIEW,
            {
                "tipo_nomina_id": catalogos_mensual["tipo_nomina"].pk,
                "anio": 2026,
                "mes": 9,
            },
            format="json",
        )
        assert res.status_code == 200, res.data
        assert res.data["count"] == 1
        assert res.data["empleados"][0]["id"] == emp.pk
        assert NominaEncabezado.objects.count() == 0

    def test_liquidar_siguiente_liquida_el_de_menor_id(
        self, api_client, nomina_user, catalogos_mensual
    ):
        user = _grant_liquidar(nomina_user)
        seed_catalogos_liquidacion()
        primero = crear_empleado(user, "200100511", nombre1="Ana", apellido1="Uno")
        segundo = crear_empleado(user, "200100512", nombre1="Luis", apellido1="Dos")
        crear_contrato(
            user, primero, catalogos_mensual, salario_basico=Decimal("1500000")
        )
        crear_contrato(
            user, segundo, catalogos_mensual, salario_basico=Decimal("1500000")
        )
        api_client.force_authenticate(user=user)
        res = api_client.post(
            URL_BORRADOR,
            {
                "tipo_nomina_id": catalogos_mensual["tipo_nomina"].pk,
                "anio": 2026,
                "mes": 9,
                "nombre": "Nomina prueba",
            },
            format="json",
        )
        assert res.status_code in (200, 201), res.data
        pk = res.data["id"]
        orden = list(
            NominaDetalle.objects.filter(encabezado_id=pk)
            .order_by("id")
            .values_list("empleado_id", flat=True)
        )
        assert orden == [primero.pk, segundo.pk]
        uno = api_client.post(f"{URL_BORRADOR}{pk}/liquidar-siguiente/", format="json")
        assert uno.status_code == 200, uno.data
        por_empleado = {fila["empleado"]: fila for fila in uno.data["detalles"]}
        assert por_empleado[primero.pk]["estado"] == "liquidada"
        assert por_empleado[segundo.pk]["estado"] == "borrador"
        assert not por_empleado[segundo.pk]["error_liquidacion"]
        assert uno.data["progreso"]["hecho"] == 1
        assert uno.data["progreso"]["total"] == 2
        assert uno.data["progreso"]["empleado_nombre"] == primero.nombre_completo

    def test_liquidar_siguiente_agrega_al_empleado_nuevo(
        self, nomina_user, catalogos_mensual
    ):
        user = _grant_liquidar(nomina_user)
        seed_catalogos_liquidacion()
        primero = crear_empleado(user, "200100521", nombre1="Ana", apellido1="Nueva")
        segundo = crear_empleado(
            user, "200100522", nombre1="Luis", apellido1="Nueva"
        )
        crear_contrato(
            user, primero, catalogos_mensual, salario_basico=Decimal("1500000")
        )
        crear_contrato(
            user, segundo, catalogos_mensual, salario_basico=Decimal("1500000")
        )
        encabezado = LiquidacionService.crear_borrador(
            user,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
            nombre="Nomina con alta tardia",
        )
        tercero = crear_empleado(
            user, "200100523", nombre1="Silva", apellido1="Nueva"
        )
        crear_contrato(
            user, tercero, catalogos_mensual, salario_basico=Decimal("1500000")
        )
        assert NominaDetalle.objects.filter(encabezado=encabezado).count() == 2

        LiquidacionService.liquidar_siguiente(user, encabezado.pk)
        assert NominaDetalle.objects.filter(
            encabezado=encabezado, empleado=tercero
        ).exists()

        for _ in range(5):
            quedan = NominaDetalle.objects.filter(
                encabezado=encabezado,
                estado=EstadoNominaChoices.BORRADOR,
            ).exists()
            if not quedan:
                break
            LiquidacionService.liquidar_siguiente(user, encabezado.pk)

        liquidados = NominaDetalle.objects.filter(
            encabezado=encabezado,
            estado=EstadoNominaChoices.LIQUIDADA,
        )
        assert liquidados.count() == 3

    def test_liquidar_siguiente_saca_a_quien_ya_no_tiene_dias(
        self, nomina_user, catalogos_mensual
    ):
        user = _grant_liquidar(nomina_user)
        seed_catalogos_liquidacion()
        empleado = crear_empleado(
            user, "200100524", nombre1="Tarde", apellido1="Sale"
        )
        contrato = crear_contrato(
            user, empleado, catalogos_mensual, salario_basico=Decimal("1500000")
        )
        encabezado = LiquidacionService.crear_borrador(
            user,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
            nombre="Nomina sin dias",
        )
        contrato.fecha_ingreso = date(2026, 10, 1)
        contrato.save(update_fields=["fecha_ingreso", "updated_at"])
        LiquidacionService.liquidar_siguiente(user, encabezado.pk)
        assert not NominaDetalle.objects.filter(
            encabezado=encabezado, empleado=empleado
        ).exists()

    def test_liquidar_siguiente_error_sigue_con_el_otro(
        self, api_client, nomina_user, catalogos_mensual
    ):
        user = _grant_liquidar(nomina_user)
        seed_catalogos_liquidacion()
        falla = crear_empleado(user, "200100513", nombre1="Falla", apellido1="Fila")
        sigue = crear_empleado(user, "200100514", nombre1="Sigue", apellido1="Fila")
        crear_contrato(
            user,
            falla,
            catalogos_mensual,
            salario_basico=Decimal("1500000"),
            entidades_listo=False,
        )
        crear_contrato(
            user, sigue, catalogos_mensual, salario_basico=Decimal("1500000")
        )
        api_client.force_authenticate(user=user)
        res = api_client.post(
            URL_BORRADOR,
            {
                "tipo_nomina_id": catalogos_mensual["tipo_nomina"].pk,
                "anio": 2026,
                "mes": 8,
                "nombre": "Nomina prueba",
            },
            format="json",
        )
        assert res.status_code in (200, 201), res.data
        pk = res.data["id"]
        url = f"{URL_BORRADOR}{pk}/liquidar-siguiente/"
        uno = api_client.post(url, format="json")
        assert uno.status_code == 200, uno.data
        por_empleado = {fila["empleado"]: fila for fila in uno.data["detalles"]}
        assert por_empleado[falla.pk]["estado"] == "borrador"
        assert por_empleado[falla.pk]["error_liquidacion"]
        assert por_empleado[sigue.pk]["estado"] == "borrador"
        assert not por_empleado[sigue.pk]["error_liquidacion"]
        assert uno.data["progreso"]["hecho"] == 1
        assert uno.data["progreso"]["total"] == 2
        assert uno.data["progreso"]["empleado_nombre"] == falla.nombre_completo

        dos = api_client.post(url, format="json")
        assert dos.status_code == 200, dos.data
        por_empleado = {fila["empleado"]: fila for fila in dos.data["detalles"]}
        assert por_empleado[sigue.pk]["estado"] == "liquidada"
        assert por_empleado[falla.pk]["estado"] == "borrador"
        assert por_empleado[falla.pk]["error_liquidacion"]
        assert dos.data["progreso"]["empleado_nombre"] == sigue.nombre_completo

        tres = api_client.post(url, format="json")
        assert tres.status_code == 200, tres.data
        assert tres.data["progreso"]["empleado_nombre"] == ""
        por_empleado = {fila["empleado"]: fila for fila in tres.data["detalles"]}
        assert por_empleado[sigue.pk]["estado"] == "liquidada"
        assert por_empleado[falla.pk]["error_liquidacion"]

    def test_reintentar_errores_liquida_si_la_causa_ya_se_corrigio(
        self, api_client, nomina_user, catalogos_mensual
    ):
        user = _grant_liquidar(nomina_user)
        seed_catalogos_liquidacion()
        falla = crear_empleado(user, "200100515", nombre1="Falla", apellido1="Retry")
        crear_contrato(
            user,
            falla,
            catalogos_mensual,
            salario_basico=Decimal("1500000"),
            entidades_listo=False,
        )
        api_client.force_authenticate(user=user)
        res = api_client.post(
            URL_BORRADOR,
            {
                "tipo_nomina_id": catalogos_mensual["tipo_nomina"].pk,
                "anio": 2026,
                "mes": 7,
                "nombre": "Nomina retry",
            },
            format="json",
        )
        assert res.status_code in (200, 201), res.data
        pk = res.data["id"]
        url = f"{URL_BORRADOR}{pk}/liquidar-siguiente/"
        uno = api_client.post(url, format="json")
        assert uno.status_code == 200, uno.data
        assert uno.data["detalles"][0]["error_liquidacion"]

        ContratoEmpleado.objects.filter(empleado_id=falla.pk).update(
            entidad_eps=catalogos_mensual["entidad_eps"],
            entidad_afp=catalogos_mensual["entidad_afp"],
            entidad_cesantia=catalogos_mensual["entidad_cesantia"],
            entidad_ccf=catalogos_mensual["entidad_ccf"],
            riesgo_arl=catalogos_mensual["riesgo_arl"],
        )
        dos = api_client.post(url, {"reintentar_errores": True}, format="json")
        assert dos.status_code == 200, dos.data
        fila = dos.data["detalles"][0]
        assert fila["estado"] == "liquidada"
        assert not fila["error_liquidacion"]


@pytest.mark.django_db
class TestEncabezadoProcesoSerializerCamposEmpleado:
    def test_detalle_incluye_identificacion_y_tipo_contrato(
        self, nomina_user, catalogos_mensual
    ):
        from ewoa.nomina.serializers.liquidacion import (
            NominaEncabezadoProcesoSerializer,
        )

        user = _grant_liquidar(nomina_user)
        emp = crear_empleado(user, "200100401", nombre1="Cab", apellido1="Header")
        contrato = crear_contrato(
            user, emp, catalogos_mensual, salario_basico=Decimal("1500000")
        )
        encabezado = LiquidacionService.crear_borrador(
            user,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
            nombre="Nomina prueba",
        )
        encabezado = NominaEncabezado.objects.prefetch_related(
            "detalles__empleado__tipo_identificacion",
            "detalles__conceptos_calculados",
        ).get(pk=encabezado.pk)

        data = NominaEncabezadoProcesoSerializer(encabezado).data
        assert len(data["detalles"]) == 1
        detalle = data["detalles"][0]
        assert detalle["empleado"] == emp.pk
        assert detalle["empleado_nombre"] == emp.nombre_completo
        assert detalle["empleado_identificacion"] == emp.identificacion
        assert (
            detalle["tipo_identificacion_desc"] == emp.tipo_identificacion.descripcion
        )
        assert detalle["contrato_id"] == contrato.pk
        assert detalle["tipo_contrato_desc"] == contrato.tipo_contrato.descripcion

    def test_detalle_incluye_novedades_count_en_periodo(
        self, nomina_user, catalogos_mensual
    ):
        from ewoa.nomina.serializers.liquidacion import (
            NominaEncabezadoProcesoSerializer,
        )

        seed_catalogos_liquidacion()
        user = _grant_liquidar(nomina_user)
        emp = crear_empleado(user, "200100402", nombre1="Nov", apellido1="Badge")
        crear_contrato(user, emp, catalogos_mensual, salario_basico=Decimal("1500000"))
        hedo = NominaConcepto.objects.get(codigo="HEDO")
        NominaNovedad.objects.create(
            empleado=emp,
            concepto=hedo,
            fecha_inicio=date(2026, 9, 1),
            fecha_fin=date(2026, 9, 15),
            cantidad=Decimal("1"),
        )
        NominaNovedad.objects.create(
            empleado=emp,
            concepto=hedo,
            fecha_inicio=date(2026, 9, 16),
            fecha_fin=date(2026, 9, 30),
            cantidad=Decimal("2"),
        )
        NominaNovedad.objects.create(
            empleado=emp,
            concepto=hedo,
            fecha_inicio=date(2026, 10, 1),
            fecha_fin=date(2026, 10, 15),
            cantidad=Decimal("1"),
        )
        encabezado = LiquidacionService.crear_borrador(
            user,
            tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
            anio=2026,
            mes=9,
            quincena=None,
            nombre="Nomina prueba",
        )
        encabezado = NominaEncabezado.objects.prefetch_related(
            "detalles__empleado__tipo_identificacion",
            "detalles__conceptos_calculados",
        ).get(pk=encabezado.pk)

        data = NominaEncabezadoProcesoSerializer(encabezado).data
        assert data["detalles"][0]["novedades_count"] == 2
