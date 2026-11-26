"""
Tests — cuentas PUC faltantes en importación de saldos.
"""

# pylint: disable=redefined-outer-name

import json
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from ewoa.common.tests.factories import TerceroFactory
from ewoa.contabilidad.models.plan_de_cuentas import (
    NaturalezaChoices,
    PlanDeCuentas,
    TipoCuentaChoices,
)
from ewoa.contabilidad.services.importar_saldos_cuentas_puc_service import (
    crear_cuentas_desde_definiciones_importacion,
    detectar_cuentas_faltantes_en_archivo,
    naturaleza_desde_codigo_cuenta,
)
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory
from ewoa.contabilidad.tests.test_importar_saldos_contabilidad import (
    URL_IMPORTAR,
    _assert_errores_detalle_coherentes,
    _excel_saldos,
    _post_importar,
)
from ewoa.importer.models.saldos_contabilidad import ImportarSaldosContabilidad

pytest_plugins = ["ewoa.contabilidad.tests.importar_saldos_fixtures"]

pytestmark = pytest.mark.django_db


class TestImportarSaldosCuentasPucHelpers:
    def test_naturaleza_por_clase(self):
        assert naturaleza_desde_codigo_cuenta("11050501") == NaturalezaChoices.DEBITO
        assert naturaleza_desde_codigo_cuenta("31050501") == NaturalezaChoices.CREDITO

    def test_detectar_sugerencias_nit_y_centro(self):
        inst1 = ImportarSaldosContabilidad(
            cuenta_contable="11050599",
            saldo=Decimal("1000"),
            naturaleza="D",
            tercero_identificacion="900123456",
            centro_costo_descripcion="",
        )
        inst2 = ImportarSaldosContabilidad(
            cuenta_contable="11050599",
            saldo=Decimal("500"),
            naturaleza="D",
            tercero_identificacion="",
            centro_costo_descripcion="Operaciones",
        )
        sugerencias = detectar_cuentas_faltantes_en_archivo([inst1, inst2])
        assert len(sugerencias) == 1
        assert sugerencias[0].cuenta_contable == "11050599"
        assert sugerencias[0].sugerir_requiere_nit is True
        assert sugerencias[0].sugerir_requiere_centro_costo is True

    def test_crear_cadena_mayores_y_detalle(self, usuario_import_saldos):
        PlanDeCuentasFactory(cuenta_contable="1", tipo_cuenta=TipoCuentaChoices.MAYOR)
        crear_cuentas_desde_definiciones_importacion(
            [
                {
                    "cuenta_contable": "11050588",
                    "descripcion": "Cuenta migración",
                    "requiere_nit": True,
                    "requiere_centro_costo": False,
                }
            ],
            user=usuario_import_saldos,
        )
        assert PlanDeCuentas.objects.filter(cuenta_contable="11").exists()
        assert PlanDeCuentas.objects.filter(cuenta_contable="1105").exists()
        assert PlanDeCuentas.objects.filter(cuenta_contable="110505").exists()
        detalle = PlanDeCuentas.objects.get(cuenta_contable="11050588")
        assert detalle.tipo_cuenta == TipoCuentaChoices.DETALLE
        assert detalle.requiere_nit is True
        assert detalle.naturaleza == NaturalezaChoices.DEBITO


