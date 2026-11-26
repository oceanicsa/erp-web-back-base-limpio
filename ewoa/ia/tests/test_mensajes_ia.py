"""Tests de mensajes user-facing para OceanicIA."""

from django.db.utils import ProgrammingError

from ewoa.ia.errors.mensajes import (
    detalle_tecnico_sql,
    mensaje_desde_exc,
    mensaje_error_sql_esquema,
)
from ewoa.inventory.errors.errores_consecutivo import (
    ConsecutivoCreateError,
    ConsecutivoFueraDeRangoError,
    ConsecutivoNoExisteError,
    ConsecutivoResolucionVencidaError,
)
from ewoa.inventory.errors.errores_documento import DocumentoNoResolucionError
from ewoa.inventory.errors.errores_producto import ProductoCreateError


def test_mensaje_producto_create_oculta_typeerror():
    exc = ProductoCreateError(
        "<' not supported between instances of 'str' and 'int'"
    )
    mensaje = mensaje_desde_exc(exc)
    assert "not supported between instances" not in mensaje
    assert "creacion:" not in mensaje.lower()
    assert "IVA" in mensaje


def test_mensaje_sql_no_expone_schema_metadata():
    exc = ProgrammingError('column "codigo" does not exist')
    mensaje = mensaje_error_sql_esquema(
        exc,
        pregunta="crear tercero con nit 1088247458",
    )
    assert "schema_metadata" not in mensaje.lower()
    assert "ttp_dian" not in mensaje.lower()


def test_mensaje_sql_contexto_tercero():
    exc = ProgrammingError('column "codigo" does not exist')
    mensaje = mensaje_error_sql_esquema(
        exc,
        pregunta="el nit sera 1088247458 y el nombre xiomara rendon cano",
    )
    assert "tercero" in mensaje.lower()
    assert "identificación" in mensaje.lower()


def test_detalle_tecnico_sql_preserva_error():
    exc = ProgrammingError('syntax error at or near "UNION"')
    assert "UNION" in detalle_tecnico_sql(exc)


def test_mensaje_resolucion_fep_sin_triple_stack():
    exc = ConsecutivoCreateError(
        mensaje=(
            "No existe resolución de facturación configurada para el tipo "
            "de documento 'FEP' y bodega 'Principal'"
        ),
        solucion="Configure una resolución de facturación.",
    )
    mensaje = mensaje_desde_exc(
        exc,
        tipo_documento_codigo="FEP",
        bodega_nombre="Principal",
    )
    assert "No hay resolución de facturación configurada" in mensaje
    assert "tipo FEP" in mensaje
    assert "bodega Principal" in mensaje
    assert "Configúrala en el ERP" in mensaje
    assert "Error al gestionar consecutivo" not in mensaje
    assert mensaje.count("\n") == 0


def test_mensaje_consecutivo_no_configurado():
    exc = ConsecutivoNoExisteError()
    mensaje = mensaje_desde_exc(
        exc,
        tipo_documento_codigo="FEP",
        bodega_nombre="Principal",
    )
    assert "No hay consecutivo configurado" in mensaje
    assert "tipo FEP" in mensaje
    assert "bodega Principal" in mensaje


def test_mensaje_resolucion_vencida():
    exc = ConsecutivoResolucionVencidaError()
    mensaje = mensaje_desde_exc(
        exc,
        tipo_documento_codigo="FEP",
        bodega_nombre="Principal",
    )
    assert "no está vigente" in mensaje
    assert "Actualízala en el ERP" in mensaje


def test_mensaje_consecutivo_fuera_de_rango():
    exc = ConsecutivoFueraDeRangoError()
    mensaje = mensaje_desde_exc(
        exc,
        tipo_documento_codigo="FEP",
        bodega_nombre="Principal",
    )
    assert "fuera del rango" in mensaje


def test_mensaje_documento_sin_resolucion():
    exc = DocumentoNoResolucionError()
    mensaje = mensaje_desde_exc(
        exc,
        tipo_documento_codigo="FEP",
        bodega_nombre="Principal",
    )
    assert "No hay resolución de facturación vigente" in mensaje
