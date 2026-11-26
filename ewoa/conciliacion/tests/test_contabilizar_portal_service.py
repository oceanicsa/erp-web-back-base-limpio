"""Tests del servicio de contabilización desde el Portal de Conciliación."""

from __future__ import annotations

from uuid import uuid4

import pytest
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType

from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.common.tests.factories import TerceroFactory
from ewoa.conciliacion.errors.errores_conciliacion import (
    ConciliacionCuentasInvalidasError,
    ConciliacionParametroRequeridoError,
)
from ewoa.conciliacion.services.contabilizar_portal_service import (
    _contrapartida,
    _naturaleza_movimiento,
    _resolver_cuenta_por_codigo,
    _resolver_referencia_movimiento,
    contabilizar_desde_portal,
)
from ewoa.contabilidad.models.contabilizacion_automatica import (
    ContabilizacionAutomatica,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_item import (
    DebitoCreditoChoices,
    DocumentoCtItem,
)
from ewoa.contabilidad.models.plan_de_cuentas import (
    NaturalezaChoices,
    PlanDeCuentas,
    TipoCuentaChoices,
)
from ewoa.contabilidad.tests.factories import (
    PlanDeCuentasFactory,
    TipoComprobanteConsecutivoFactory,
    TipoComprobanteFactory,
)
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def _codigo_cuenta(prefijo: str = "51") -> str:
    return f"{prefijo}{uuid4().hex[:8]}"


def _cuenta_detalle(
    *, codigo: str | None = None, activo: bool = True, **kwargs
) -> PlanDeCuentas:
    return PlanDeCuentasFactory(
        cuenta_contable=codigo or _codigo_cuenta(),
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        naturaleza=NaturalezaChoices.DEBITO,
        activo=activo,
        **kwargs,
    )


def _usuario_con_permisos_documento():
    user = UserFactory()
    ct = ContentType.objects.get_for_model(DocumentoCt)
    perms = Permission.objects.filter(
        content_type=ct,
        codename__in=["add_documentoct", "change_documentoct", "view_documentoct"],
    )
    user.user_permissions.add(*perms)
    return user


def _asegurar_periodo(anio: int, mes: int, estado=EstadoPeriodoChoices.ABIERTO):
    periodo, _ = Periodo.objects.get_or_create(
        anio=anio,
        mes=mes,
        defaults={"estado": estado},
    )
    if periodo.estado != estado:
        periodo.estado = estado
        periodo.save(update_fields=["estado"])
    return periodo


def _entorno_asiento(*, concepto: str = "Cobro IVA pagos automáticos"):
    _asegurar_periodo(2026, 6)
    bodega = BodegaFactory()
    tipo = TipoComprobanteFactory(activo=True)
    TipoComprobanteConsecutivoFactory(
        tipo_comprobante=tipo,
        bodega=bodega,
        consecutivo=1,
    )
    tercero = TerceroFactory(activo=True)
    param = ContabilizacionAutomatica.objects.create(
        concepto=concepto,
        tipo_comprobante=tipo,
        bodega=bodega,
        tercero=tercero,
        observaciones="Gasto bancario conciliación",
        activo=True,
    )
    gasto = _cuenta_detalle()
    banco = _cuenta_detalle(codigo=_codigo_cuenta("11"))
    return {
        "param": param,
        "bodega": bodega,
        "tipo": tipo,
        "tercero": tercero,
        "gasto": gasto,
        "banco": banco,
        "user": _usuario_con_permisos_documento(),
    }


def _payload_banco(env, **overrides):
    data = {
        "fecha": "2026-06-05",
        "valor": 250000,
        "descripcion": env["param"].concepto,
        "concepto": env["param"].concepto,
        "tipoMovimiento": "DEBITO",
        "referencia": "BAN-2541",
        "cuentaBanco": env["banco"].cuenta_contable,
        "cuentaContable": env["gasto"].cuenta_contable,
    }
    data.update(overrides)
    return data


class TestHelpersNaturaleza:
    def test_debito_y_credito_aliases(self):
        assert _naturaleza_movimiento("DEBITO") == DebitoCreditoChoices.DEBITO
        assert _naturaleza_movimiento("d") == DebitoCreditoChoices.DEBITO
        assert _naturaleza_movimiento("CREDITO") == DebitoCreditoChoices.CREDITO
        assert _naturaleza_movimiento("C") == DebitoCreditoChoices.CREDITO
        assert _naturaleza_movimiento("Débito") == DebitoCreditoChoices.DEBITO
        assert _naturaleza_movimiento("xyz") is None

    def test_contrapartida(self):
        assert (
            _contrapartida(DebitoCreditoChoices.DEBITO) == DebitoCreditoChoices.CREDITO
        )
        assert (
            _contrapartida(DebitoCreditoChoices.CREDITO) == DebitoCreditoChoices.DEBITO
        )

    def test_referencia_grupo_generada_si_falta(self):
        ref = _resolver_referencia_movimiento(
            {
                "fecha": "2026-06-05",
                "descripcion": "Cobro IVA pagos",
            },
            3,
        )
        assert ref.startswith("GRP-2026-06-05-")
        assert ref.endswith("-3")
        assert len(ref) <= 50

    def test_referencia_explicita_se_respeta(self):
        assert _resolver_referencia_movimiento({"referencia": "GRP-99"}, 0) == "GRP-99"


class TestResolverCuenta:
    def test_vacia(self):
        cuenta, motivo = _resolver_cuenta_por_codigo("  ")
        assert cuenta is None
        assert "vacía" in motivo

    def test_no_existe(self):
        _, motivo = _resolver_cuenta_por_codigo("99999999")
        assert "no existe" in motivo

    def test_inactiva(self):
        cuenta = _cuenta_detalle(activo=False)
        _, motivo = _resolver_cuenta_por_codigo(cuenta.cuenta_contable)
        assert "inactiva" in motivo

    def test_mayor_no_se_puede_mover(self):
        cuenta = PlanDeCuentasFactory(
            cuenta_contable=_codigo_cuenta("1"),
            tipo_cuenta=TipoCuentaChoices.MAYOR,
            activo=True,
        )
        _, motivo = _resolver_cuenta_por_codigo(cuenta.cuenta_contable)
        assert "detalle" in motivo

    def test_detalle_activa_ok(self):
        cuenta = _cuenta_detalle()
        encontrada, motivo = _resolver_cuenta_por_codigo(cuenta.cuenta_contable)
        assert encontrada == cuenta
        assert motivo is None


class TestValidacionBody:
    def test_none(self):
        with pytest.raises(ConciliacionParametroRequeridoError):
            contabilizar_desde_portal(UserFactory(), None)

    def test_no_es_lista(self):
        with pytest.raises(ConciliacionParametroRequeridoError):
            contabilizar_desde_portal(UserFactory(), {"fecha": "2026-01-01"})

    def test_lista_vacia(self):
        with pytest.raises(ConciliacionParametroRequeridoError):
            contabilizar_desde_portal(UserFactory(), [])

    def test_item_no_objeto(self):
        user = UserFactory()
        resultados = contabilizar_desde_portal(user, ["no-es-objeto"])
        assert resultados[0]["estado"] == "error"
        assert "objeto JSON" in resultados[0]["mensaje"]


class TestValidacionCuentasLote:
    def test_cuenta_gasto_inexistente_aborta(self):
        banco = _cuenta_detalle(codigo=_codigo_cuenta("11"))
        with pytest.raises(ConciliacionCuentasInvalidasError) as exc:
            contabilizar_desde_portal(
                UserFactory(),
                [
                    {
                        "fecha": "2026-06-05",
                        "valor": 1,
                        "descripcion": "X",
                        "tipoMovimiento": "DEBITO",
                        "referencia": "R1",
                        "cuentaBanco": banco.cuenta_contable,
                        "cuentaContable": "88888888",
                    }
                ],
            )
        cuentas = [c["cuenta"] for c in exc.value.cuentas_invalidas]
        assert "88888888" in cuentas
        assert any(c["campo"] == "cuentaContable" for c in exc.value.cuentas_invalidas)

    def test_cuenta_banco_inexistente_aborta(self):
        gasto = _cuenta_detalle()
        with pytest.raises(ConciliacionCuentasInvalidasError) as exc:
            contabilizar_desde_portal(
                UserFactory(),
                [
                    {
                        "fecha": "2026-06-05",
                        "valor": 1,
                        "descripcion": "X",
                        "tipoMovimiento": "DEBITO",
                        "referencia": "R1",
                        "cuentaBanco": "77777777",
                        "cuentaContable": gasto.cuenta_contable,
                    }
                ],
            )
        assert "77777777" in [c["cuenta"] for c in exc.value.cuentas_invalidas]

    def test_cuenta_inactiva_aborta(self):
        gasto = _cuenta_detalle(activo=False)
        banco = _cuenta_detalle(codigo=_codigo_cuenta("11"))
        with pytest.raises(ConciliacionCuentasInvalidasError) as exc:
            contabilizar_desde_portal(
                UserFactory(),
                [
                    {
                        "fecha": "2026-06-05",
                        "valor": 1,
                        "descripcion": "X",
                        "tipoMovimiento": "DEBITO",
                        "referencia": "R1",
                        "cuentaBanco": banco.cuenta_contable,
                        "cuentaContable": gasto.cuenta_contable,
                    }
                ],
            )
        assert any("inactiva" in c["motivo"] for c in exc.value.cuentas_invalidas)

    def test_cuenta_mayor_aborta(self):
        mayor = PlanDeCuentasFactory(
            cuenta_contable=_codigo_cuenta("5"),
            tipo_cuenta=TipoCuentaChoices.MAYOR,
            activo=True,
        )
        banco = _cuenta_detalle(codigo=_codigo_cuenta("11"))
        with pytest.raises(ConciliacionCuentasInvalidasError):
            contabilizar_desde_portal(
                UserFactory(),
                [
                    {
                        "fecha": "2026-06-05",
                        "valor": 1,
                        "descripcion": "X",
                        "tipoMovimiento": "DEBITO",
                        "referencia": "R1",
                        "cuentaBanco": banco.cuenta_contable,
                        "cuentaContable": mayor.cuenta_contable,
                    }
                ],
            )

    def test_una_invalida_en_lote_no_contabiliza_ninguna(self):
        env = _entorno_asiento()
        gasto_ok = env["gasto"]
        banco_ok = env["banco"]
        with pytest.raises(ConciliacionCuentasInvalidasError):
            contabilizar_desde_portal(
                env["user"],
                [
                    _payload_banco(env),
                    {
                        "fecha": "2026-06-05",
                        "valor": 10,
                        "descripcion": env["param"].concepto,
                        "tipoMovimiento": "DEBITO",
                        "referencia": "BAN-2",
                        "cuentaBanco": banco_ok.cuenta_contable,
                        "cuentaContable": "00000000",
                    },
                ],
            )
        assert DocumentoCt.objects.filter(documento_externo="BAN-2541").count() == 0
        assert gasto_ok.cuenta_contable
        assert banco_ok.cuenta_contable

    def test_alias_snake_case_cuenta_invalida(self):
        with pytest.raises(ConciliacionCuentasInvalidasError) as exc:
            contabilizar_desde_portal(
                UserFactory(),
                [
                    {
                        "fecha": "2026-06-05",
                        "valor": 1,
                        "descripcion": "X",
                        "tipo_movimiento": "DEBITO",
                        "referencia": "R1",
                        "cuenta_banco": "11100000",
                        "cuenta_contable": "51100000",
                    }
                ],
            )
        campos = {c["campo"] for c in exc.value.cuentas_invalidas}
        assert "cuentaContable" in campos
        assert "cuentaBanco" in campos


class TestCamposMovimientoBancario:
    def test_faltan_campos_requeridos(self):
        gasto = _cuenta_detalle()
        banco = _cuenta_detalle(codigo=_codigo_cuenta("11"))
        resultados = contabilizar_desde_portal(
            UserFactory(),
            [
                {
                    "cuentaContable": gasto.cuenta_contable,
                    "cuentaBanco": banco.cuenta_contable,
                    "descripcion": "X",
                }
            ],
        )
        assert resultados[0]["estado"] == "error"
        assert "faltan campos" in resultados[0]["mensaje"]

    def test_tipo_movimiento_invalido(self):
        env = _entorno_asiento()
        resultados = contabilizar_desde_portal(
            env["user"],
            [_payload_banco(env, tipoMovimiento="NEUTRO")],
        )
        assert resultados[0]["estado"] == "error"
        assert "DEBITO o CREDITO" in resultados[0]["mensaje"]

    def test_valor_cero(self):
        env = _entorno_asiento()
        resultados = contabilizar_desde_portal(
            env["user"],
            [_payload_banco(env, valor=0)],
        )
        assert resultados[0]["estado"] == "error"
        assert "mayor que cero" in resultados[0]["mensaje"]

    def test_valor_negativo(self):
        env = _entorno_asiento()
        resultados = contabilizar_desde_portal(
            env["user"],
            [_payload_banco(env, valor=-10)],
        )
        assert resultados[0]["estado"] == "error"

    def test_fecha_invalida(self):
        env = _entorno_asiento()
        resultados = contabilizar_desde_portal(
            env["user"],
            [_payload_banco(env, fecha="32-99-2026")],
        )
        assert resultados[0]["estado"] == "error"
        assert "fecha" in resultados[0]["mensaje"].lower()

    def test_sin_parametrizacion(self):
        env = _entorno_asiento()
        resultados = contabilizar_desde_portal(
            env["user"],
            [
                _payload_banco(
                    env,
                    concepto="Concepto que no existe",
                    descripcion="Concepto que no existe",
                )
            ],
        )
        assert resultados[0]["estado"] == "error"
        assert "parametrización" in resultados[0]["mensaje"].lower()

    def test_parametrizacion_inactiva_no_aplica(self):
        env = _entorno_asiento(concepto="IVA inactivo")
        env["param"].activo = False
        env["param"].save(update_fields=["activo"])
        resultados = contabilizar_desde_portal(
            env["user"],
            [_payload_banco(env)],
        )
        assert resultados[0]["estado"] == "error"
        assert "parametrización" in resultados[0]["mensaje"].lower()

    def test_sin_permiso_documento(self):
        env = _entorno_asiento()
        user = UserFactory()
        resultados = contabilizar_desde_portal(user, [_payload_banco(env)])
        assert resultados[0]["estado"] == "error"
        assert "permiso" in resultados[0]["mensaje"].lower()

    def test_requiere_centro_costo_sin_bodega(self):
        env = _entorno_asiento()
        env["gasto"].requiere_centro_costo = True
        env["gasto"].save(update_fields=["requiere_centro_costo"])
        Bodega.objects.filter(pk=env["bodega"].pk).update(centro_costo=None)
        env["param"].refresh_from_db()
        env["param"].bodega.refresh_from_db()
        resultados = contabilizar_desde_portal(env["user"], [_payload_banco(env)])
        assert resultados[0]["estado"] == "error"
        assert "centro de costo" in resultados[0]["mensaje"].lower()


class TestGeneracionAsiento:
    def test_debito_contrapartida_credito_banco(self):
        env = _entorno_asiento()
        resultados = contabilizar_desde_portal(env["user"], [_payload_banco(env)])
        assert resultados[0]["estado"] == "contabilizado"
        doc = DocumentoCt.objects.get(pk=resultados[0]["documento_ct_id"])
        items = list(doc.items.order_by("numero_item"))
        assert len(items) == 2
        assert items[0].cuenta_contable_id == env["gasto"].id
        assert items[0].debito_credito == DebitoCreditoChoices.DEBITO
        assert items[1].cuenta_contable_id == env["banco"].id
        assert items[1].debito_credito == DebitoCreditoChoices.CREDITO
        assert items[0].valor_movimiento == items[1].valor_movimiento
        assert doc.observaciones == "Gasto bancario conciliación"
        assert doc.tercero_id == env["tercero"].id
        assert doc.prefijo == env["bodega"].prefijo
        assert doc.documento_externo == "BAN-2541"

    def test_credito_contrapartida_debito_banco(self):
        env = _entorno_asiento(concepto="Abono intereses ahorros")
        resultados = contabilizar_desde_portal(
            env["user"],
            [_payload_banco(env, tipoMovimiento="CREDITO")],
        )
        assert resultados[0]["estado"] == "contabilizado"
        doc = DocumentoCt.objects.get(pk=resultados[0]["documento_ct_id"])
        items = list(doc.items.order_by("numero_item"))
        assert items[0].debito_credito == DebitoCreditoChoices.CREDITO
        assert items[1].debito_credito == DebitoCreditoChoices.DEBITO
        assert items[1].cuenta_contable_id == env["banco"].id

    def test_concepto_case_insensitive(self):
        env = _entorno_asiento(concepto="Comisión Bancaria")
        resultados = contabilizar_desde_portal(
            env["user"],
            [
                _payload_banco(
                    env, concepto="comisión bancaria", descripcion="comisión bancaria"
                )
            ],
        )
        assert resultados[0]["estado"] == "contabilizado"

    def test_fecha_con_slash(self):
        env = _entorno_asiento()
        resultados = contabilizar_desde_portal(
            env["user"],
            [_payload_banco(env, fecha="2026/06/05")],
        )
        assert resultados[0]["estado"] == "contabilizado"
        doc = DocumentoCt.objects.get(pk=resultados[0]["documento_ct_id"])
        assert doc.anio == 2026
        assert doc.mes == 6
        assert doc.dia == 5

    def test_alias_d_y_snake_case(self):
        env = _entorno_asiento()
        payload = _payload_banco(env)
        payload.pop("tipoMovimiento")
        payload.pop("cuentaBanco")
        payload.pop("cuentaContable")
        payload["tipo_movimiento"] = "D"
        payload["cuenta_banco"] = env["banco"].cuenta_contable
        payload["cuenta_contable"] = env["gasto"].cuenta_contable
        resultados = contabilizar_desde_portal(env["user"], [payload])
        assert resultados[0]["estado"] == "contabilizado"

    def test_lote_segundo_falla_revierte_el_primero(self):
        env = _entorno_asiento()
        resultados = contabilizar_desde_portal(
            env["user"],
            [
                _payload_banco(env, referencia="BAN-OK"),
                _payload_banco(
                    env,
                    concepto="No existe este concepto",
                    descripcion="No existe este concepto",
                    referencia="BAN-FAIL",
                ),
            ],
        )
        estados = [r["estado"] for r in resultados]
        assert "error" in estados
        assert "revertido" in estados
        assert DocumentoCt.objects.filter(documento_externo="BAN-OK").count() == 0

    def test_documento_no_encontrado_por_cufe(self):
        resultados = contabilizar_desde_portal(
            UserFactory(),
            [{"cufe": "CUFE-INEXISTENTE"}],
        )
        assert resultados[0]["estado"] == "no_encontrado"

    def test_periodo_cerrado(self):
        env = _entorno_asiento()
        _asegurar_periodo(2026, 6, estado=EstadoPeriodoChoices.CERRADO)
        resultados = contabilizar_desde_portal(env["user"], [_payload_banco(env)])
        assert resultados[0]["estado"] == "error"

    def test_doble_envio_misma_referencia_omite(self):
        env = _entorno_asiento()
        primero = contabilizar_desde_portal(
            env["user"], [_payload_banco(env, referencia="BAN-DUP")]
        )
        assert primero[0]["estado"] == "contabilizado"
        segundo = contabilizar_desde_portal(
            env["user"], [_payload_banco(env, referencia="BAN-DUP")]
        )
        assert segundo[0]["estado"] == "omitido"
        assert (
            DocumentoCt.objects.filter(
                documento_externo="BAN-DUP", anulado=False
            ).count()
            == 1
        )

    def test_banco_prioriza_sobre_documento_inventario_misma_referencia(self):
        from ewoa.inventory.tests.factories import DocumentoFactory

        env = _entorno_asiento()
        DocumentoFactory(documento_externo="BAN-2541", anulado=False)
        resultados = contabilizar_desde_portal(env["user"], [_payload_banco(env)])
        assert resultados[0]["estado"] == "contabilizado"
        assert resultados[0].get("documento_ct_id")
        assert resultados[0].get("estado") != "encolado"
