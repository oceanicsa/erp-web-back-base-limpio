"""Pruebas del informe balance de prueba."""

import os
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from django.contrib.auth.models import Permission
from django.http import QueryDict

from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.services.balance_prueba_excel_service import (
    BalancePruebaExcelService,
)
from ewoa.contabilidad.services.balance_prueba_service import (
    BalancePruebaService,
    ClaseBalancePrueba,
    PresentacionBalancePrueba,
)
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    DocumentoCtItemFactory,
    PlanDeCuentasFactory,
)
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/informe/balance-prueba/"
MUESTRAS_DIR = (
    Path(__file__).resolve().parents[3] / "tmp" / "informes_muestra" / "balance_prueba"
)


def _guardar_muestras() -> bool:
    return os.environ.get("GUARDAR_INFORMES_MUESTRA", "").strip().lower() in (
        "1",
        "true",
        "yes",
        "si",
        "sí",
    )


def _escribir_muestra(path: Path, contenido: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(contenido)
    return path


def _mock_request(user, params: dict):
    request = MagicMock()
    request.user = user
    request.build_absolute_uri = lambda path="/": f"http://testserver{path}"
    qd = QueryDict(mutable=True)
    for key, value in params.items():
        qd[key] = str(value)
    request.query_params = qd
    return request


def _crear_datos_balance_prueba(admin=None):
    from ewoa.users.tests.factories import UserFactory

    usuario = admin or UserFactory()
    PeriodoFactory(anio=2026, mes=1)
    raiz = PlanDeCuentasFactory(
        cuenta_contable="9",
        descripcion="Cuenta prueba BP",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
    )
    detalle = PlanDeCuentasFactory(
        cuenta_contable="91010101",
        descripcion="Caja prueba BP",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=raiz,
    )
    doc_apertura = DocumentoCtFactory(
        anio=2025,
        mes=12,
        fecha_texto="2025-12-31",
        usuario=usuario,
    )
    DocumentoCtItemFactory(
        documento=doc_apertura,
        cuenta_contable=detalle,
        valor_movimiento=Decimal("1000"),
        debito_credito="D",
    )
    doc_periodo = DocumentoCtFactory(
        anio=2026,
        mes=1,
        fecha_texto="2026-01-15",
        usuario=usuario,
    )
    DocumentoCtItemFactory(
        documento=doc_periodo,
        cuenta_contable=detalle,
        valor_movimiento=Decimal("500"),
        debito_credito="D",
    )
    DocumentoCtItemFactory(
        documento=doc_periodo,
        cuenta_contable=detalle,
        valor_movimiento=Decimal("200"),
        debito_credito="C",
    )
    return raiz, detalle


def _error_code(response):
    return response.data["errors"][0]["code"]


def _params_base(**extra):
    base = {
        "periodo_inicial[anio]": 2026,
        "periodo_inicial[mes]": 1,
        "periodo_final[anio]": 2026,
        "periodo_final[mes]": 1,
        "presentacion": PresentacionBalancePrueba.TODAS,
    }
    base.update(extra)
    return base


def _grant_view_plandecuentas(user):
    perm = Permission.objects.get(
        codename="view_plandecuentas",
        content_type__app_label="contabilidad",
        content_type__model="plandecuentas",
    )
    user.user_permissions.add(perm)


@pytest.mark.django_db
class TestBalancePruebaPermisos:
    def test_sin_permiso(self, api_client):
        user = UserFactory()
        PeriodoFactory(anio=2026, mes=1)
        api_client.force_authenticate(user=user)

        response = api_client.get(URL, _params_base())

        assert response.status_code == 403
        assert _error_code(response) == "INFCTFINAN_001"


@pytest.mark.django_db
class TestBalancePruebaValidaciones:
    def test_presentacion_requerida(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        PeriodoFactory(anio=2026, mes=1)

        params = _params_base()
        del params["presentacion"]
        response = api_client.get(URL, params)

        assert response.status_code == 400
        assert _error_code(response) == "INFCTFINAN_004"

    def test_periodo_no_existe(self, api_client, admin):
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            URL,
            _params_base(
                **{
                    "periodo_inicial[anio]": 2099,
                    "periodo_inicial[mes]": 1,
                    "periodo_final[anio]": 2099,
                    "periodo_final[mes]": 1,
                }
            ),
        )

        assert response.status_code == 404
        assert _error_code(response) == "PER_003"


@pytest.mark.django_db
class TestBalancePruebaOk:
    def _crear_estructura(self, admin=None):
        return _crear_datos_balance_prueba(admin)

    def test_consulta_json_totales(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        self._crear_estructura(admin)

        response = api_client.get(
            URL, _params_base(presentacion=PresentacionBalancePrueba.TODAS, clase="9")
        )

        assert response.status_code == 200
        raiz = next(f for f in response.data["data"]["filas"] if f["cuenta"] == "9")
        assert raiz["saldo_anterior"] == 1000.0
        assert raiz["debitos"] == 500.0
        assert raiz["creditos"] == 200.0
        assert raiz["saldo_final"] == 1300.0

    def test_presentacion_solo_mayores(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        self._crear_estructura(admin)

        response = api_client.get(
            URL,
            _params_base(presentacion=PresentacionBalancePrueba.MAYORES, clase="9"),
        )

        assert response.status_code == 200
        filas = response.data["data"]["filas"]
        raiz = next(f for f in filas if f["cuenta"] == "9")
        assert raiz["saldo_final"] == 1300.0

    def test_presentacion_nivel(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        self._crear_estructura(admin)

        response = api_client.get(
            URL,
            _params_base(
                presentacion=f"{PresentacionBalancePrueba.NIVEL}2",
                clase="9",
            ),
        )

        assert response.status_code == 200
        assert response.data["data"]["presentacion"] == "N2"

    def test_oculta_saldos_cero(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        PeriodoFactory(anio=2026, mes=1)
        PlanDeCuentasFactory(
            cuenta_contable="2",
            descripcion="Pasivo",
            tipo_cuenta=TipoCuentaChoices.MAYOR,
        )

        response = api_client.get(
            URL,
            _params_base(
                presentacion=PresentacionBalancePrueba.MAYORES,
                mostrar_saldos_cero="false",
            ),
        )

        assert response.status_code == 200
        assert response.data["data"]["filas"] == []

    def test_pdf(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        self._crear_estructura(admin)

        response = api_client.get(URL, _params_base(imprimir="true"))

        assert response.status_code == 200
        assert response["Content-Type"] == "application/pdf"

    def test_excel(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        self._crear_estructura(admin)

        response = api_client.get(URL, _params_base(excel="true"))

        assert response.status_code == 200
        assert "spreadsheetml" in response["Content-Type"]

    def test_usuario_con_permiso_explicito(self, api_client):
        user = UserFactory()
        _grant_view_plandecuentas(user)
        PeriodoFactory(anio=2026, mes=1)
        api_client.force_authenticate(user=user)

        response = api_client.get(URL, _params_base())

        assert response.status_code == 200


@pytest.mark.django_db
class TestBalancePruebaIntegridadDescuadrados:
    """
    Regla contable del informe:

    - ``clase=T`` (todo el PUC): ``diferencia_debitos_creditos`` es 0 solo si
      todos los comprobantes del rango están cuadrados (Σ débitos = Σ créditos).
    - ``clase=1..9``: la diferencia puede ser ≠ 0 aun con libros cuadrados, porque
      la contrapartida vive en otra clase (p. ej. gasto D vs banco C).
    """

    def _estructura_dos_clases(self, admin):
        PeriodoFactory(anio=2026, mes=3)
        activo = PlanDeCuentasFactory(
            cuenta_contable="1",
            descripcion="Activo",
            tipo_cuenta=TipoCuentaChoices.MAYOR,
            cuenta_padre=None,
        )
        banco = PlanDeCuentasFactory(
            cuenta_contable="110505",
            descripcion="Banco integridad BP",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_padre=activo,
        )
        costos = PlanDeCuentasFactory(
            cuenta_contable="6",
            descripcion="Costos",
            tipo_cuenta=TipoCuentaChoices.MAYOR,
            cuenta_padre=None,
        )
        gasto = PlanDeCuentasFactory(
            cuenta_contable="61359505",
            descripcion="Costo venta integridad BP",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_padre=costos,
        )
        return banco, gasto

    def test_clase_todas_sin_diferencia_cuando_documentos_cuadrados(
        self, api_client, admin
    ):
        api_client.force_authenticate(user=admin)
        banco, gasto = self._estructura_dos_clases(admin)
        doc = DocumentoCtFactory(
            anio=2026,
            mes=3,
            fecha_texto="2026-03-10",
            usuario=admin,
        )
        DocumentoCtItemFactory(
            documento=doc,
            numero_item=1,
            cuenta_contable=gasto,
            valor_movimiento=Decimal("1000"),
            debito_credito="D",
        )
        DocumentoCtItemFactory(
            documento=doc,
            numero_item=2,
            cuenta_contable=banco,
            valor_movimiento=Decimal("1000"),
            debito_credito="C",
        )

        response = api_client.get(
            URL,
            _params_base(
                **{
                    "periodo_inicial[anio]": 2026,
                    "periodo_inicial[mes]": 3,
                    "periodo_final[anio]": 2026,
                    "periodo_final[mes]": 3,
                    "clase": ClaseBalancePrueba.TODAS,
                }
            ),
        )

        assert response.status_code == 200
        assert response.data["data"]["totales"]["diferencia_debitos_creditos"] == 0.0

    def test_clase_todas_diferencia_igual_suma_descuadres_documento(
        self, api_client, admin
    ):
        api_client.force_authenticate(user=admin)
        banco, _gasto = self._estructura_dos_clases(admin)
        doc = DocumentoCtFactory(
            anio=2026,
            mes=3,
            fecha_texto="2026-03-11",
            usuario=admin,
        )
        DocumentoCtItemFactory(
            documento=doc,
            numero_item=1,
            cuenta_contable=banco,
            valor_movimiento=Decimal("500"),
            debito_credito="D",
        )

        response = api_client.get(
            URL,
            _params_base(
                **{
                    "periodo_inicial[anio]": 2026,
                    "periodo_inicial[mes]": 3,
                    "periodo_final[anio]": 2026,
                    "periodo_final[mes]": 3,
                    "clase": ClaseBalancePrueba.TODAS,
                }
            ),
        )

        assert response.status_code == 200
        assert response.data["data"]["totales"]["diferencia_debitos_creditos"] == 500.0

    def test_clase_parcial_puede_tener_diferencia_con_documentos_cuadrados(
        self, api_client, admin
    ):
        api_client.force_authenticate(user=admin)
        banco, gasto = self._estructura_dos_clases(admin)
        doc = DocumentoCtFactory(
            anio=2026,
            mes=3,
            fecha_texto="2026-03-12",
            usuario=admin,
        )
        DocumentoCtItemFactory(
            documento=doc,
            numero_item=1,
            cuenta_contable=gasto,
            valor_movimiento=Decimal("1000"),
            debito_credito="D",
        )
        DocumentoCtItemFactory(
            documento=doc,
            numero_item=2,
            cuenta_contable=banco,
            valor_movimiento=Decimal("1000"),
            debito_credito="C",
        )

        params_marzo = {
            "periodo_inicial[anio]": 2026,
            "periodo_inicial[mes]": 3,
            "periodo_final[anio]": 2026,
            "periodo_final[mes]": 3,
        }
        response_todas = api_client.get(
            URL,
            _params_base(**params_marzo, clase=ClaseBalancePrueba.TODAS),
        )
        response_clase6 = api_client.get(
            URL,
            _params_base(**params_marzo, clase="6"),
        )

        assert response_todas.status_code == 200
        assert response_clase6.status_code == 200
        assert (
            response_todas.data["data"]["totales"]["diferencia_debitos_creditos"] == 0.0
        )
        assert (
            response_clase6.data["data"]["totales"]["diferencia_debitos_creditos"]
            == 1000.0
        )


@pytest.mark.django_db
class TestBalancePruebaVerificacionPatrimonial:
    def _estructura_patrimonial(self):
        PeriodoFactory(anio=2026, mes=6)
        activo = PlanDeCuentasFactory(
            cuenta_contable="1",
            descripcion="Activo",
            tipo_cuenta=TipoCuentaChoices.MAYOR,
            cuenta_padre=None,
        )
        pasivo = PlanDeCuentasFactory(
            cuenta_contable="2",
            descripcion="Pasivo",
            tipo_cuenta=TipoCuentaChoices.MAYOR,
            cuenta_padre=None,
        )
        patrimonio = PlanDeCuentasFactory(
            cuenta_contable="3",
            descripcion="Patrimonio",
            tipo_cuenta=TipoCuentaChoices.MAYOR,
            cuenta_padre=None,
        )
        det_a = PlanDeCuentasFactory(
            cuenta_contable="110505",
            descripcion="Activo detalle BP",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_padre=activo,
        )
        det_p = PlanDeCuentasFactory(
            cuenta_contable="210505",
            descripcion="Pasivo detalle BP",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_padre=pasivo,
        )
        det_pat = PlanDeCuentasFactory(
            cuenta_contable="310505",
            descripcion="Patrimonio detalle BP",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_padre=patrimonio,
        )
        return det_a, det_p, det_pat

    def test_verificacion_cuadrada_activo_menos_pasivo_igual_patrimonio(
        self, api_client, admin
    ):
        api_client.force_authenticate(user=admin)
        det_a, det_p, det_pat = self._estructura_patrimonial()
        doc = DocumentoCtFactory(
            anio=2026,
            mes=6,
            fecha_texto="2026-06-15",
            usuario=admin,
        )
        DocumentoCtItemFactory(
            documento=doc,
            numero_item=1,
            cuenta_contable=det_a,
            valor_movimiento=Decimal("1500"),
            debito_credito="D",
        )
        DocumentoCtItemFactory(
            documento=doc,
            numero_item=2,
            cuenta_contable=det_p,
            valor_movimiento=Decimal("500"),
            debito_credito="C",
        )
        DocumentoCtItemFactory(
            documento=doc,
            numero_item=3,
            cuenta_contable=det_pat,
            valor_movimiento=Decimal("1000"),
            debito_credito="C",
        )

        response = api_client.get(
            URL,
            _params_base(
                **{
                    "periodo_inicial[anio]": 2026,
                    "periodo_inicial[mes]": 6,
                    "periodo_final[anio]": 2026,
                    "periodo_final[mes]": 6,
                    "clase": ClaseBalancePrueba.TODAS,
                }
            ),
        )

        assert response.status_code == 200
        verificacion = response.data["data"]["verificacion_patrimonial"]
        assert verificacion["cuadrado"] is True
        assert verificacion["estado"] == "CUADRADO"
        assert verificacion["verificacion_activo_menos_pasivo"] == 1000.0
        assert verificacion["patrimonio_mas_utilidad"] == 1000.0
        assert verificacion["patrimonio"] == 1000.0
        assert verificacion["utilidad"] == 0.0
        assert verificacion["diferencia"] == 0.0
        assert verificacion["libros"]["cuadrado"] is True
        assert verificacion["libros"]["estado"] == "CUADRADO"

    def test_verificacion_cuadrada_incluye_utilidad_periodo(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        PeriodoFactory(anio=2026, mes=7)
        activo = PlanDeCuentasFactory(
            cuenta_contable="1",
            descripcion="Activo",
            tipo_cuenta=TipoCuentaChoices.MAYOR,
            cuenta_padre=None,
        )
        pasivo = PlanDeCuentasFactory(
            cuenta_contable="2",
            descripcion="Pasivo",
            tipo_cuenta=TipoCuentaChoices.MAYOR,
            cuenta_padre=None,
        )
        gastos = PlanDeCuentasFactory(
            cuenta_contable="5",
            descripcion="Gastos",
            tipo_cuenta=TipoCuentaChoices.MAYOR,
            cuenta_padre=None,
        )
        det_a = PlanDeCuentasFactory(
            cuenta_contable="110505",
            descripcion="Activo util BP",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_padre=activo,
        )
        det_p = PlanDeCuentasFactory(
            cuenta_contable="210505",
            descripcion="Pasivo util BP",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_padre=pasivo,
        )
        det_g = PlanDeCuentasFactory(
            cuenta_contable="510505",
            descripcion="Gasto util BP",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_padre=gastos,
        )
        doc = DocumentoCtFactory(
            anio=2026,
            mes=7,
            fecha_texto="2026-07-15",
            usuario=admin,
        )
        DocumentoCtItemFactory(
            documento=doc,
            numero_item=1,
            cuenta_contable=det_g,
            valor_movimiento=Decimal("800"),
            debito_credito="D",
        )
        DocumentoCtItemFactory(
            documento=doc,
            numero_item=2,
            cuenta_contable=det_a,
            valor_movimiento=Decimal("500"),
            debito_credito="D",
        )
        DocumentoCtItemFactory(
            documento=doc,
            numero_item=3,
            cuenta_contable=det_p,
            valor_movimiento=Decimal("1300"),
            debito_credito="C",
        )

        response = api_client.get(
            URL,
            _params_base(
                **{
                    "periodo_inicial[anio]": 2026,
                    "periodo_inicial[mes]": 7,
                    "periodo_final[anio]": 2026,
                    "periodo_final[mes]": 7,
                    "clase": ClaseBalancePrueba.TODAS,
                }
            ),
        )

        assert response.status_code == 200
        verificacion = response.data["data"]["verificacion_patrimonial"]
        assert verificacion["cuadrado"] is True
        assert verificacion["utilidad"] == -800.0
        assert verificacion["verificacion_activo_menos_pasivo"] == -800.0
        assert verificacion["patrimonio_mas_utilidad"] == -800.0

    def test_verificacion_descuadrada_muestra_diferencia(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        det_a, _, det_pat = self._estructura_patrimonial()
        doc = DocumentoCtFactory(
            anio=2026,
            mes=6,
            fecha_texto="2026-06-20",
            usuario=admin,
        )
        DocumentoCtItemFactory(
            documento=doc,
            numero_item=1,
            cuenta_contable=det_a,
            valor_movimiento=Decimal("100000"),
            debito_credito="D",
        )
        DocumentoCtItemFactory(
            documento=doc,
            numero_item=2,
            cuenta_contable=det_pat,
            valor_movimiento=Decimal("95000"),
            debito_credito="C",
        )

        response = api_client.get(
            URL,
            _params_base(
                **{
                    "periodo_inicial[anio]": 2026,
                    "periodo_inicial[mes]": 6,
                    "periodo_final[anio]": 2026,
                    "periodo_final[mes]": 6,
                    "clase": ClaseBalancePrueba.TODAS,
                }
            ),
        )

        assert response.status_code == 200
        verificacion = response.data["data"]["verificacion_patrimonial"]
        assert verificacion["cuadrado"] is False
        assert verificacion["estado"] == "DESCUADRADO"
        assert verificacion["verificacion_activo_menos_pasivo"] == 100000.0
        assert verificacion["patrimonio_mas_utilidad"] == 95000.0
        assert verificacion["patrimonio"] == 95000.0
        assert verificacion["diferencia"] == 5000.0
        assert verificacion["libros"]["cuadrado"] is False
        assert verificacion["libros"]["cantidad_documentos_descuadrados"] == 1
        assert verificacion["libros"]["diferencia_debitos_creditos"] == 5000.0


@pytest.mark.django_db
class TestBalancePruebaMovimientosVigentes:
    def test_excluye_movimiento_con_documento_inventario_anulado(
        self, api_client, admin
    ):
        from ewoa.inventory.tests.factories import DocumentoFactory

        PeriodoFactory(anio=2026, mes=1)
        raiz = PlanDeCuentasFactory(
            cuenta_contable="8",
            descripcion="Cuenta BP anulado inv",
            tipo_cuenta=TipoCuentaChoices.MAYOR,
        )
        detalle = PlanDeCuentasFactory(
            cuenta_contable="81010101",
            descripcion="Detalle BP anulado inv",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_padre=raiz,
        )
        doc_inv = DocumentoFactory(anulado=True)
        doc_ct = DocumentoCtFactory(
            anio=2026,
            mes=1,
            fecha_texto="2026-01-10",
            usuario=admin,
            documento_inv_origen=doc_inv,
        )
        DocumentoCtItemFactory(
            documento=doc_ct,
            cuenta_contable=detalle,
            valor_movimiento=Decimal("750"),
            debito_credito="D",
        )

        api_client.force_authenticate(user=admin)
        response = api_client.get(
            URL,
            _params_base(
                presentacion=PresentacionBalancePrueba.TODAS,
                clase="8",
            ),
        )

        assert response.status_code == 200
        assert response.data["data"]["filas"] == []


@pytest.mark.django_db
@pytest.mark.informe_muestra
class TestBalancePruebaExportMuestras:
    """Genera PDF y Excel en tmp/informes_muestra/balance_prueba/."""

    @pytest.mark.skipif(
        not _guardar_muestras(),
        reason="Defina GUARDAR_INFORMES_MUESTRA=1 para escribir muestras en tmp/",
    )
    def test_guardar_pdf_y_excel_muestra(self):
        user = UserFactory()
        _grant_view_plandecuentas(user)
        _crear_datos_balance_prueba(user)

        params = {
            "periodo_inicial[anio]": 2026,
            "periodo_inicial[mes]": 1,
            "periodo_final[anio]": 2026,
            "periodo_final[mes]": 1,
            "presentacion": PresentacionBalancePrueba.TODAS,
            "clase": "9",
        }
        request = _mock_request(user, params)

        pdf_response = BalancePruebaService.generar_pdf(request)
        pdf_path = _escribir_muestra(
            MUESTRAS_DIR / "balance_prueba_T.pdf",
            b"".join(pdf_response.streaming_content),
        )
        assert pdf_path.stat().st_size > 0

        excel_response = BalancePruebaExcelService.export_excel(request)
        excel_path = _escribir_muestra(
            MUESTRAS_DIR / "balance_prueba_T.xlsx",
            excel_response.content,
        )
        assert excel_path.stat().st_size > 0
