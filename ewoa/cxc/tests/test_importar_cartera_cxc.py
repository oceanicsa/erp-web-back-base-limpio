"""Tests de importación de cartera CxC."""

from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO

import pytest
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook
from rest_framework.test import APIClient

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.cxc.errors.errores_documento_interfaz_cxc import (
    DocumentoInterfazCxcSaldoInicialNoRevertibleError,
)
from ewoa.cxc.models import DocumentoCxc, ImportacionCarteraEjecucion, SaldoCxc
from ewoa.cxc.services.documento_interfaz_cxc_service import DocumentoInterfazCxcService
from ewoa.importer.models.cartera import ImportarCarteraCxc
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import (
    Documento,
    EstadoEdicionChoices,
    EstadoInterfazContabilidadChoices,
    EstadoInterfazCxcChoices,
    OrigenChoices,
)
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    CabReqTipoDocumentoChoices,
    NaturalezaChoices,
    TipoDocumentoConsecutivo,
)
from ewoa.inventory.services.importar_cartera_service import (
    OBSERVACION_SALDO_INICIAL,
    ImportarCarteraError,
    ImportarCarteraService,
)


def test_observacion_saldo_inicial_indica_importacion():
    assert OBSERVACION_SALDO_INICIAL == "Saldo Inicial — Importación"
    assert "importación" in OBSERVACION_SALDO_INICIAL.lower()


