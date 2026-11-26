"""Validación PATCH config y cierre restaurante."""

from datetime import date
from decimal import Decimal

import pytest
from ewoa.core.tests.factories import ConfiguracionGeneralFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import EstadoEdicionChoices
from ewoa.inventory.tests.factories import (
    DocumentoFactory,
    DocumentoItemFactory,
    TipoDocumentoFactory,
)
from ewoa.pos.models.kds import PosKdsItemInfo
from ewoa.pos.constants import (
    CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
    CONFIG_USA_PROCESO_DIARIO,
    TIPO_OPERACION_RESTAURANTE,
)
from ewoa.users.tests.factories import UserFactory
from ewoa.pos.errors.errores_proceso_diario_config import (
    ProcesoDiarioConfigConflictError,
    ProcesoDiarioConfigPermissionError,
)
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.services.proceso_diario_config_service import ProcesoDiarioConfigService
from ewoa.pos.tests.test_control_diario_service import (
    _item_en_bodega,
    _mesa_para_bodega,
)
from ewoa.inventory.tests.factories import BodegaFactory


@pytest.mark.django_db
@pytest.mark.unit
class TestProcesoDiarioConfigLote:
    @staticmethod
    def _admin():
        return UserFactory(is_staff=True, is_superuser=False)

    def test_acepta_cambio_tipo_grupo_administrador(self):
        from django.contrib.auth.models import Group

        lote = [
            {
                "configuracion": CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
                "tipo": 1,
                "valor_texto": "restaurante",
            }
        ]
        user = UserFactory(is_staff=False, is_superuser=False)
        grupo, _ = Group.objects.get_or_create(name="Administrador")
        user.groups.add(grupo)
        ProcesoDiarioConfigService.validar_actualizacion_lote(
            lote, db_alias="default", user=user
        )

    def test_rechaza_cambio_tipo_sin_admin(self):
        lote = [
            {
                "configuracion": CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
                "tipo": 1,
                "valor_texto": "restaurante",
            }
        ]
        user = UserFactory(is_staff=False, is_superuser=False)
        with pytest.raises(ProcesoDiarioConfigPermissionError):
            ProcesoDiarioConfigService.validar_actualizacion_lote(
                lote, db_alias="default", user=user
            )

    def test_rechaza_desactivar_con_dia_abierto(self):
        bodega = BodegaFactory()
        PosControlDiario.objects.create(
            fecha=date(2026, 1, 5),
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_USA_PROCESO_DIARIO,
            valor_booleano=True,
        )
        lote = [
            {
                "configuracion": CONFIG_USA_PROCESO_DIARIO,
                "tipo": 2,
                "valor_booleano": False,
            }
        ]
        with pytest.raises(ProcesoDiarioConfigConflictError) as exc:
            ProcesoDiarioConfigService.validar_actualizacion_lote(
                lote, db_alias="default", user=self._admin()
            )
        assert exc.value.detail["errors"][0]["code"] == (
            "CONFIG_PROCESO_DIARIO_DIA_ABIERTO"
        )

    def test_permite_activar_con_dia_abierto(self):
        bodega = BodegaFactory()
        PosControlDiario.objects.create(
            fecha=date(2025, 1, 5),
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        lote = [
            {
                "configuracion": CONFIG_USA_PROCESO_DIARIO,
                "tipo": 2,
                "valor_booleano": True,
            },
            {
                "configuracion": CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
                "tipo": 1,
                "valor_texto": "restaurante",
            },
        ]
        ProcesoDiarioConfigService.validar_actualizacion_lote(
            lote, db_alias="default", user=self._admin()
        )

    def test_rechaza_cambio_tipo_con_dia_abierto(self):
        bodega = BodegaFactory()
        PosControlDiario.objects.create(
            fecha=date(2026, 1, 5),
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_USA_PROCESO_DIARIO,
            valor_booleano=True,
        )
        lote = [
            {
                "configuracion": CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
                "tipo": 1,
                "valor_texto": "restaurante",
            }
        ]
        with pytest.raises(ProcesoDiarioConfigConflictError) as exc:
            ProcesoDiarioConfigService.validar_actualizacion_lote(
                lote, db_alias="default", user=self._admin()
            )
        assert exc.value.detail["errors"][0]["code"] == (
            "CONFIG_PROCESO_DIARIO_DIA_ABIERTO"
        )

    def test_permite_cambio_a_retail_con_mesa_sin_lineas(self):
        bodega = BodegaFactory()
        mesa = _mesa_para_bodega(bodega)
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA
        )
        DocumentoFactory(
            tipo_de_documento=tipo,
            mesa=mesa,
            prefijo=bodega.prefijo,
            fecha=date(2026, 1, 5),
            fecha_cierre=date(2026, 1, 5),
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
        )
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_USA_PROCESO_DIARIO,
            valor_booleano=True,
        )
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
            valor_texto=TIPO_OPERACION_RESTAURANTE,
        )
        lote = [
            {
                "configuracion": CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
                "tipo": 1,
                "valor_texto": "retail",
            }
        ]
        ProcesoDiarioConfigService.validar_actualizacion_lote(
            lote, db_alias="default", user=self._admin()
        )

    def test_rechaza_cambio_a_retail_con_mesa_abierta(self):
        bodega = BodegaFactory()
        mesa = _mesa_para_bodega(bodega)
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            mesa=mesa,
            prefijo=bodega.prefijo,
            fecha=date(2026, 1, 5),
            fecha_cierre=date(2026, 1, 5),
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
        )
        _item_en_bodega(doc, bodega)
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_USA_PROCESO_DIARIO,
            valor_booleano=True,
        )
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
            valor_texto=TIPO_OPERACION_RESTAURANTE,
        )
        lote = [
            {
                "configuracion": CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
                "tipo": 1,
                "valor_texto": "retail",
            }
        ]
        with pytest.raises(ProcesoDiarioConfigConflictError) as exc:
            ProcesoDiarioConfigService.validar_actualizacion_lote(
                lote, db_alias="default", user=self._admin()
            )
        assert exc.value.detail["errors"][0]["code"] == (
            "CONFIG_PROCESO_DIARIO_MESAS_ABIERTAS"
        )

    def test_permite_cambio_a_retail_con_kds_pendiente_en_documento_cerrado(self):
        bodega = BodegaFactory()
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            prefijo=bodega.prefijo,
            fecha=date(2026, 1, 5),
            fecha_cierre=date(2026, 1, 5),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            anulado=False,
        )
        item = DocumentoItemFactory(documento=doc, bodega=bodega)
        PosKdsItemInfo.objects.create(documento_item=item)
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_USA_PROCESO_DIARIO,
            valor_booleano=True,
        )
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
            valor_texto=TIPO_OPERACION_RESTAURANTE,
        )
        lote = [
            {
                "configuracion": CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
                "tipo": 1,
                "valor_texto": "retail",
            }
        ]
        ProcesoDiarioConfigService.validar_actualizacion_lote(
            lote, db_alias="default", user=self._admin()
        )

    def test_rechaza_cambio_a_retail_con_kds_pendiente_en_pedido_abierto(self):
        bodega = BodegaFactory()
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            prefijo=bodega.prefijo,
            fecha=date(2026, 1, 5),
            fecha_cierre=date(2026, 1, 5),
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
        )
        item = DocumentoItemFactory(documento=doc, bodega=bodega)
        PosKdsItemInfo.objects.create(documento_item=item)
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_USA_PROCESO_DIARIO,
            valor_booleano=True,
        )
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
            valor_texto=TIPO_OPERACION_RESTAURANTE,
        )
        lote = [
            {
                "configuracion": CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
                "tipo": 1,
                "valor_texto": "retail",
            }
        ]
        with pytest.raises(ProcesoDiarioConfigConflictError) as exc:
            ProcesoDiarioConfigService.validar_actualizacion_lote(
                lote, db_alias="default", user=self._admin()
            )
        err = exc.value.detail["errors"][0]
        assert err["code"] == "CONFIG_PROCESO_DIARIO_MESAS_ABIERTAS"
        assert "KDS" in err["solution"]


