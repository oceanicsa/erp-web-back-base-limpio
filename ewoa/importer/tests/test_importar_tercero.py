"""Importación de terceros: nombres separados y descripción automática."""

import pytest

from ewoa.importer.models.core import ImportarCoreTercero
from ewoa.importer.validacion_importacion import validar_campos_obligatorios_tercero

pytestmark = pytest.mark.django_db


class TestImportarCoreTerceroDescripcion:
    def test_construye_descripcion_desde_nombres_separados(self):
        from ewoa.common.tests.factories import TipoDeIdentificacionFactory

        tipo_id = TipoDeIdentificacionFactory(requiere_nombre_completo=True)
        instancia = ImportarCoreTercero(
            identificacion="123",
            tipo_identificacion_codigo=tipo_id.codigo_dian,
            nombre_1="Camilo",
            nombre_2="Andrés",
            apellido_1="Sánchez",
            apellido_2="López",
        )
        assert instancia._construir_descripcion() == "Camilo Andrés Sánchez López"

    def test_construye_descripcion_desde_nombres_apellidos_legado(self):
        from ewoa.common.tests.factories import TipoDeIdentificacionFactory

        tipo_id = TipoDeIdentificacionFactory(requiere_nombre_completo=True)
        instancia = ImportarCoreTercero(
            identificacion="456",
            tipo_identificacion_codigo=tipo_id.codigo_dian,
            nombres="María Fernanda",
            apellidos="Gómez Ruiz",
        )
        assert instancia._construir_descripcion() == "María Fernanda Gómez Ruiz"

    def test_usa_razon_social_para_nit(self):
        from ewoa.common.tests.factories import TipoDeIdentificacionFactory

        tipo_id = TipoDeIdentificacionFactory(
            codigo_dian="31", requiere_nombre_completo=False
        )
        instancia = ImportarCoreTercero(
            identificacion="789",
            tipo_identificacion_codigo=tipo_id.codigo_dian,
            descripcion="Empresa Demo SAS",
        )
        assert instancia._construir_descripcion() == "Empresa Demo SAS"

    def test_map_excel_header_aliases_incluye_razon_social(self):
        aliases = ImportarCoreTercero.map_excel_header_aliases()
        assert aliases.get("razón social") == "descripcion"
        assert aliases.get("descripción") == "descripcion"
        assert aliases.get("nombre legal") == "descripcion"

    def test_obtener_campos_importar_columnas_esperadas(self):
        from ewoa.common.models.tercero import Tercero

        llaves = {c.llave for c in Tercero.obtener_campos_importar()}
        titulos = {c.titulo for c in Tercero.obtener_campos_importar()}
        assert "nombre_1" in llaves
        assert "descripcion" in llaves
        assert "correo_electronico" in llaves
        assert "telefono" in llaves
        assert "ciudad_descripcion" in llaves
        assert "direccion" in llaves
        assert "Region_codigo" not in llaves
        assert "lista_descuento_codigo" not in llaves
        assert "forma_de_pago_codigo" not in llaves
        assert "Razón Social" in titulos
        assert "Correo Electrónico" in titulos

    def test_obtener_filas_ejemplo_importar_tercero(self):
        from ewoa.common.models.tercero import Tercero

        campos = {c.llave for c in Tercero.obtener_campos_importar()}
        filas = Tercero.obtener_filas_ejemplo_importar()
        assert len(filas) == 2
        for fila in filas:
            assert set(fila.keys()).issubset(campos)
        assert filas[0]["tipo_identificacion_codigo"] == "13"
        assert filas[1]["descripcion"] == "Empresa Ejemplo SAS"

    def test_plantilla_excel_tercero_incluye_filas_ejemplo(self):
        from io import BytesIO

        from openpyxl import load_workbook

        from ewoa.common.models.tercero import Tercero
        from ewoa.core.models.mixins import obtener_excel_base_de_campos

        campos = Tercero.obtener_campos_importar()
        response = obtener_excel_base_de_campos(
            campos, Tercero._meta.verbose_name, modelo_cls=Tercero
        )
        wb = load_workbook(BytesIO(response.content))
        sheet = wb.active
        assert sheet.max_row >= 3

    def test_construir_descripcion_no_usa_identificacion_como_fallback(self):
        from ewoa.common.tests.factories import TipoDeIdentificacionFactory

        tipo_id = TipoDeIdentificacionFactory(
            codigo_dian="31", requiere_nombre_completo=False
        )
        instancia = ImportarCoreTercero(
            identificacion="10046835873",
            tipo_identificacion_codigo=tipo_id.codigo_dian,
        )
        assert instancia._construir_descripcion() == ""

    def test_validar_campos_ce_requiere_nombre_y_apellido(self):
        from ewoa.common.tests.factories import TipoDeIdentificacionFactory

        tipo_id = TipoDeIdentificacionFactory(
            descripcion="Cédula de extranjería",
            codigo_dian="22",
            requiere_nombre_completo=True,
        )
        instancia = ImportarCoreTercero(
            identificacion="1004683587041",
            tipo_identificacion_codigo=tipo_id.descripcion,
            descripcion="Sebaaaas",
        )
        with pytest.raises(ValueError, match="Primer Nombre"):
            instancia.validar_campos_importacion()

    def test_validar_campos_nit_requiere_razon_social(self):
        from ewoa.common.tests.factories import TipoDeIdentificacionFactory

        tipo_id = TipoDeIdentificacionFactory(
            codigo_dian="31", requiere_nombre_completo=False
        )
        instancia = ImportarCoreTercero(
            identificacion="900123456",
            tipo_identificacion_codigo=tipo_id.codigo_dian,
            nombre_1="Camie",
            apellido_1="Marte",
        )
        with pytest.raises(ValueError, match="Razón Social"):
            instancia.validar_campos_importacion()

    def test_validar_fila_importacion_tercero(self):
        from ewoa.common.tests.factories import TipoDeIdentificacionFactory

        tipo_id = TipoDeIdentificacionFactory(
            codigo_dian="31", requiere_nombre_completo=False
        )
        errores = validar_campos_obligatorios_tercero(
            {
                "tipo_identificacion_codigo": tipo_id.codigo_dian,
                "identificacion": "900",
            }
        )
        assert any(titulo == "Razón Social" for titulo, _ in errores)

    def test_add_or_create_nit_usa_razon_social(self):
        from ewoa.common.models.tercero import Tercero
        from ewoa.common.tests.factories import TipoDeIdentificacionFactory

        tipo_id = TipoDeIdentificacionFactory(
            codigo_dian="31", requiere_nombre_completo=False
        )
        instancia = ImportarCoreTercero(
            identificacion="10046835873",
            tipo_identificacion_codigo=tipo_id.codigo_dian,
            descripcion="Empresa Camie SAS",
        )
        instancia.add_or_create(save_import_instance=False)

        tercero = Tercero.objects.get(identificacion="10046835873")
        assert tercero.descripcion == "Empresa Camie SAS"

    def test_no_exige_segundo_nombre_ni_segundo_apellido(self):
        from ewoa.common.models.tercero import Tercero
        from ewoa.common.tests.factories import TipoDeIdentificacionFactory

        tipo_id = TipoDeIdentificacionFactory(requiere_nombre_completo=True)
        instancia = ImportarCoreTercero(
            identificacion="1234567890",
            tipo_identificacion_codigo=tipo_id.codigo_dian,
            nombre_1="Sebas",
            apellido_1="Pérez",
        )
        instancia.validar_campos_importacion()
        instancia.add_or_create(save_import_instance=False)

        tercero = Tercero.objects.get(identificacion="1234567890")
        assert tercero.nombre_1 == "Sebas"
        assert tercero.apellido_1 == "Pérez"
        assert not tercero.nombre_2
        assert not tercero.apellido_2
        assert tercero.descripcion == "Sebas Pérez"

    def test_add_or_create_ce_con_nombres(self):
        from ewoa.common.models.tercero import Tercero
        from ewoa.common.tests.factories import TipoDeIdentificacionFactory

        tipo_id = TipoDeIdentificacionFactory(
            descripcion="Cédula de extranjería",
            codigo_dian="22",
            requiere_nombre_completo=True,
        )
        instancia = ImportarCoreTercero(
            identificacion="1004683587041",
            tipo_identificacion_codigo=tipo_id.descripcion,
            nombre_1="Sebas",
            apellido_1="Pérez",
        )
        instancia.add_or_create(save_import_instance=False)

        tercero = Tercero.objects.get(identificacion="1004683587041")
        assert tercero.descripcion == "Sebas Pérez"
        assert tercero.nombre_1 == "Sebas"

    def test_add_or_create_sincroniza_contacto_y_direccion(self):
        from ewoa.common.models.tercero import Tercero, TerceroEmail, TerceroTelefono
        from ewoa.common.tests.factories import (
            CiudadFactory,
            TipoDeIdentificacionFactory,
        )

        tipo_id = TipoDeIdentificacionFactory(requiere_nombre_completo=True)
        ciudad = CiudadFactory(descripcion="Medellín")
        instancia = ImportarCoreTercero(
            identificacion="5555555",
            tipo_identificacion_codigo=tipo_id.codigo_dian,
            nombre_1="Ana",
            apellido_1="López",
            correo_electronico="ana@ejemplo.com",
            telefono="3001234567",
            ciudad_descripcion=ciudad.descripcion,
            direccion="Calle 10 # 20-30",
        )
        instancia.add_or_create(save_import_instance=False)

        tercero = Tercero.objects.get(identificacion="5555555")
        assert tercero.direccion == "Calle 10 # 20-30"
        assert tercero.ciudad_id == ciudad.id
        assert TerceroEmail.objects.filter(
            tercero=tercero, email="ana@ejemplo.com"
        ).exists()
        email = TerceroEmail.objects.get(tercero=tercero, email="ana@ejemplo.com")
        assert email.envio_factura_electronica is True
        assert TerceroTelefono.objects.filter(
            tercero=tercero, telefono="3001234567"
        ).exists()

    def test_add_or_create_nit_asigna_naturaleza_juridica(self):
        from ewoa.common.models.tercero import NaturalezaJuridica, Tercero
        from ewoa.common.tests.factories import TipoDeIdentificacionFactory

        tipo_id = TipoDeIdentificacionFactory(
            codigo_dian="31", requiere_nombre_completo=False
        )
        instancia = ImportarCoreTercero(
            identificacion="900111222",
            tipo_identificacion_codigo=tipo_id.codigo_dian,
            descripcion="Empresa Demo SAS",
        )
        instancia.add_or_create(save_import_instance=False)

        tercero = Tercero.objects.get(identificacion="900111222")
        assert tercero.naturaleza_juridica == NaturalezaJuridica.JURIDICA

    def test_add_or_create_persona_natural_asigna_naturaleza_juridica(self):
        from ewoa.common.models.tercero import NaturalezaJuridica, Tercero
        from ewoa.common.tests.factories import TipoDeIdentificacionFactory

        tipo_id = TipoDeIdentificacionFactory(requiere_nombre_completo=True)
        instancia = ImportarCoreTercero(
            identificacion="1234567890",
            tipo_identificacion_codigo=tipo_id.codigo_dian,
            nombre_1="Ana",
            apellido_1="López",
        )
        instancia.add_or_create(save_import_instance=False)

        tercero = Tercero.objects.get(identificacion="1234567890")
        assert tercero.naturaleza_juridica == NaturalezaJuridica.NATURAL

    def test_add_or_create_actualiza_tercero_existente_por_identificacion(self):
        from ewoa.common.models.tercero import Tercero
        from ewoa.common.tests.factories import TipoDeIdentificacionFactory

        tipo_id = TipoDeIdentificacionFactory()
        Tercero.objects.create(
            identificacion="1004683587",
            tipo_identificacion=tipo_id,
            descripcion="Nombre Anterior",
            nombre_1="Nombre",
            apellido_1="Anterior",
            es_cliente=False,
            es_proveedor=False,
        )

        instancia = ImportarCoreTercero(
            identificacion="1004683587",
            tipo_identificacion_codigo=tipo_id.codigo_dian,
            es_cliente=True,
            es_proveedor=False,
            nombre_1="Camie",
            nombre_2="Loe",
            apellido_1="Marte",
            apellido_2="Neze",
        )
        instancia.add_or_create(save_import_instance=False)

        tercero = Tercero.objects.get(identificacion="1004683587")
        assert tercero.nombre_1 == "Camie"
        assert tercero.nombre_2 == "Loe"
        assert tercero.descripcion == "Camie Loe Marte Neze"
        assert tercero.es_cliente is True

    def test_obtener_campos_con_valor_no_incluye_nombre_comercial(self):
        from ewoa.common.tests.factories import TipoDeIdentificacionFactory

        tipo_id = TipoDeIdentificacionFactory()
        instancia = ImportarCoreTercero(
            identificacion="999",
            tipo_identificacion_codigo=tipo_id.codigo_dian,
            nombre_1="Ana",
            apellido_1="Pérez",
        )
        campos = instancia.obtener_campos_con_valor()
        assert "nombre_comercial" not in campos
        assert campos["nombre_1"] == "Ana"

    def test_obtener_campos_con_valor_omite_booleans_vacios(self):
        from ewoa.common.tests.factories import TipoDeIdentificacionFactory

        tipo_id = TipoDeIdentificacionFactory()
        instancia = ImportarCoreTercero(
            identificacion="888",
            tipo_identificacion_codigo=tipo_id.codigo_dian,
            nombre_1="Ana",
            apellido_1="Pérez",
        )
        campos = instancia.obtener_campos_con_valor()
        assert "es_cliente" not in campos
        assert "es_proveedor" not in campos

    def test_ciudad_homonima_sin_region_lanza_error_amigable(self):
        from ewoa.common.tests.factories import (
            CiudadFactory,
            RegionFactory,
            TipoDeIdentificacionFactory,
        )
        from ewoa.importer.validacion_importacion import (
            validar_resolucion_catalogos_instancia,
        )

        region_a = RegionFactory(descripcion="Antioquia")
        region_b = RegionFactory(descripcion="Nariño")
        CiudadFactory(descripcion="La Unión", region=region_a)
        CiudadFactory(descripcion="La Unión", region=region_b)
        tipo_id = TipoDeIdentificacionFactory(requiere_nombre_completo=True)

        instancia = ImportarCoreTercero(
            identificacion="7770001",
            tipo_identificacion_codigo=tipo_id.codigo_dian,
            nombre_1="Pedro",
            apellido_1="Gómez",
            ciudad_descripcion="La Unión",
        )
        msg = validar_resolucion_catalogos_instancia(instancia)
        assert msg is not None
        assert "varias ciudades" in msg.lower() or "región" in msg.lower()

    def test_ciudad_homonima_con_region_resuelve(self):
        from ewoa.common.models.tercero import Tercero
        from ewoa.common.tests.factories import (
            CiudadFactory,
            RegionFactory,
            TipoDeIdentificacionFactory,
        )

        region_a = RegionFactory(descripcion="Antioquia")
        region_b = RegionFactory(descripcion="Nariño")
        ciudad_ok = CiudadFactory(descripcion="La Unión", region=region_a)
        CiudadFactory(descripcion="La Unión", region=region_b)
        tipo_id = TipoDeIdentificacionFactory(requiere_nombre_completo=True)

        instancia = ImportarCoreTercero(
            identificacion="7770002",
            tipo_identificacion_codigo=tipo_id.codigo_dian,
            nombre_1="Pedro",
            apellido_1="Gómez",
            ciudad_descripcion="La Unión / Antioquia",
        )
        instancia.add_or_create(save_import_instance=False)

        tercero = Tercero.objects.get(identificacion="7770002")
        assert tercero.ciudad_id == ciudad_ok.id

    def test_add_or_create_actualiza_sin_sobrescribir_es_cliente_con_null(self):
        from ewoa.common.models.tercero import Tercero
        from ewoa.common.tests.factories import TipoDeIdentificacionFactory

        tipo_id = TipoDeIdentificacionFactory()
        Tercero.objects.create(
            identificacion="1004683587",
            tipo_identificacion=tipo_id,
            descripcion="Nombre Anterior",
            nombre_1="Nombre",
            apellido_1="Anterior",
            es_cliente=True,
            es_proveedor=False,
        )

        instancia = ImportarCoreTercero(
            identificacion="1004683587",
            tipo_identificacion_codigo=tipo_id.codigo_dian,
            nombre_1="Camie",
            nombre_2="Loe",
            apellido_1="Marte",
            apellido_2="Neze",
        )
        instancia.add_or_create(save_import_instance=False)

        tercero = Tercero.objects.get(identificacion="1004683587")
        assert tercero.descripcion == "Camie Loe Marte Neze"
        assert tercero.es_cliente is True
        assert tercero.es_proveedor is False

    def test_add_or_create_crea_con_es_cliente_false_si_excel_sin_columna(self):
        from ewoa.common.models.tercero import Tercero
        from ewoa.common.tests.factories import TipoDeIdentificacionFactory

        tipo_id = TipoDeIdentificacionFactory()
        instancia = ImportarCoreTercero(
            identificacion="7777777",
            tipo_identificacion_codigo=tipo_id.codigo_dian,
            nombre_1="Nuevo",
            apellido_1="Tercero",
        )
        instancia.add_or_create(save_import_instance=False)

        tercero = Tercero.objects.get(identificacion="7777777")
        assert tercero.es_cliente is False
        assert tercero.es_proveedor is False