from ewoa.inventory.tests.factories import (
    BodegaFactory,
    FormaDePagoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory


def _crear_tipo_saldo_inicial_cxc():
    return TipoDocumentoFactory(
        codigo=TipoDocumentoConstants.CODIGO_TIPO_SALDO_INICIAL_CXC,
        descripcion="Saldo Inicial CxC",
        clase_documento=TipoDocumentoConstants.CLASE_SALDO_INICIAL_CXC,
        naturaleza=NaturalezaChoices.SALIDA,
        afecta_inventario=False,
        requiere_cantidad=False,
        cab_req_forma_pago=CabReqFormaPagoChoices.NO,
        cab_req_tercero=CabReqTipoDocumentoChoices.SI_REQUERIDO,
        es_documento_electronico=False,
    )


def _excel_cartera(filas):
    wb = Workbook()
    ws = wb.active
    ws.append(
        [
            "Número de factura *",
            "Fecha de factura *",
            "Fecha de vencimiento *",
            "Tercero *",
            "Saldo *",
            "Anticipos",
        ]
    )
    for fila in filas:
        ws.append(fila)
    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer


@pytest.fixture
def usuario_import_cxc(db):
    user = UserFactory()
    perm = Permission.objects.get(codename="add_documentocxc")
    user.user_permissions.add(perm)
    return user


@pytest.fixture
def setup_import_cxc(db):
    hoy = date.today()
    PeriodoFactory(anio=hoy.year, mes=hoy.month, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = _crear_tipo_saldo_inicial_cxc()
    bodega = BodegaFactory(activo=True)
    TipoDocumentoConsecutivo.objects.get_or_create(
        tipo_documento=tipo, bodega=bodega, defaults={"consecutivo": 0}
    )
    forma = FormaDePagoFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    return {"tipo": tipo, "bodega": bodega, "forma": forma, "tercero": tercero}


@pytest.mark.django_db
class TestImportarCarteraCxcService:
    def test_importar_crea_documento_cxc_y_saldo(
        self, setup_import_cxc, usuario_import_cxc
    ):
        ctx = setup_import_cxc
        vencimiento = date.today() + timedelta(days=30)
        fila = ImportarCarteraCxc(
            numero_factura="EXT-9001",
            fecha_factura=date.today(),
            fecha_vencimiento=vencimiento,
            tercero_identificacion=ctx["tercero"].identificacion,
            saldo=Decimal("250000"),
        )
        ImportarCarteraService.begin_context(
            user=usuario_import_cxc, bodega=ctx["bodega"], modulo="cxc"
        )
        try:
            documento = ImportarCarteraService.crear_desde_fila(
                fila, ImportarCarteraService.get_context()
            )
        finally:
            ImportarCarteraService.end_context()

        assert documento.observaciones == "Saldo Inicial — Importación"
        assert "importación" in documento.observaciones.lower()
        assert documento.estado_edicion == EstadoEdicionChoices.EDICION_CERRADA
        assert documento.estado_interfaz_cxc == EstadoInterfazCxcChoices.INTERFAZADO
        assert (
            documento.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.SIN_INTERFAZAR
        )
        assert documento.origen == OrigenChoices.IMPORTADO
        assert documento.documento_externo == "IMPORTACION-CXC(EXT-9001)"

        cxc = DocumentoCxc.objects.get(documento=documento)
        assert cxc.saldo == Decimal("250000")
        assert cxc.valor_factura == Decimal("250000")
        assert cxc.fecha_vencimiento == vencimiento
        assert SaldoCxc.objects.filter(
            documento=documento, saldo=Decimal("250000")
        ).exists()

    def test_anticipos_restan_del_saldo_pendiente(
        self, setup_import_cxc, usuario_import_cxc
    ):
        """Anticipos actúa como abono: valor_factura = saldo; pendiente = saldo - anticipos."""
        ctx = setup_import_cxc
        vencimiento = date.today() + timedelta(days=30)
        fila = ImportarCarteraCxc(
            numero_factura="EXT-ANT-01",
            fecha_factura=date.today(),
            fecha_vencimiento=vencimiento,
            tercero_identificacion=ctx["tercero"].identificacion,
            saldo=Decimal("1500000"),
            anticipos=Decimal("50000"),
        )
        ImportarCarteraService.begin_context(
            user=usuario_import_cxc, bodega=ctx["bodega"], modulo="cxc"
        )
        try:
            documento = ImportarCarteraService.crear_desde_fila(
                fila, ImportarCarteraService.get_context()
            )
        finally:
            ImportarCarteraService.end_context()

        cxc = DocumentoCxc.objects.get(documento=documento)
        assert documento.tot_gran_total == Decimal("1500000")
        assert cxc.valor_factura == Decimal("1500000")
        assert cxc.saldo == Decimal("1450000")
        assert SaldoCxc.objects.filter(
            documento=documento, saldo=Decimal("1450000")
        ).exists()

    def test_rechaza_anticipos_mayores_que_saldo(
        self, setup_import_cxc, usuario_import_cxc
    ):
        ctx = setup_import_cxc
        vencimiento = date.today() + timedelta(days=10)
        fila = ImportarCarteraCxc(
            numero_factura="EXT-ANT-BAD",
            fecha_factura=date.today(),
            fecha_vencimiento=vencimiento,
            tercero_identificacion=ctx["tercero"].identificacion,
            saldo=Decimal("100000"),
            anticipos=Decimal("150000"),
        )
        ImportarCarteraService.begin_context(
            user=usuario_import_cxc, bodega=ctx["bodega"], modulo="cxc"
        )
        try:
            with pytest.raises(ImportarCarteraError) as exc_info:
                ImportarCarteraService.crear_desde_fila(
                    fila, ImportarCarteraService.get_context()
                )
            assert "anticipos" in str(exc_info.value).lower()
        finally:
            ImportarCarteraService.end_context()

    def test_rechaza_saldo_cero(self, setup_import_cxc, usuario_import_cxc):
        ctx = setup_import_cxc
        vencimiento = date.today() + timedelta(days=10)
        fila = ImportarCarteraCxc(
            numero_factura="EXT-SALDO-0",
            fecha_factura=date.today(),
            fecha_vencimiento=vencimiento,
            tercero_identificacion=ctx["tercero"].identificacion,
            saldo=Decimal("0"),
        )
        ImportarCarteraService.begin_context(
            user=usuario_import_cxc, bodega=ctx["bodega"], modulo="cxc"
        )
        try:
            with pytest.raises(ImportarCarteraError) as exc_info:
                ImportarCarteraService.crear_desde_fila(
                    fila, ImportarCarteraService.get_context()
                )
            assert "mayor a cero" in str(exc_info.value).lower()
        finally:
            ImportarCarteraService.end_context()

    def test_rechaza_pendiente_cero_por_anticipos(
        self, setup_import_cxc, usuario_import_cxc
    ):
        """Si Anticipos = Saldo, el pendiente queda en 0 y no debe importarse."""
        ctx = setup_import_cxc
        vencimiento = date.today() + timedelta(days=10)
        fila = ImportarCarteraCxc(
            numero_factura="EXT-PEND-0",
            fecha_factura=date.today(),
            fecha_vencimiento=vencimiento,
            tercero_identificacion=ctx["tercero"].identificacion,
            saldo=Decimal("100000"),
            anticipos=Decimal("100000"),
        )
        ImportarCarteraService.begin_context(
            user=usuario_import_cxc, bodega=ctx["bodega"], modulo="cxc"
        )
        try:
            with pytest.raises(ImportarCarteraError) as exc_info:
                ImportarCarteraService.crear_desde_fila(
                    fila, ImportarCarteraService.get_context()
                )
            assert "pendiente" in str(exc_info.value).lower()
        finally:
            ImportarCarteraService.end_context()

    def test_rechaza_duplicado_misma_factura_tercero(
        self, setup_import_cxc, usuario_import_cxc
    ):
        ctx = setup_import_cxc
        vencimiento = date.today() + timedelta(days=15)
        fila = ImportarCarteraCxc(
            numero_factura="DUP-001",
            fecha_factura=date.today(),
            fecha_vencimiento=vencimiento,
            tercero_identificacion=ctx["tercero"].identificacion,
            saldo=Decimal("1000"),
        )
        ImportarCarteraService.begin_context(
            user=usuario_import_cxc, bodega=ctx["bodega"], modulo="cxc"
        )
        try:
            ImportarCarteraService.crear_desde_fila(
                fila, ImportarCarteraService.get_context()
            )
            with pytest.raises(Exception):
                ImportarCarteraService.crear_desde_fila(
                    fila, ImportarCarteraService.get_context()
                )
        finally:
            ImportarCarteraService.end_context()

    def test_saldo_inicial_no_permite_revertir_interfaz(
        self, setup_import_cxc, usuario_import_cxc
    ):
        ctx = setup_import_cxc
        documento = Documento.objects.create(
            tipo_de_documento=ctx["tipo"],
            prefijo=ctx["bodega"].prefijo,
            numero_documento=1,
            fecha=date.today(),
            tercero=ctx["tercero"],
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.INTERFAZADO,
            origen=OrigenChoices.IMPORTADO,
            observaciones=OBSERVACION_SALDO_INICIAL,
            anulado=False,
        )
        perm = Permission.objects.get(codename="delete_documentocxc")
        usuario_import_cxc.user_permissions.add(perm)

        with pytest.raises(DocumentoInterfazCxcSaldoInicialNoRevertibleError):
            DocumentoInterfazCxcService().revertir_interfaz(
                usuario_import_cxc, documento.id
            )


@pytest.mark.django_db
class TestImportarCarteraCxcAPI:
    def test_endpoint_importar_registra_trazabilidad(
        self, setup_import_cxc, usuario_import_cxc
    ):
        ctx = setup_import_cxc
        fecha_factura = date.today().isoformat()
        vencimiento = (date.today() + timedelta(days=20)).isoformat()
        excel_bytes = _excel_cartera(
            [
                [
                    "API-100",
                    fecha_factura,
                    vencimiento,
                    ctx["tercero"].identificacion,
                    "500000",
                    "",
                ]
            ]
        ).read()
        uploaded = SimpleUploadedFile(
            "cartera.xlsx",
            excel_bytes,
            content_type=(
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            ),
        )
        client = APIClient()
        client.force_authenticate(user=usuario_import_cxc)
        response = client.post(
            "/api/cxc/importar-cartera/importar/",
            {"file": uploaded, "bodega": ctx["bodega"].id},
            format="multipart",
        )
        assert response.status_code == 200, response.data
        assert response.data["data"]["cant_creados"] == 1, response.data
        assert ImportacionCarteraEjecucion.objects.filter(
            modulo="cxc", cant_creados=1
        ).exists()

    def test_obtener_campos_importar(self, usuario_import_cxc):
        client = APIClient()
        client.force_authenticate(user=usuario_import_cxc)
        response = client.get("/api/cxc/importar-cartera/obtener-campos-importar/")
        assert response.status_code == 200
        assert "Número de factura *" in response.data["fields"]
        assert "Fecha de factura *" in response.data["fields"]

    def test_importar_rechaza_tercero_inexistente(
        self, setup_import_cxc, usuario_import_cxc
    ):
        ctx = setup_import_cxc
        fecha_factura = date.today().isoformat()
        vencimiento = (date.today() + timedelta(days=20)).isoformat()
        excel_bytes = _excel_cartera(
            [
                [
                    "OK-200",
                    fecha_factura,
                    vencimiento,
                    ctx["tercero"].identificacion,
                    "100000",
                    "",
                ],
                [
                    "BAD-TERCERO",
                    fecha_factura,
                    vencimiento,
                    "NIT-INEXISTENTE-999",
                    "50000",
                    "",
                ],
            ]
        ).read()
        uploaded = SimpleUploadedFile(
            "cartera.xlsx",
            excel_bytes,
            content_type=(
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            ),
        )
        client = APIClient()
        client.force_authenticate(user=usuario_import_cxc)
        response = client.post(
            "/api/cxc/importar-cartera/importar/",
            {"file": uploaded, "bodega": ctx["bodega"].id},
            format="multipart",
        )

        assert response.status_code == 200, response.data
        assert response.data["data"]["cant_creados"] == 1
        errores = response.data["data"]["errores_detalle"]
        errores_tercero = [e for e in errores if e.get("columna") == "Tercero"]
        assert errores_tercero, errores
        assert "no existe tercero" in errores_tercero[0]["error"].lower()

    def test_importar_acepta_fecha_formato_dd_mm_yyyy(
        self, setup_import_cxc, usuario_import_cxc
    ):
        ctx = setup_import_cxc
        fecha_factura = "15/06/2026"
        vencimiento = "01/07/2026"
        excel_bytes = _excel_cartera(
            [
                [
                    "FECHA-DD-MM",
                    fecha_factura,
                    vencimiento,
                    ctx["tercero"].identificacion,
                    "75000",
                    "",
                ]
            ]
        ).read()
        uploaded = SimpleUploadedFile(
            "cartera.xlsx",
            excel_bytes,
            content_type=(
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            ),
        )
        client = APIClient()
        client.force_authenticate(user=usuario_import_cxc)
        response = client.post(
            "/api/cxc/importar-cartera/importar/",
            {"file": uploaded, "bodega": ctx["bodega"].id},
            format="multipart",
        )

        assert response.status_code == 200, response.data
        assert response.data["data"]["cant_creados"] == 1
        cxc = DocumentoCxc.objects.get(
            documento__documento_externo="IMPORTACION-CXC(FECHA-DD-MM)"
        )
        assert cxc.fecha_vencimiento == date(2026, 7, 1)
        assert cxc.documento.fecha == date(2026, 6, 15)

    def test_importar_usa_fecha_factura_sin_exigir_periodo_actual_abierto(
        self, setup_import_cxc, usuario_import_cxc
    ):
        ctx = setup_import_cxc
        PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.CERRADO)
        from ewoa.common.models.periodo import Periodo

        Periodo.objects.filter(anio=date.today().year, mes=date.today().month).update(
            estado=EstadoPeriodoChoices.CERRADO
        )
        fila = ImportarCarteraCxc(
            numero_factura="HIST-001",
            fecha_factura=date(2026, 6, 10),
            fecha_vencimiento=date(2026, 7, 1),
            tercero_identificacion=ctx["tercero"].identificacion,
            saldo=Decimal("99000"),
        )
        ImportarCarteraService.begin_context(
            user=usuario_import_cxc, bodega=ctx["bodega"], modulo="cxc"
        )
        try:
            documento = ImportarCarteraService.crear_desde_fila(
                fila, ImportarCarteraService.get_context()
            )
        finally:
            ImportarCarteraService.end_context()

        assert documento.fecha == date(2026, 6, 10)
        assert SaldoCxc.objects.filter(
            documento=documento, anio=2026, mes=6, saldo=Decimal("99000")
        ).exists()

    def test_importar_crea_saldo_en_periodos_cerrados_intermedios(
        self, setup_import_cxc, usuario_import_cxc
    ):
        """Sin huecos: junio–sept aunque julio/agosto estén cerrados (como fn_cxc_sync)."""
        from ewoa.common.models.periodo import Periodo

        for mes, estado in (
            (6, EstadoPeriodoChoices.CERRADO),
            (7, EstadoPeriodoChoices.CERRADO),
            (8, EstadoPeriodoChoices.CERRADO),
            (9, EstadoPeriodoChoices.ABIERTO),
        ):
            Periodo.objects.update_or_create(
                anio=2026,
                mes=mes,
                defaults={"estado": estado},
            )
        ctx = setup_import_cxc
        fila = ImportarCarteraCxc(
            numero_factura="HIST-002",
            fecha_factura=date(2026, 6, 10),
            fecha_vencimiento=date(2026, 7, 1),
            tercero_identificacion=ctx["tercero"].identificacion,
            saldo=Decimal("50000"),
        )
        ImportarCarteraService.begin_context(
            user=usuario_import_cxc, bodega=ctx["bodega"], modulo="cxc"
        )
        try:
            documento = ImportarCarteraService.crear_desde_fila(
                fila, ImportarCarteraService.get_context()
            )
        finally:
            ImportarCarteraService.end_context()

        for mes in (6, 7, 8, 9):
            assert SaldoCxc.objects.filter(
                documento=documento,
                anio=2026,
                mes=mes,
                saldo=Decimal("50000"),
            ).exists()

    def test_importar_crea_saldos_meses_calendario_sin_periodo_intermedio(
        self, setup_import_cxc, usuario_import_cxc
    ):
        """Si en catálogo solo existe septiembre, julio debe tener jul–sep sin huecos."""
        from ewoa.common.models.periodo import Periodo

        Periodo.objects.filter(anio=2026).delete()
        Periodo.objects.create(anio=2026, mes=9, estado=EstadoPeriodoChoices.ABIERTO)
        ctx = setup_import_cxc
        fila = ImportarCarteraCxc(
            numero_factura="HIST-003",
            fecha_factura=date(2026, 7, 22),
            fecha_vencimiento=date(2026, 8, 21),
            tercero_identificacion=ctx["tercero"].identificacion,
            saldo=Decimal("280000"),
        )
        ImportarCarteraService.begin_context(
            user=usuario_import_cxc, bodega=ctx["bodega"], modulo="cxc"
        )
        try:
            documento = ImportarCarteraService.crear_desde_fila(
                fila, ImportarCarteraService.get_context()
            )
        finally:
            ImportarCarteraService.end_context()

        for mes in (7, 8, 9):
            assert SaldoCxc.objects.filter(
                documento=documento,
                anio=2026,
                mes=mes,
                saldo=Decimal("280000"),
            ).exists()

    def test_reparar_huecos_saldo_cxc_importacion(
        self, setup_import_cxc, usuario_import_cxc
    ):
        from ewoa.common.models.periodo import Periodo

        Periodo.objects.filter(anio=2026).delete()
        Periodo.objects.create(anio=2026, mes=9, estado=EstadoPeriodoChoices.ABIERTO)
        ctx = setup_import_cxc
        fila = ImportarCarteraCxc(
            numero_factura="HIST-REP",
            fecha_factura=date(2026, 7, 22),
            fecha_vencimiento=date(2026, 8, 21),
            tercero_identificacion=ctx["tercero"].identificacion,
            saldo=Decimal("280000"),
        )
        ImportarCarteraService.begin_context(
            user=usuario_import_cxc, bodega=ctx["bodega"], modulo="cxc"
        )
        try:
            documento = ImportarCarteraService.crear_desde_fila(
                fila, ImportarCarteraService.get_context()
            )
        finally:
            ImportarCarteraService.end_context()

        SaldoCxc.objects.filter(documento=documento, anio=2026, mes=8).delete()
        assert not SaldoCxc.objects.filter(
            documento=documento, anio=2026, mes=8
        ).exists()

        resultado = ImportarCarteraService.reparar_huecos_saldo_cxc_importacion()
        assert resultado["documentos_afectados"] == 1
        assert resultado["filas_creadas"] == 1
        assert SaldoCxc.objects.filter(
            documento=documento, anio=2026, mes=8, saldo=Decimal("280000")
        ).exists()

    def test_importar_con_errores_genera_archivo_errores(
        self, setup_import_cxc, usuario_import_cxc, monkeypatch
    ):
        ctx = setup_import_cxc
        fecha_factura = date.today().isoformat()
        vencimiento = (date.today() + timedelta(days=20)).isoformat()
        excel_bytes = _excel_cartera(
            [
                [
                    "OK-100",
                    fecha_factura,
                    vencimiento,
                    ctx["tercero"].identificacion,
                    "100000",
                    "",
                ],
                ["BAD-100", fecha_factura, vencimiento, "NIT-INEXISTENTE", "50000", ""],
            ]
        ).read()
        uploaded = SimpleUploadedFile(
            "cartera.xlsx",
            excel_bytes,
            content_type=(
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            ),
        )
        monkeypatch.setattr(
            "ewoa.importer.utils.s3_error_reports.generate_error_report_s3",
            lambda errores, nombre: "https://s3.example/errores.xlsx",
        )

        client = APIClient()
        client.force_authenticate(user=usuario_import_cxc)
        response = client.post(
            "/api/cxc/importar-cartera/importar/",
            {"file": uploaded, "bodega": ctx["bodega"].id},
            format="multipart",
        )

        assert response.status_code == 200, response.data
        assert response.data["data"]["cant_creados"] == 1
        assert response.data["data"]["cant_con_error"] >= 1
        assert (
            response.data["data"]["archivo_errores"]
            == "https://s3.example/errores.xlsx"
        )
        assert len(response.data["data"]["errores_detalle"]) >= 1