@pytest.mark.django_db
@pytest.mark.unit
class TestAvisosCambioConfig:
    def test_aviso_dia_abierto_y_retail(self):
        bodega = BodegaFactory()
        PosControlDiario.objects.create(
            fecha=date(2026, 3, 1),
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_USA_PROCESO_DIARIO,
            valor_booleano=True,
        )
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
            valor_texto=TIPO_OPERACION_RESTAURANTE,
        )
        avisos = ProcesoDiarioConfigService.obtener_avisos_cambio_config("default")
        codes = {a["code"] for a in avisos}
        assert "CONFIG_PROCESO_DIARIO_DIA_ABIERTO" in codes
        aviso = next(
            a for a in avisos if a["code"] == "CONFIG_PROCESO_DIARIO_DIA_ABIERTO"
        )
        assert bodega.descripcion in aviso["message"]
        assert "01/03/2026" in aviso["message"]
        assert aviso.get("detalle")

    def test_aviso_dia_abierto_indica_cada_bodega(self):
        BodegaFactory(descripcion="Principal")
        bodega_b = BodegaFactory(descripcion="Bodega PG1")
        PosControlDiario.objects.create(
            fecha=date(2026, 10, 19),
            bodega=bodega_b,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_USA_PROCESO_DIARIO,
            valor_booleano=True,
        )
        avisos = ProcesoDiarioConfigService.obtener_avisos_cambio_config("default")
        aviso = avisos[0]
        assert "Bodega PG1" in aviso["message"]
        assert "Principal" not in aviso["message"]
        assert aviso["detalle"][0]["bodega_id"] == bodega_b.id

    def test_aviso_dia_abierto_sin_proceso_diario_no_bloquea(self):
        bodega = BodegaFactory()
        PosControlDiario.objects.create(
            fecha=date(2025, 3, 1),
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        avisos = ProcesoDiarioConfigService.obtener_avisos_cambio_config("default")
        assert [a["code"] for a in avisos] == [
            "CONFIG_PROCESO_DIARIO_DIA_ABIERTO_INACTIVO"
        ]
        assert "bloquea" not in avisos[0]

    def test_sin_avisos_en_retail_sin_pendientes(self):
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_USA_PROCESO_DIARIO,
            valor_booleano=True,
        )
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
            valor_texto="retail",
        )
        avisos = ProcesoDiarioConfigService.obtener_avisos_cambio_config("default")
        assert avisos == []


