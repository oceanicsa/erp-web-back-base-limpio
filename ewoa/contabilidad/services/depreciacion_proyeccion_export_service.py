"""Export Excel/PDF — tabla de depreciación proyectada (por activo o simulación)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.contrib.auth.models import AbstractUser

from ewoa.contabilidad.models.activo_fijo_depreciacion import ActivoFijoDepreciacion
from ewoa.contabilidad.models.depreciacion_periodo import DepreciacionPeriodo
from ewoa.contabilidad.services.depreciacion_constants import (
    EstadoDepreciacionPeriodoChoices,
    MetodoDepreciacionChoices,
)
from ewoa.contabilidad.services.depreciacion_service import DepreciacionPeriodoService
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp, exportar_informe
from ewoa.utils.formatters import formato_colombiano

_MESES_ES = (
    "Ene",
    "Feb",
    "Mar",
    "Abr",
    "May",
    "Jun",
    "Jul",
    "Ago",
    "Sep",
    "Oct",
    "Nov",
    "Dic",
)


def _periodo_label(anio: int, mes: int) -> str:
    nombre = _MESES_ES[mes - 1] if 1 <= mes <= 12 else str(mes)
    return f"{nombre} {anio}"


def _metodo_label(metodo: int | None) -> str:
    if metodo is None:
        return "—"
    return dict(MetodoDepreciacionChoices.choices).get(metodo, str(metodo))


def _estado_cuota_label(estado: int | None) -> str:
    if estado == EstadoDepreciacionPeriodoChoices.CONTABILIZADO:
        return "Contabilizado"
    if estado == EstadoDepreciacionPeriodoChoices.GUARDADO:
        return "Guardado"
    return "Pendiente"


def _fmt_monto(valor: Any) -> str:
    if valor in (None, ""):
        return "—"
    try:
        return formato_colombiano(Decimal(str(valor)), decimales=2)
    except Exception:
        return str(valor)


def _columnas_detalle() -> list[ExportarColumnaProp]:
    return [
        ExportarColumnaProp(
            llave="periodo_numero", titulo="#", ancho_porcentaje=5, alineacion=2
        ),
        ExportarColumnaProp(
            llave="periodo", titulo="Periodo", ancho_porcentaje=10, alineacion=2
        ),
        ExportarColumnaProp(
            llave="cuota_depreciacion",
            titulo="Cuota",
            ancho_porcentaje=12,
            alineacion=3,
        ),
        ExportarColumnaProp(
            llave="valor_libros_inicial",
            titulo="V. libros ini.",
            ancho_porcentaje=12,
            alineacion=3,
        ),
        ExportarColumnaProp(
            llave="depreciacion_acumulada",
            titulo="Dep. acumulada",
            ancho_porcentaje=12,
            alineacion=3,
        ),
        ExportarColumnaProp(
            llave="valor_libros_final",
            titulo="Valor en libros",
            ancho_porcentaje=12,
            alineacion=3,
        ),
        ExportarColumnaProp(
            llave="estado_texto", titulo="Estado", ancho_porcentaje=10, alineacion=2
        ),
        ExportarColumnaProp(
            llave="documento", titulo="Documento", ancho_porcentaje=10, alineacion=2
        ),
    ]


def _columnas_formulario() -> list[ExportarColumnaProp]:
    return [
        ExportarColumnaProp(
            llave="periodo_numero", titulo="#", ancho_porcentaje=6, alineacion=2
        ),
        ExportarColumnaProp(
            llave="periodo", titulo="Periodo", ancho_porcentaje=14, alineacion=2
        ),
        ExportarColumnaProp(
            llave="cuota_depreciacion",
            titulo="Cuota",
            ancho_porcentaje=18,
            alineacion=3,
        ),
        ExportarColumnaProp(
            llave="depreciacion_acumulada",
            titulo="Dep. acumulada",
            ancho_porcentaje=18,
            alineacion=3,
        ),
        ExportarColumnaProp(
            llave="valor_libros_final",
            titulo="Valor en libros",
            ancho_porcentaje=18,
            alineacion=3,
        ),
    ]


def _mapa_periodos_detalle(
    activo_id: int,
) -> dict[tuple[int, int], DepreciacionPeriodo]:
    return {
        (p.anio, p.mes): p
        for p in DepreciacionPeriodo.objects.filter(activo_fijo_id=activo_id).only(
            "anio",
            "mes",
            "estado",
            "documento_ct_id",
            "valor_libros_inicial",
        )
    }


def _filas_export_desde_lineas(
    lineas: list[dict[str, Any]],
    *,
    modo_detalle: bool,
    valor_inicial: Decimal | str,
    periodos_map: dict[tuple[int, int], DepreciacionPeriodo] | None = None,
) -> list[dict[str, str]]:
    filas: list[dict[str, str]] = []
    libros_previo = str(valor_inicial)
    periodos_map = periodos_map or {}

    for linea in lineas:
        anio = int(linea["anio"])
        mes = int(linea["mes"])
        periodo_key = (anio, mes)
        historico = periodos_map.get(periodo_key)

        valor_libros_inicial = libros_previo
        if modo_detalle and historico is not None:
            valor_libros_inicial = str(historico.valor_libros_inicial)

        estado = linea.get("estado_periodo")
        if historico is not None:
            estado = historico.estado

        documento = "—"
        if historico and historico.documento_ct_id:
            documento = f"#{historico.documento_ct_id}"

        fila = {
            "periodo_numero": str(linea.get("periodo_numero", "")),
            "periodo": _periodo_label(anio, mes),
            "cuota_depreciacion": _fmt_monto(linea.get("cuota_depreciacion")),
            "depreciacion_acumulada": _fmt_monto(linea.get("depreciacion_acumulada")),
            "valor_libros_final": _fmt_monto(linea.get("valor_libros_final")),
        }
        if modo_detalle:
            fila["valor_libros_inicial"] = _fmt_monto(valor_libros_inicial)
            fila["estado_texto"] = _estado_cuota_label(estado)
            fila["documento"] = documento

        filas.append(fila)
        libros_previo = str(linea.get("valor_libros_final", libros_previo))

    return filas


def _cabecera_informe(descripcion: str, metodo: int | None, total_periodos: int) -> str:
    metodo_txt = _metodo_label(metodo)
    return (
        f"Depreciación proyectada — {descripcion} "
        f"({total_periodos} periodos · {metodo_txt})"
    )


class DepreciacionProyeccionExportService:
    @staticmethod
    def exportar_activo(user: AbstractUser, activo_id: int, formato: str):
        data = DepreciacionPeriodoService.proyectar_activo(user, activo_id)
        activo = ActivoFijoDepreciacion.objects.only(
            "descripcion", "valor_inicial", "metodo_depreciacion"
        ).get(pk=activo_id)
        periodos_map = _mapa_periodos_detalle(activo_id)
        filas = _filas_export_desde_lineas(
            data.get("lineas") or [],
            modo_detalle=True,
            valor_inicial=activo.valor_inicial,
            periodos_map=periodos_map,
        )
        header = _cabecera_informe(
            str(data.get("descripcion") or activo.descripcion),
            data.get("metodo_depreciacion"),
            int(data.get("total_periodos") or len(filas)),
        )
        slug = f"proyeccion_depreciacion_{activo_id}"
        return exportar_informe(
            formato=formato,
            header=header,
            filename=slug,
            columnas=_columnas_detalle(),
            data_source=filas,
        )

    @staticmethod
    def exportar_simulacion(user: AbstractUser, payload: dict, formato: str):
        data = DepreciacionPeriodoService.proyectar_parametros(user, payload)
        descripcion = (
            payload.get("descripcion") or "Simulación"
        ).strip() or "Simulación"
        metodo = payload.get("metodo_depreciacion") or data.get("metodo_sugerido")
        filas = _filas_export_desde_lineas(
            data.get("lineas") or [],
            modo_detalle=False,
            valor_inicial=payload.get("valor_inicial") or 0,
        )
        header = _cabecera_informe(
            descripcion,
            metodo,
            int(data.get("total_periodos") or len(filas)),
        )
        return exportar_informe(
            formato=formato,
            header=header,
            filename="proyeccion_depreciacion_simulacion",
            columnas=_columnas_formulario(),
            data_source=filas,
        )