class TestImportarSaldosCuentasFaltantesApi:
    def test_responde_crear_cuentas_si_faltan(
        self, usuario_import_saldos, setup_import_saldos
    ):
        ctx = setup_import_saldos
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                ["11050588", "1000", "D", "", "", ""],
                ["31050501", "1000", "C", "", "", ""],
            ]
        )
        response = _post_importar(client, excel, periodo=ctx["periodo"].id)
        assert response.status_code == 200
        data = response.data["data"]
        assert data["requiere_crear_cuentas"] is True
        assert data["documento_id"] is None
        assert len(data["cuentas_faltantes"]) == 1
        assert data["cuentas_faltantes"][0]["cuenta_contable"] == "11050588"

    def test_importar_crea_cuentas_y_documento(
        self, usuario_import_saldos, setup_import_saldos
    ):
        ctx = setup_import_saldos
        PlanDeCuentasFactory(cuenta_contable="1", tipo_cuenta=TipoCuentaChoices.MAYOR)
        PlanDeCuentasFactory(cuenta_contable="11", tipo_cuenta=TipoCuentaChoices.MAYOR)
        PlanDeCuentasFactory(
            cuenta_contable="1105", tipo_cuenta=TipoCuentaChoices.MAYOR
        )
        PlanDeCuentasFactory(
            cuenta_contable="110505", tipo_cuenta=TipoCuentaChoices.MAYOR
        )
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                ["11050588", "1000", "D", "", "", ""],
                ["31050501", "1000", "C", "", "", ""],
            ]
        )
        cuentas_nuevas = json.dumps(
            [
                {
                    "cuenta_contable": "11050588",
                    "descripcion": "Caja migración",
                    "requiere_nit": False,
                    "requiere_centro_costo": False,
                }
            ]
        )
        response = client.post(
            URL_IMPORTAR,
            {
                "file": excel,
                "periodo": ctx["periodo"].id,
                "bodega": ctx["bodega"].id,
                "cuentas_nuevas": cuentas_nuevas,
            },
            format="multipart",
        )
        assert response.status_code == 200
        data = response.data["data"]
        assert data["documento_id"] is not None
        assert PlanDeCuentas.objects.filter(cuenta_contable="11050588").exists()

    def test_ignora_nit_si_cuenta_no_lo_requiere(
        self, usuario_import_saldos, setup_import_saldos
    ):
        ctx = setup_import_saldos
        tercero = TerceroFactory(activo=True)
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                [
                    ctx["cuenta_debito"].cuenta_contable,
                    "1000",
                    "D",
                    tercero.identificacion,
                    "",
                    "",
                ],
                ["31050501", "1000", "C", "", "", ""],
            ]
        )
        response = _post_importar(
            client, excel, periodo=ctx["periodo"].id, bodega=ctx["bodega"].id
        )
        data = response.data["data"]
        assert data["documento_id"] is not None

    def test_codigo_invalido_no_ofrece_crear_cuenta(
        self, usuario_import_saldos, setup_import_saldos
    ):
        ctx = setup_import_saldos
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                ["ABC", "1000", "D", "", "", ""],
                ["31050501", "1000", "C", "", "", ""],
            ]
        )
        response = _post_importar(client, excel, periodo=ctx["periodo"].id)
        data = response.data["data"]
        assert data.get("requiere_crear_cuentas") is not True
        assert data["documento_id"] is None

    def test_inconsistencia_nit_tras_crear_cuenta(
        self, usuario_import_saldos, setup_import_saldos
    ):
        ctx = setup_import_saldos
        PlanDeCuentasFactory(cuenta_contable="1", tipo_cuenta=TipoCuentaChoices.MAYOR)
        PlanDeCuentasFactory(cuenta_contable="11", tipo_cuenta=TipoCuentaChoices.MAYOR)
        PlanDeCuentasFactory(
            cuenta_contable="1105", tipo_cuenta=TipoCuentaChoices.MAYOR
        )
        PlanDeCuentasFactory(
            cuenta_contable="110505", tipo_cuenta=TipoCuentaChoices.MAYOR
        )
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                ["11050588", "1000", "D", "", "", ""],
                ["31050501", "1000", "C", "", "", ""],
            ]
        )
        cuentas_nuevas = json.dumps(
            [
                {
                    "cuenta_contable": "11050588",
                    "descripcion": "Cuenta sin tercero",
                    "requiere_nit": True,
                    "requiere_centro_costo": False,
                }
            ]
        )
        response = client.post(
            URL_IMPORTAR,
            {
                "file": excel,
                "periodo": ctx["periodo"].id,
                "cuentas_nuevas": cuentas_nuevas,
            },
            format="multipart",
        )
        data = response.data["data"]
        assert data["documento_id"] is None
        err = next(
            e for e in data["errores_detalle"] if "requiere nit" in e["error"].lower()
        )
        assert err["columna"] == "NIT tercero"
        assert not PlanDeCuentas.objects.filter(cuenta_contable="11050588").exists()

    def test_sin_permiso_puc_rechaza_cuentas_nuevas(self, setup_import_saldos, db):
        from django.contrib.auth.models import Permission

        from ewoa.users.tests.factories import UserFactory

        ctx = setup_import_saldos
        user = UserFactory()
        user.user_permissions.add(Permission.objects.get(codename="add_documentoct"))
        client = APIClient()
        client.force_authenticate(user=user)
        excel = _excel_saldos(
            [
                ["11050588", "1000", "D", "", "", ""],
                ["31050501", "1000", "C", "", "", ""],
            ]
        )
        cuentas_nuevas = json.dumps(
            [
                {
                    "cuenta_contable": "11050588",
                    "descripcion": "Caja",
                    "requiere_nit": False,
                    "requiere_centro_costo": False,
                }
            ]
        )
        response = client.post(
            URL_IMPORTAR,
            {
                "file": excel,
                "periodo": ctx["periodo"].id,
                "cuentas_nuevas": cuentas_nuevas,
            },
            format="multipart",
        )
        assert response.status_code == 403
        assert response.data["errors"][0]["code"] == "IMPSAL_020"

    def test_error_crear_puc_en_errores_detalle_por_fila(
        self, usuario_import_saldos, setup_import_saldos
    ):
        ctx = setup_import_saldos
        PlanDeCuentasFactory(cuenta_contable="1", tipo_cuenta=TipoCuentaChoices.MAYOR)
        PlanDeCuentasFactory(cuenta_contable="11", tipo_cuenta=TipoCuentaChoices.MAYOR)
        PlanDeCuentasFactory(
            cuenta_contable="1105", tipo_cuenta=TipoCuentaChoices.MAYOR
        )
        PlanDeCuentasFactory(
            cuenta_contable="110505",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            descripcion="Caja detalle bloquea hijas",
        )
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                ["11050588", "1000", "D", "", "", ""],
                ["31050501", "1000", "C", "", "", ""],
            ]
        )
        cuentas_nuevas = json.dumps(
            [
                {
                    "cuenta_contable": "11050588",
                    "descripcion": "Cuenta hija",
                    "requiere_nit": False,
                    "requiere_centro_costo": False,
                }
            ]
        )
        response = client.post(
            URL_IMPORTAR,
            {
                "file": excel,
                "periodo": ctx["periodo"].id,
                "bodega": ctx["bodega"].id,
                "cuentas_nuevas": cuentas_nuevas,
            },
            format="multipart",
        )
        assert response.status_code == 200
        data = response.data["data"]
        assert data["documento_id"] is None
        assert data["cant_con_error"] >= 1
        _assert_errores_detalle_coherentes(data["errores_detalle"])
        assert any(
            "cuenta padre" in err["error"].lower()
            and err["columna"] == "Cuenta contable"
            and err["valor"] == "11050588"
            for err in data["errores_detalle"]
        )
        assert not PlanDeCuentas.objects.filter(cuenta_contable="11050588").exists()