@pytest.mark.django_db
@pytest.mark.unit
class TestCierreRestauranteBloqueos:
    def test_bloquea_cierre_con_mesa_abierta(self):
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_USA_PROCESO_DIARIO,
            valor_booleano=True,
        )
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
            valor_texto=TIPO_OPERACION_RESTAURANTE,
        )
        fecha_d = date(2026, 2, 1)
        bodega = BodegaFactory(prefijo="R")
        mesa = _mesa_para_bodega(bodega)
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            mesa=mesa,
            prefijo=bodega.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
        )
        _item_en_bodega(doc, bodega)
        bloqueos = ProcesoDiarioConfigService.impedimentos_cierre_restaurante(
            "default",
            bodega_id=bodega.id,
            fecha_d=fecha_d,
            prefijo_caja=bodega.prefijo,
        )
        assert any(b["code"] == "POS_REST_001" for b in bloqueos)

    def test_cierre_no_bloquea_por_mesa_de_otra_bodega(self):
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_USA_PROCESO_DIARIO,
            valor_booleano=True,
        )
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
            valor_texto=TIPO_OPERACION_RESTAURANTE,
        )
        fecha_d = date(2026, 2, 1)
        bodega_a = BodegaFactory(prefijo="A")
        bodega_b = BodegaFactory(prefijo="B")
        mesa_b = _mesa_para_bodega(bodega_b)
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            mesa=mesa_b,
            prefijo=bodega_b.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
        )
        _item_en_bodega(doc, bodega_b)
        bloqueos = ProcesoDiarioConfigService.impedimentos_cierre_restaurante(
            "default",
            bodega_id=bodega_a.id,
            fecha_d=fecha_d,
            prefijo_caja=bodega_a.prefijo,
        )
        assert not any(b["code"] == "POS_REST_001" for b in bloqueos)

    def test_cierre_no_bloquea_kds_pendiente_en_documento_ya_cerrado(self):
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_USA_PROCESO_DIARIO,
            valor_booleano=True,
        )
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
            valor_texto=TIPO_OPERACION_RESTAURANTE,
        )
        fecha_d = date(2026, 2, 1)
        bodega = BodegaFactory(prefijo="R")
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            prefijo=bodega.prefijo,
            fecha=fecha_d,
            fecha_cierre=fecha_d,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            anulado=False,
        )
        item = _item_en_bodega(doc, bodega)
        PosKdsItemInfo.objects.create(documento_item=item)
        bloqueos = ProcesoDiarioConfigService.impedimentos_cierre_restaurante(
            "default",
            bodega_id=bodega.id,
            fecha_d=fecha_d,
            prefijo_caja=bodega.prefijo,
        )
        assert not any(b["code"] == "POS_REST_002" for b in bloqueos)
