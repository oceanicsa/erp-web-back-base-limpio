"""
Pruebas unitarias para los modelos Documento y DocumentoImpresion.
"""

import time
from datetime import date

import pytest
from django.db import IntegrityError

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import (
    PeriodoFactory,
    TerceroFactory,
    VendedoresFactory,
)
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoImpresion,
    EstadoEdicionChoices,
    OrigenChoices,
)
from ewoa.inventory.models.tipo_documento import (
    CabReqTipoDocumentoChoices,
    TipoDocumentoConsecutivo,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    CiudadFactory,
    DocumentoFactory,
    DocumentoImpresionFactory,
    FormaDePagoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory


@pytest.mark.django_db
class TestDocumento:
    """
    Pruebas unitarias para el modelo Documento.
    """

    def _create_test_object(self, **kwargs):
        """
        Crear un objeto de prueba con valores por defecto.
        """
        return DocumentoFactory(**kwargs)

    # ========== Pruebas de Campos Requeridos ==========

    @pytest.mark.field
    def test_tipo_de_documento_required(self):
        """
        Prueba que tipo_de_documento es requerido.
        """
        with pytest.raises(Exception):
            Documento.objects.create(
                prefijo="FV",
                numero_documento=1,
                fecha=date(2024, 1, 1),
            )

    @pytest.mark.field
    def test_prefijo_not_blank(self):
        """
        Prueba que prefijo no puede estar vacío.
        """
        tipo_doc = TipoDocumentoFactory()
        documento = Documento.objects.create(
            tipo_de_documento=tipo_doc,
            prefijo="FV",
            numero_documento=1,
            fecha=date(2024, 1, 1),
        )
        assert documento.prefijo == "FV"
        assert documento.prefijo != ""

    @pytest.mark.field
    def test_numero_documento_required(self):
        """
        Prueba que numero_documento es requerido.
        """
        tipo_doc = TipoDocumentoFactory()
        with pytest.raises(Exception):
            Documento.objects.create(
                tipo_de_documento=tipo_doc,
                prefijo="FV",
                fecha=date(2024, 1, 1),
            )

    @pytest.mark.field
    def test_fecha_required(self):
        """
        Prueba que fecha es requerido.
        """
        tipo_doc = TipoDocumentoFactory()
        with pytest.raises(Exception):
            Documento.objects.create(
                tipo_de_documento=tipo_doc,
                prefijo="FV",
                numero_documento=1,
            )

    # ========== Pruebas de Campos Opcionales ==========

    @pytest.mark.field
    def test_documento_externo_optional(self):
        """
        Prueba que documento_externo es opcional.
        """
        documento = self._create_test_object(documento_externo=None)
        assert documento.documento_externo is None

    @pytest.mark.field
    def test_tercero_optional(self):
        """
        Prueba que tercero es opcional.
        """
        documento = self._create_test_object(tercero=None)
        assert documento.tercero is None

    @pytest.mark.field
    def test_direccion_despacho_optional(self):
        """
        Prueba que direccion_despacho es opcional.
        """
        documento = self._create_test_object(direccion_despacho=None)
        assert documento.direccion_despacho is None

    @pytest.mark.field
    def test_despacho_direccion_optional(self):
        """
        Prueba que despacho_direccion es opcional.
        """
        documento = self._create_test_object(despacho_direccion=None)
        assert documento.despacho_direccion is None

    @pytest.mark.field
    def test_despacho_ciudad_optional(self):
        """
        Prueba que despacho_ciudad es opcional.
        """
        documento = self._create_test_object(despacho_ciudad=None)
        assert documento.despacho_ciudad is None

    @pytest.mark.field
    def test_forma_de_pago_optional(self):
        """
        Prueba que forma_de_pago es opcional.
        """
        documento = self._create_test_object(forma_de_pago=None)
        assert documento.forma_de_pago is None

    @pytest.mark.field
    def test_vendedor_optional(self):
        """
        Prueba que vendedor es opcional.
        """
        documento = self._create_test_object(vendedor=None)
        assert documento.vendedor is None

    @pytest.mark.field
    def test_orden_de_compra_optional(self):
        """
        Prueba que orden_de_compra es opcional.
        """
        documento = self._create_test_object(orden_de_compra=None)
        assert documento.orden_de_compra is None

    @pytest.mark.field
    def test_observaciones_optional(self):
        """
        Prueba que observaciones es opcional.
        """
        documento = self._create_test_object(observaciones=None)
        assert documento.observaciones is None

    @pytest.mark.field
    def test_usuario_optional(self):
        """
        Prueba que usuario es opcional.
        """
        documento = self._create_test_object(usuario=None)
        assert documento.usuario is None

    # ========== Pruebas de Valores por Defecto ==========

    @pytest.mark.field
    def test_estado_edicion_default_value(self):
        """
        Prueba que estado_edicion tiene valor por defecto EN_EDICION.
        """
        documento = self._create_test_object()
        assert documento.estado_edicion == EstadoEdicionChoices.EN_EDICION

    @pytest.mark.field
    def test_anulado_default_value(self):
        """
        Prueba que anulado tiene valor por defecto False.
        """
        documento = self._create_test_object()
        assert documento.anulado is False

    @pytest.mark.field
    def test_origen_default_value(self):
        """
        Prueba que origen tiene valor por defecto NA.
        """
        documento = self._create_test_object(origen=None)
        assert documento.origen == OrigenChoices.NA or documento.origen is None

    # ========== Pruebas de Validaciones de Campos ==========

    @pytest.mark.validation
    def test_prefijo_max_length(self):
        """
        Prueba que prefijo tiene longitud máxima de 5.
        """
        documento = self._create_test_object()
        assert len(documento.prefijo) <= 5

    @pytest.mark.validation
    def test_documento_externo_max_length(self):
        """
        Prueba que documento_externo tiene longitud máxima de 50.
        """
        documento = self._create_test_object(documento_externo="X" * 50)
        assert len(documento.documento_externo) == 50

    @pytest.mark.validation
    def test_despacho_direccion_max_length(self):
        """
        Prueba que despacho_direccion tiene longitud máxima de 150.
        """
        documento = self._create_test_object(despacho_direccion="X" * 150)
        assert len(documento.despacho_direccion) == 150

    @pytest.mark.validation
    def test_orden_de_compra_max_length(self):
        """
        Prueba que orden_de_compra tiene longitud máxima de 50.
        """
        documento = self._create_test_object(orden_de_compra="X" * 50)
        assert len(documento.orden_de_compra) == 50

    # ========== Pruebas de Choices ==========

    @pytest.mark.field
    def test_estado_edicion_choices(self):
        """
        Prueba que estado_edicion acepta valores válidos.
        """
        documento1 = self._create_test_object(
            estado_edicion=EstadoEdicionChoices.EN_EDICION
        )
        documento2 = self._create_test_object(
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA
        )

        assert documento1.estado_edicion == EstadoEdicionChoices.EN_EDICION
        assert documento2.estado_edicion == EstadoEdicionChoices.EDICION_CERRADA

    @pytest.mark.field
    def test_origen_choices(self):
        """
        Prueba que origen acepta valores válidos.
        """
        documento1 = self._create_test_object(origen=OrigenChoices.NA)
        documento2 = self._create_test_object(origen=OrigenChoices.DIGITADO)
        documento3 = self._create_test_object(origen=OrigenChoices.DUPLICADO)
        documento4 = self._create_test_object(origen=OrigenChoices.IMPORTADO)

        assert documento1.origen == OrigenChoices.NA
        assert documento2.origen == OrigenChoices.DIGITADO
        assert documento3.origen == OrigenChoices.DUPLICADO
        assert documento4.origen == OrigenChoices.IMPORTADO

    # ========== Pruebas de Relaciones ForeignKey ==========

    @pytest.mark.relationship
    def test_tipo_de_documento_foreign_key(self):
        """
        Prueba la relación con TipoDocumento.
        """
        tipo_doc = TipoDocumentoFactory()
        documento = self._create_test_object(tipo_de_documento=tipo_doc)

        assert documento.tipo_de_documento == tipo_doc
        assert hasattr(documento.tipo_de_documento, "codigo")

    @pytest.mark.relationship
    def test_tercero_foreign_key(self):
        """
        Prueba la relación con Tercero.
        """
        tercero = TerceroFactory()
        documento = self._create_test_object(tercero=tercero)

        assert documento.tercero == tercero
        assert hasattr(documento.tercero, "identificacion")

    @pytest.mark.relationship
    def test_despacho_ciudad_foreign_key(self):
        """
        Prueba la relación con Ciudad.
        """
        ciudad = CiudadFactory()
        documento = self._create_test_object(despacho_ciudad=ciudad)

        assert documento.despacho_ciudad == ciudad
        assert hasattr(documento.despacho_ciudad, "descripcion")

    @pytest.mark.relationship
    def test_forma_de_pago_foreign_key(self):
        """
        Prueba la relación con FormaDePago.
        """
        forma_pago = FormaDePagoFactory()
        documento = self._create_test_object(forma_de_pago=forma_pago)

        assert documento.forma_de_pago == forma_pago
        assert hasattr(documento.forma_de_pago, "descripcion")

    @pytest.mark.relationship
    def test_vendedor_foreign_key(self):
        """
        Prueba la relación con Vendedor.
        """
        vendedor = VendedoresFactory()
        documento = self._create_test_object(vendedor=vendedor)

        assert documento.vendedor == vendedor
        assert hasattr(documento.vendedor, "nombre")

    # ========== Pruebas de Representaciones ==========

    @pytest.mark.method
    def test_str_representation(self):
        """
        Prueba la representación string del modelo.
        """
        tipo_doc = TipoDocumentoFactory(codigo="FV")
        documento = self._create_test_object(
            tipo_de_documento=tipo_doc,
            prefijo="FV",
            numero_documento=123,
        )

        expected_str = "FV - FV - 123"
        assert str(documento) == expected_str

    @pytest.mark.method
    def test_repr_representation(self):
        """
        Prueba la representación repr del modelo.
        """
        tipo_doc = TipoDocumentoFactory(codigo="FV")
        documento = self._create_test_object(
            tipo_de_documento=tipo_doc,
            prefijo="FV",
            numero_documento=123,
        )

        assert "Documento(" in repr(documento)
        assert "tipo_de_documento=FV" in repr(documento)
        assert "prefijo=FV" in repr(documento)
        assert "numero_documento=123" in repr(documento)

    @pytest.mark.method
    def test_display_name_property(self):
        """
        Prueba la propiedad display_name.
        """
        tipo_doc = TipoDocumentoFactory(codigo="FV")
        documento = self._create_test_object(
            tipo_de_documento=tipo_doc,
            prefijo="FV",
            numero_documento=123,
        )

        assert documento.display_name == str(documento)

    # ========== Pruebas de Metadatos ==========

    @pytest.mark.meta
    def test_meta_ordering(self):
        """
        Prueba el ordenamiento por defecto.
        """
        from datetime import date

        doc1 = self._create_test_object(fecha=date(2024, 1, 1))
        doc2 = self._create_test_object(fecha=date(2024, 1, 3))
        doc3 = self._create_test_object(fecha=date(2024, 1, 2))

        documentos = list(Documento.objects.all())
        # Debería ordenarse por fecha descendente
        assert documentos[0].fecha >= documentos[1].fecha
        assert documentos[1].fecha >= documentos[2].fecha

    @pytest.mark.meta
    def test_db_table_name(self):
        """
        Prueba el nombre de la tabla en la base de datos.
        """
        assert Documento._meta.db_table == "inm_documento"

    @pytest.mark.meta
    def test_verbose_names(self):
        """
        Prueba los nombres verbose del modelo.
        """
        assert Documento._meta.verbose_name == "documento"
        assert Documento._meta.verbose_name_plural == "documentos"

    @pytest.mark.meta
    def test_app_label(self):
        """
        Prueba el app_label del modelo.
        """
        assert Documento._meta.app_label == "inventory"

    # ========== Pruebas de Unique Together ==========

    @pytest.mark.unique
    def test_unique_together_tipo_prefijo_numero_documento(self):
        """
        Prueba que la combinación tipo_de_documento, prefijo, numero_documento es única.
        """
        tipo_doc = TipoDocumentoFactory()

        numero_documento = 123

        # Crear primer documento
        self._create_test_object(
            tipo_de_documento=tipo_doc,
            prefijo="FV",
            numero_documento=numero_documento,
        )

        # Intentar crear segundo documento con misma combinación debe fallar
        with pytest.raises(IntegrityError):
            self._create_test_object(
                tipo_de_documento=tipo_doc,
                prefijo="FV",
                numero_documento=numero_documento,
            )


@pytest.mark.django_db
class TestDocumentoImpresion:
    """
    Pruebas unitarias para el modelo DocumentoImpresion.
    """

    def _create_test_object(self, **kwargs):
        """
        Crear un objeto de prueba con valores por defecto.
        """
        return DocumentoImpresionFactory(**kwargs)

    # ========== Pruebas de Campos Requeridos ==========

    @pytest.mark.field
    def test_documento_required(self):
        """
        Prueba que documento es requerido.
        """
        with pytest.raises(Exception):
            DocumentoImpresion.objects.create(usuario="testuser")

    @pytest.mark.field
    def test_usuario_not_blank(self):
        """
        Prueba que usuario no puede estar vacío.
        """
        documento = DocumentoFactory()
        doc_impresion = DocumentoImpresion.objects.create(
            documento=documento, usuario="testuser"
        )
        assert doc_impresion.usuario == "testuser"
        assert doc_impresion.usuario != ""

    # ========== Pruebas de Campos Opcionales ==========

    @pytest.mark.field
    def test_impreso_auto_now_add(self):
        """
        Prueba que impreso se establece automáticamente.
        """
        doc_impresion = self._create_test_object()
        assert doc_impresion.impreso is not None

    # ========== Pruebas de Validaciones de Campos ==========

    @pytest.mark.validation
    def test_usuario_max_length(self):
        """
        Prueba que usuario tiene longitud máxima de 100.
        """
        doc_impresion = self._create_test_object(usuario="X" * 100)
        assert len(doc_impresion.usuario) == 100

    # ========== Pruebas de Relaciones ForeignKey ==========

    @pytest.mark.relationship
    def test_documento_foreign_key(self):
        """
        Prueba la relación con Documento.
        """
        documento = DocumentoFactory()
        doc_impresion = self._create_test_object(documento=documento)

        assert doc_impresion.documento == documento
        assert hasattr(doc_impresion.documento, "tipo_de_documento")

    @pytest.mark.relationship
    def test_documento_on_delete_cascade(self):
        """
        Prueba que al eliminar documento se elimina la impresión.
        """
        documento = DocumentoFactory()
        doc_impresion = self._create_test_object(documento=documento)
        impresion_id = doc_impresion.id

        documento.delete()

        assert not DocumentoImpresion.objects.filter(id=impresion_id).exists()

    # ========== Pruebas de Representaciones ==========

    @pytest.mark.method
    def test_str_representation(self):
        """
        Prueba la representación string del modelo.
        """
        tipo_doc = TipoDocumentoFactory(codigo="FV")
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            prefijo="FV",
            numero_documento=123,
        )
        doc_impresion = self._create_test_object(documento=documento)

        expected_str = "FV - FV - 123"
        assert str(doc_impresion) == expected_str

    @pytest.mark.method
    def test_repr_representation(self):
        """
        Prueba la representación repr del modelo.
        """
        tipo_doc = TipoDocumentoFactory(codigo="FV")
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            prefijo="FV",
            numero_documento=123,
        )
        doc_impresion = self._create_test_object(documento=documento)

        assert "DocumentoImpresion(" in repr(doc_impresion)
        assert "documento=FV - FV - 123" in repr(doc_impresion)

    @pytest.mark.method
    def test_display_name_property(self):
        """
        Prueba la propiedad display_name.
        """
        doc_impresion = self._create_test_object()
        assert doc_impresion.display_name == str(doc_impresion)

    # ========== Pruebas de Metadatos ==========

    @pytest.mark.meta
    def test_meta_ordering(self):
        """
        Prueba el ordenamiento por defecto.
        """
        doc1 = self._create_test_object()
        doc2 = self._create_test_object()
        doc3 = self._create_test_object()

        impresiones = list(DocumentoImpresion.objects.all())
        # Debería ordenarse por impreso descendente
        assert impresiones[0].impreso >= impresiones[1].impreso
        assert impresiones[1].impreso >= impresiones[2].impreso

    @pytest.mark.meta
    def test_db_table_name(self):
        """
        Prueba el nombre de la tabla en la base de datos.
        """
        assert DocumentoImpresion._meta.db_table == "inm_documento_impresion"

    @pytest.mark.meta
    def test_verbose_names(self):
        """
        Prueba los nombres verbose del modelo.
        """
        assert DocumentoImpresion._meta.verbose_name == "documento impresion"
        assert DocumentoImpresion._meta.verbose_name_plural == "documentos impresiones"

    @pytest.mark.meta
    def test_app_label(self):
        """
        Prueba el app_label del modelo.
        """
        assert DocumentoImpresion._meta.app_label == "inventory"

    @pytest.mark.meta
    def test_meta_indexes(self):
        """
        Prueba que existen índices en el modelo.
        """
        indexes = DocumentoImpresion._meta.indexes
        assert len(indexes) > 0

        # Verificar que existe índice en documento
        index_fields = [index.fields for index in indexes]
        assert ["documento"] in index_fields

    # ========== Pruebas de Múltiples Impresiones ==========

    @pytest.mark.relationship
    def test_multiple_impresiones_mismo_documento(self):
        """
        Prueba que un documento puede tener múltiples impresiones.
        """
        documento = DocumentoFactory()
        impresion1 = self._create_test_object(documento=documento, usuario="user1")
        impresion2 = self._create_test_object(documento=documento, usuario="user2")
        impresion3 = self._create_test_object(documento=documento, usuario="user3")

        impresiones = DocumentoImpresion.objects.filter(documento=documento)
        assert impresiones.count() == 3
        assert impresion1 in impresiones
        assert impresion2 in impresiones
        assert impresion3 in impresiones


