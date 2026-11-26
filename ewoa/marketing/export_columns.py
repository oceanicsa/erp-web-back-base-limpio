"""Columnas estándar para exportar listados del módulo marketing."""

from typing import List

from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


def columnas_plantilla() -> List[ExportarColumnaProp]:
    return [
        ExportarColumnaProp(llave="codigo", titulo="Código"),
        ExportarColumnaProp(llave="nombre", titulo="Nombre"),
        ExportarColumnaProp(llave="get_tipo_campania_display", titulo="Tipo"),
        ExportarColumnaProp(llave="asunto", titulo="Asunto"),
        ExportarColumnaProp(llave="activa", titulo="Activa"),
        ExportarColumnaProp(llave="created_at", titulo="Creado", es_fecha=True),
    ]


def columnas_regla() -> List[ExportarColumnaProp]:
    return [
        ExportarColumnaProp(llave="nombre", titulo="Nombre"),
        ExportarColumnaProp(llave="get_tipo_display", titulo="Tipo"),
        ExportarColumnaProp(llave="plantilla.nombre", titulo="Plantilla"),
        ExportarColumnaProp(llave="segmento.nombre", titulo="Segmento"),
        ExportarColumnaProp(llave="activa", titulo="Activa"),
        ExportarColumnaProp(llave="tipo_descuento", titulo="Tipo descuento"),
        ExportarColumnaProp(
            llave="valor_descuento",
            titulo="Valor descuento",
            es_numero_formateado=True,
        ),
        ExportarColumnaProp(llave="vigencia_cupon_dias", titulo="Vigencia (días)"),
        ExportarColumnaProp(llave="created_at", titulo="Creado", es_fecha=True),
    ]


def columnas_cupon() -> List[ExportarColumnaProp]:
    return [
        ExportarColumnaProp(llave="codigo", titulo="Código"),
        ExportarColumnaProp(llave="tercero.descripcion", titulo="Cliente"),
        ExportarColumnaProp(llave="regla.nombre", titulo="Campaña"),
        ExportarColumnaProp(llave="get_estado_display", titulo="Estado"),
        ExportarColumnaProp(llave="tipo_descuento", titulo="Tipo descuento"),
        ExportarColumnaProp(
            llave="valor_descuento",
            titulo="Valor descuento",
            es_numero_formateado=True,
        ),
        ExportarColumnaProp(
            llave="vigencia_hasta", titulo="Vigencia hasta", es_fecha=True
        ),
        ExportarColumnaProp(llave="created_at", titulo="Emitido", es_fecha=True),
    ]


def columnas_visita() -> List[ExportarColumnaProp]:
    return [
        ExportarColumnaProp(llave="tercero.descripcion", titulo="Cliente"),
        ExportarColumnaProp(llave="fecha", titulo="Fecha", es_fecha=True),
        ExportarColumnaProp(llave="get_origen_display", titulo="Origen"),
        ExportarColumnaProp(llave="created_at", titulo="Registrado", es_fecha=True),
    ]


def columnas_envio() -> List[ExportarColumnaProp]:
    return [
        ExportarColumnaProp(llave="created_at", titulo="Fecha", es_fecha=True),
        ExportarColumnaProp(llave="tercero.descripcion", titulo="Cliente"),
        ExportarColumnaProp(llave="email", titulo="Correo"),
        ExportarColumnaProp(llave="regla.nombre", titulo="Regla"),
        ExportarColumnaProp(llave="asunto", titulo="Asunto"),
        ExportarColumnaProp(llave="exito", titulo="Enviado"),
        ExportarColumnaProp(llave="error", titulo="Error"),
    ]


def columnas_segmento() -> List[ExportarColumnaProp]:
    return [
        ExportarColumnaProp(llave="nombre", titulo="Nombre"),
        ExportarColumnaProp(llave="activo", titulo="Activo"),
        ExportarColumnaProp(llave="ciudad.descripcion", titulo="Ciudad"),
        ExportarColumnaProp(llave="compras_minimas", titulo="Compras mín."),
        ExportarColumnaProp(llave="dias_periodo_compras", titulo="Días periodo"),
        ExportarColumnaProp(
            llave="monto_minimo_ultima_compra",
            titulo="Monto mín. última compra",
            es_numero_formateado=True,
        ),
    ]


def columnas_baja() -> List[ExportarColumnaProp]:
    return [
        ExportarColumnaProp(llave="email", titulo="Correo"),
        ExportarColumnaProp(llave="tercero.descripcion", titulo="Cliente"),
        ExportarColumnaProp(llave="motivo", titulo="Motivo"),
        ExportarColumnaProp(llave="created_at", titulo="Registrado", es_fecha=True),
    ]