@pytest.mark.django_db
class TestDocumentoServiceNegocio:
    """
    Pruebas de negocio para el servicio de Documento.
    """

    def _create_user_with_permissions(self):
        """
        Crear usuario con permisos.
        """
        user = UserFactory()
        user.is_superuser = True
        user.save()
        return user

    def _create_user_without_permissions(self):
        """
        Crear usuario sin permisos.
        """
        return UserFactory()

    # ========== Casos Base ==========

    @pytest.mark.business
    def test_adicionar_documento_sin_permiso(self):
        """
        Cuando se intenta adicionar un documento por un usuario sin permiso, entonces se
        retorna error.
        """
        user = self._create_user_without_permissions()
        data = {
            "tipo_de_documento": TipoDocumentoFactory().id,
            "prefijo": "FV",
            "numero_documento": 1,
            "fecha": "2024-01-01",
        }

        with pytest.raises(Exception):
            DocumentoService.crear_documento(user, data)

    # ========== Campos Requeridos ==========

    @pytest.mark.business
    def test_crear_documento_sin_tipo_documento(self):
        """
        Cuando se intenta crear un documento sin tipo_de_documento, entonces debe
        mostrarse un error.
        """
        user = self._create_user_with_permissions()
        data = {
            "prefijo": "FV",
            "numero_documento": 1,
            "fecha": "2024-01-01",
        }

        with pytest.raises(Exception):
            DocumentoService.crear_documento(user, data)

    @pytest.mark.business
    def test_crear_documento_sin_prefijo(self):
        """
        Cuando se intenta crear un documento sin prefijo, entonces debe mostrarse un
        error.
        """
        user = self._create_user_with_permissions()
        data = {
            "tipo_de_documento": TipoDocumentoFactory().id,
            "numero_documento": 1,
            "fecha": "2024-01-01",
        }

        with pytest.raises(Exception):
            DocumentoService.crear_documento(user, data)

    @pytest.mark.business
    def test_crear_documento_sin_fecha(self):
        """
        Cuando se intenta crear un documento sin fecha, entonces debe mostrarse un
        error.
        """
        user = self._create_user_with_permissions()
        data = {
            "tipo_de_documento": TipoDocumentoFactory().id,
            "prefijo": "FV",
            "numero_documento": 1,
        }

        with pytest.raises(Exception):
            DocumentoService.crear_documento(user, data)

    @pytest.mark.business
    def test_numero_documento_auto_asignacion(self):
        """
        Cuando se intenta crear un documento sin indicar numero_documento, entonces se
        asigna el siguiente.
        """
        user = self._create_user_with_permissions()
        tipo_doc = TipoDocumentoFactory(
            cab_req_documento_externo=CabReqTipoDocumentoChoices.NO,
            es_documento_electronico=False,
        )
        prefijo = "FV"
        bodega = BodegaFactory(prefijo=prefijo)  # Crear bodega con prefijo FV
        periodo = PeriodoFactory(
            anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO
        )  # Crear período abierto
        tercero = TerceroFactory()

        # Crear consecutivo inicializado en 3 para que el siguiente sea 4
        consecutivo, _ = TipoDocumentoConsecutivo.objects.get_or_create(
            tipo_documento=tipo_doc, bodega=bodega, defaults={"consecutivo": 3}
        )
        consecutivo.consecutivo = 3
        consecutivo.save()

        # Crear documento sin especificar numero_documento
        data = {
            "tipo_de_documento": tipo_doc.id,
            "prefijo": prefijo,
            "fecha": date(2024, 1, 1),  # Usar objeto date, no string
            "tercero": tercero.id,
            # Sin numero_documento
        }

        # Crear un serializer mock
        class MockSerializer:
            def __init__(self, data):
                self.initial_data = data

        serializer = MockSerializer(data)

        # Sin documentos previos: respeta maestro (3) → siguiente 4.
        resultado = DocumentoService.crear_documento(user, serializer)
        documento = Documento.objects.get(id=resultado["data"]["id"])

        assert documento.numero_documento == 4

    # ========== Validación de Existencia y Estado ==========

    @pytest.mark.business
    def test_asignar_tipo_documento_inexistente(self):
        """
        Cuando se asigna un tipo_de_documento inexistente, entonces debe mostrarse un
        error.
        """
        user = self._create_user_with_permissions()
        data = {
            "tipo_de_documento": 99999,
            "prefijo": "FV",
            "numero_documento": 1,
            "fecha": "2024-01-01",
        }

        with pytest.raises(Exception):
            DocumentoService.crear_documento(user, data)

    @pytest.mark.business
    def test_asignar_tipo_documento_inactivo(self):
        """
        Cuando se asigna un tipo_de_documento inactivo, entonces debe mostrarse un
        error.
        """
        user = self._create_user_with_permissions()
        tipo_doc = TipoDocumentoFactory(activo=False)
        data = {
            "tipo_de_documento": tipo_doc.id,
            "prefijo": "FV",
            "numero_documento": 1,
            "fecha": "2024-01-01",
        }

        with pytest.raises(Exception):
            DocumentoService.crear_documento(user, data)

    @pytest.mark.business
    def test_prefijo_no_pertenece_bodega_valida(self):
        """
        Cuando se usa un prefijo que no pertenece a una bodega válida, entonces debe
        mostrarse un error.
        """
        user = self._create_user_with_permissions()
        data = {
            "tipo_de_documento": TipoDocumentoFactory().id,
            "prefijo": "INVALID",
            "numero_documento": 1,
            "fecha": "2024-01-01",
        }

        with pytest.raises(Exception):
            DocumentoService.crear_documento(user, data)

    @pytest.mark.business
    def test_fecha_periodo_inexistente(self):
        """
        Cuando la fecha del documento pertenece a un periodo inexistente, entonces debe
        mostrarse un error.
        """
        user = self._create_user_with_permissions()
        data = {
            "tipo_de_documento": TipoDocumentoFactory().id,
            "prefijo": "FV",
            "numero_documento": 1,
            "fecha": date(2099, 12, 31),  # Fecha muy lejana sin periodo
        }

        with pytest.raises(Exception):
            DocumentoService.crear_documento(user, data)

    @pytest.mark.business
    def test_fecha_periodo_cerrado(self):
        """
        Cuando la fecha del documento pertenece a un periodo cerrado, entonces debe
        mostrarse un error.
        """
        user = self._create_user_with_permissions()
        # Crear periodo cerrado
        PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.CERRADO)

        data = {
            "tipo_de_documento": TipoDocumentoFactory().id,
            "prefijo": "FV",
            "numero_documento": 1,
            "fecha": date(2024, 1, 15),
        }

        with pytest.raises(Exception):
            DocumentoService.crear_documento(user, data)

    # ========== Reglas sobre el Tercero ==========

    @pytest.mark.business
    def test_tipo_documento_requiere_tercero_no_enviado(self):
        """
        Cuando el tipo_de_documento requiere un tercero y este no se envía, entonces
        debe mostrarse un error.
        """
        user = self._create_user_with_permissions()
        tipo_doc = TipoDocumentoFactory(cab_req_tercero=1)  # Requiere tercero
        data = {
            "tipo_de_documento": tipo_doc.id,
            "prefijo": "FV",
            "numero_documento": 1,
            "fecha": "2024-01-01",
        }

        with pytest.raises(Exception):
            DocumentoService.crear_documento(user, data)

    @pytest.mark.business
    def test_tercero_inexistente(self):
        """
        Cuando el tercero indicado no existe, entonces debe mostrarse un error.
        """
        user = self._create_user_with_permissions()
        data = {
            "tipo_de_documento": TipoDocumentoFactory().id,
            "prefijo": "FV",
            "numero_documento": 1,
            "fecha": "2024-01-01",
            "tercero": 99999,
        }

        with pytest.raises(Exception):
            DocumentoService.crear_documento(user, data)

    @pytest.mark.business
    def test_tercero_inactivo(self):
        """
        Cuando el tercero está inactivo, entonces debe mostrarse un error.
        """
        user = self._create_user_with_permissions()
        tercero = TerceroFactory(activo=False)
        data = {
            "tipo_de_documento": TipoDocumentoFactory().id,
            "prefijo": "FV",
            "numero_documento": 1,
            "fecha": "2024-01-01",
            "tercero": tercero.id,
        }

        with pytest.raises(Exception):
            DocumentoService.crear_documento(user, data)

    # ========== Dirección de Despacho ==========

    @pytest.mark.business
    def test_tipo_documento_requiere_direccion_despacho_no_enviada(self):
        """
        Cuando el tipo_de_documento requiere dirección de despacho y no se envía,
        entonces debe mostrarse un error.
        """
        user = self._create_user_with_permissions()
        tipo_doc = TipoDocumentoFactory(cab_req_dir_despacho=1)  # Requiere dirección
        data = {
            "tipo_de_documento": tipo_doc.id,
            "prefijo": "FV",
            "numero_documento": 1,
            "fecha": "2024-01-01",
        }

        with pytest.raises(Exception):
            DocumentoService.crear_documento(user, data)

    @pytest.mark.business
    def test_direccion_despacho_inexistente(self):
        """
        Cuando se indica una direccion_despacho_id inexistente, entonces debe mostrarse
        un error.
        """
        user = self._create_user_with_permissions()
        data = {
            "tipo_de_documento": TipoDocumentoFactory().id,
            "prefijo": "FV",
            "numero_documento": 1,
            "fecha": "2024-01-01",
            "direccion_despacho": 99999,
        }

        with pytest.raises(Exception):
            DocumentoService.crear_documento(user, data)

    # ========== Forma de Pago ==========

    @pytest.mark.business
    def test_si_unico_sin_forma_pago_cabecera_no_exige_al_guardar(self):
        """
        SI_UNICO/SI_MULTIPLE: forma de pago no va en cabecera al guardar (NC/ND, pagar).
        """
        from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices

        tipo_doc = TipoDocumentoFactory(
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO
        )

        DocumentoService.validate_forma_pago(None, tipo_doc)
        DocumentoService.validate_forma_pago(
            None,
            TipoDocumentoFactory(cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE),
        )

    @pytest.mark.business
    def test_forma_pago_inexistente(self):
        """
        Cuando se asigna una forma_de_pago inexistente, entonces debe mostrarse un
        error.
        """
        user = self._create_user_with_permissions()
        data = {
            "tipo_de_documento": TipoDocumentoFactory().id,
            "prefijo": "FV",
            "numero_documento": 1,
            "fecha": "2024-01-01",
            "forma_de_pago": 99999,
        }

        with pytest.raises(Exception):
            DocumentoService.crear_documento(user, data)

    @pytest.mark.business
    def test_forma_pago_inactiva(self):
        """
        Cuando se asigna una forma_de_pago inactiva, entonces debe mostrarse un error.
        """
        user = self._create_user_with_permissions()
        forma_pago = FormaDePagoFactory(activo=False)
        data = {
            "tipo_de_documento": TipoDocumentoFactory().id,
            "prefijo": "FV",
            "numero_documento": 1,
            "fecha": "2024-01-01",
            "forma_de_pago": forma_pago.id,
        }

        with pytest.raises(Exception):
            DocumentoService.crear_documento(user, data)

    # ========== Vendedor ==========

    @pytest.mark.business
    def test_tipo_documento_requiere_vendedor_no_enviado(self):
        """
        Cuando el tipo de documento requiere vendedor y no se envía, entonces debe
        mostrarse un error.
        """
        user = self._create_user_with_permissions()
        tipo_doc = TipoDocumentoFactory(cab_req_vendedor=1)  # Requiere vendedor
        data = {
            "tipo_de_documento": tipo_doc.id,
            "prefijo": "FV",
            "numero_documento": 1,
            "fecha": "2024-01-01",
        }

        with pytest.raises(Exception):
            DocumentoService.crear_documento(user, data)

    @pytest.mark.business
    def test_vendedor_inexistente(self):
        """
        Cuando el vendedor indicado no existe, entonces debe mostrarse un error.
        """
        user = self._create_user_with_permissions()
        data = {
            "tipo_de_documento": TipoDocumentoFactory().id,
            "prefijo": "FV",
            "numero_documento": 1,
            "fecha": "2024-01-01",
            "vendedor": 99999,
        }

        with pytest.raises(Exception):
            DocumentoService.crear_documento(user, data)

    @pytest.mark.business
    def test_vendedor_inactivo(self):
        """
        Cuando el vendedor está inactivo, entonces debe mostrarse un error.
        """
        user = self._create_user_with_permissions()
        vendedor = VendedoresFactory(activo=False)
        data = {
            "tipo_de_documento": TipoDocumentoFactory().id,
            "prefijo": "FV",
            "numero_documento": 1,
            "fecha": "2024-01-01",
            "vendedor": vendedor.id,
        }

        with pytest.raises(Exception):
            DocumentoService.crear_documento(user, data)

    # ========== Restricciones de Unicidad ==========

    @pytest.mark.business
    def test_documento_duplicado_misma_combinacion(self):
        """
        Cuando se intenta registrar un documento con la misma combinación de
        tipo_de_documento, prefijo y numero_documento que otro existente, entonces debe
        mostrarse un error.
        """
        tipo_doc = TipoDocumentoFactory()
        prefijo = "FV"
        numero_documento = 123
        # Crear primer documento
        DocumentoFactory(
            tipo_de_documento=tipo_doc,
            prefijo=prefijo,
            numero_documento=numero_documento,
        )

        # Intentar crear segundo documento con misma combinación
        with pytest.raises(IntegrityError):
            Documento.objects.create(
                tipo_de_documento=tipo_doc,
                prefijo=prefijo,
                numero_documento=numero_documento,
                fecha=date(2024, 1, 1),
            )

    # ========== Campos de Auditoría ==========

    @pytest.mark.business
    def test_campos_auditoria_creacion(self):
        """
        Cuando se crea un documento, entonces los campos created_at y updated_at deben
        registrarse automáticamente.
        """
        documento = DocumentoFactory()
        assert documento.created_at is not None
        assert documento.updated_at is not None
        # Verificar que ambos timestamps están muy cerca (diferencia menor a 1 segundo)
        diferencia = abs((documento.updated_at - documento.created_at).total_seconds())
        assert diferencia < 1

    @pytest.mark.business
    def test_campos_auditoria_actualizacion(self):
        """
        Cuando se actualiza un documento, entonces solo el campo updated_at debe
        actualizarse.
        """
        documento = DocumentoFactory()
        created_at_original = documento.created_at
        updated_at_original = documento.updated_at

        # Esperar un momento para que haya diferencia en el timestamp
        time.sleep(0.1)

        # Actualizar documento
        documento.observaciones = "Nueva observación"
        documento.save()

        assert documento.created_at == created_at_original
        assert documento.updated_at > updated_at_original


@pytest.mark.django_db
class TestValidateDocumentoExterno:
    """
    Pruebas de validate_documento_externo según cab_req_documento_externo.
    """

    def test_clase_compra_sin_requerir_no_exige_documento_externo(self):
        tipo_doc = TipoDocumentoFactory(
            clase_documento=7,
            cab_req_documento_externo=CabReqTipoDocumentoChoices.NO,
        )
        tercero = TerceroFactory()

        DocumentoService.validate_documento_externo(
            documento_externo=None,
            tercero_id=tercero.id,
            tipo_documento=tipo_doc,
        )

    def test_cab_req_requerido_exige_documento_externo(self):
        from ewoa.inventory.errors.errores_documento import DocumentoRequiredFieldError

        tipo_doc = TipoDocumentoFactory(
            clase_documento=7,
            cab_req_documento_externo=CabReqTipoDocumentoChoices.SI_REQUERIDO,
        )
        tercero = TerceroFactory()

        with pytest.raises(DocumentoRequiredFieldError) as exc:
            DocumentoService.validate_documento_externo(
                documento_externo=None,
                tercero_id=tercero.id,
                tipo_documento=tipo_doc,
            )

        assert exc.value.detail["errors"][0]["field"] == "documento_externo"
