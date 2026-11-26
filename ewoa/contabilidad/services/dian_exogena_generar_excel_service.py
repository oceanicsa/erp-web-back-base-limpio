"""Servicios — generación Excel información exógena DIAN."""

from __future__ import annotations

import logging
from decimal import Decimal
from io import BytesIO
from typing import Any, Dict, Iterable, List, Optional

from django.db.models import Sum
from django.http import HttpResponse
from xlrd import open_workbook
from xlutils.copy import copy as xlcopy

from ewoa.contabilidad.constants.dian_exogena_generar import (
    COL_A,
    COL_APELLIDO1,
    COL_APELLIDO2,
    COL_AS,
    COL_B,
    COL_C,
    COL_CONCEPTO,
    COL_D,
    COL_DIRECCION,
    COL_DPTO,
    COL_E,
    COL_F,
    COL_G,
    COL_H,
    COL_I,
    COL_J,
    COL_K,
    COL_L,
    COL_M,
    COL_MCP,
    COL_N,
    COL_NIT,
    COL_NOMBRE1,
    COL_NOMBRE2,
    COL_O,
    COL_P,
    COL_PAIS,
    COL_Q,
    COL_R,
    COL_RAZON_SOCIAL,
    COL_S,
    COL_T,
    COL_TIPO_DOC,
    COL_U,
    COL_V,
    COL_VALOR_BASE,
    COL_W,
    COL_X,
    primera_columna_valor,
    ruta_plantilla_exogena,
)
from ewoa.contabilidad.errors.errores_exogena_generar import (
    ExogenaGenerarPlantillaNoEncontradaError,
)
from ewoa.contabilidad.models.dian_exogena_tmp import (
    TmpDianExogenaFormato1647,
    TmpDianExogenaNits,
    TmpDianExogenaNitsCuenta,
)
from ewoa.contabilidad.services.dian_exogena_columna_destino_service import (
    DianExogenaColumnaDestinoService,
)
from ewoa.contabilidad.services.dian_exogena_generar_tercero_info import (
    DianExogenaTerceroInfoService,
)

logger = logging.getLogger(__name__)

FILA_INICIO = 1  # fila Excel 2 (índice 0-based xlwt)


class DianExogenaGenerarExcelService:
    @classmethod
    def _handlers(cls):
        return {
            1001: cls._excel_1001,
            1003: cls._excel_1003,
            1004: cls._excel_1004,
            1005: cls._excel_1005,
            1006: cls._excel_1006,
            1007: cls._excel_1007,
            1008: cls._excel_1008_1009,
            1009: cls._excel_1008_1009,
            1010: cls._excel_1010,
            1011: cls._excel_1011,
            1012: cls._excel_1012,
            2275: cls._excel_2275,
            2276: cls._excel_2276,
            1647: cls._excel_1647,
        }

    @classmethod
    def generar(
        cls,
        *,
        codigo_formato: int,
        ejecucion_uuid,
        anio: int,
        incluir_telefono_en_dir: bool,
        empresa,
    ) -> HttpResponse:
        handlers = cls._handlers()
        if codigo_formato not in handlers:
            raise ExogenaGenerarPlantillaNoEncontradaError()

        rb, wb = cls.abrir_plantilla_completa()
        cls.escribir_formato(
            rb=rb,
            wb=wb,
            codigo_formato=codigo_formato,
            ejecucion_uuid=ejecucion_uuid,
            incluir_telefono_en_dir=incluir_telefono_en_dir,
            empresa=empresa,
        )
        return cls._respuesta(
            wb,
            anio,
            codigo_formato,
            cls.advertencias_nit(anio),
        )

    @classmethod
    def abrir_plantilla_completa(cls):
        plantilla = ruta_plantilla_exogena()
        if not plantilla.is_file():
            raise ExogenaGenerarPlantillaNoEncontradaError()
        rb = open_workbook(str(plantilla), formatting_info=True)
        return rb, xlcopy(rb)

    @classmethod
    def escribir_formato(
        cls,
        *,
        rb,
        wb,
        codigo_formato: int,
        ejecucion_uuid,
        incluir_telefono_en_dir: bool,
        empresa,
    ) -> None:
        handlers = cls._handlers()
        handler = handlers.get(codigo_formato)
        if handler is None:
            raise ExogenaGenerarPlantillaNoEncontradaError()

        hoja_nombre = str(codigo_formato)
        try:
            idx = rb.sheet_names().index(hoja_nombre)
        except ValueError as exc:
            raise ExogenaGenerarPlantillaNoEncontradaError() from exc

        ws = wb.get_sheet(idx)
        cls._limpiar_hoja(
            ws,
            rb.sheet_by_index(idx).ncols,
        )
        handler(ws, ejecucion_uuid, incluir_telefono_en_dir, empresa)

    @classmethod
    def respuesta_todos(cls, wb, *, anio: int, advertencias: List[str]) -> HttpResponse:
        buffer = BytesIO()
        wb.save(buffer)
        buffer.seek(0)
        nombre = f"Anexos_dian_{anio}.xls"
        response = HttpResponse(buffer.read(), content_type="application/vnd.ms-excel")
        response["Content-Disposition"] = f'attachment; filename="{nombre}"'
        if advertencias:
            response["X-Exogena-Advertencias"] = " | ".join(advertencias[:5])
        logger.info("Excel exógena completo generado: %s", nombre)
        return response

    @classmethod
    def advertencias_nit(cls, anio: int) -> List[str]:
        return cls._advertencias_nit(anio)

    @classmethod
    def _abrir_hoja(cls, hoja: str):
        plantilla = ruta_plantilla_exogena()
        if not plantilla.is_file():
            raise ExogenaGenerarPlantillaNoEncontradaError()
        rb = open_workbook(str(plantilla), formatting_info=True)
        try:
            idx = rb.sheet_names().index(hoja)
        except ValueError as exc:
            raise ExogenaGenerarPlantillaNoEncontradaError() from exc
        wb = xlcopy(rb)
        return rb, wb, wb.get_sheet(idx)

    @classmethod
    def _respuesta(
        cls, wb, anio: int, codigo_formato: int, advertencias: List[str]
    ) -> HttpResponse:
        buffer = BytesIO()
        wb.save(buffer)
        buffer.seek(0)
        nombre = f"Anexos_dian_{anio}_{codigo_formato}.xls"
        response = HttpResponse(buffer.read(), content_type="application/vnd.ms-excel")
        response["Content-Disposition"] = f'attachment; filename="{nombre}"'
        if advertencias:
            response["X-Exogena-Advertencias"] = " | ".join(advertencias[:5])
        logger.info("Excel exógena formato %s generado: %s", codigo_formato, nombre)
        return response

    @staticmethod
    def _limpiar_hoja(ws, num_cols: int) -> None:
        for fila in range(FILA_INICIO, FILA_INICIO + 5000):
            for col in range(num_cols):
                ws.write(fila, col, "")

    @staticmethod
    def _redondear(valor: Decimal) -> float:
        return float(valor.quantize(Decimal("1")))

    @classmethod
    def _info(cls, nit, incluir_telefono, empresa):
        return DianExogenaTerceroInfoService.obtener_info_nit(
            nit, incluir_telefono_en_dir=incluir_telefono, empresa=empresa
        )

    @classmethod
    def _escribir_tercero_completo(
        cls, ws, fila, concepto, nit, incluir_telefono, empresa, *, con_direccion=True
    ):
        info = cls._info(nit, incluir_telefono, empresa)
        # A–H: concepto + datos básicos del tercero (nunca como número Excel).
        ws.write(fila, COL_CONCEPTO - 1, concepto if concepto is not None else "")
        ws.write(fila, COL_TIPO_DOC - 1, str(info.codigo_dian or ""))
        ws.write(fila, COL_NIT - 1, str(info.nit_display or ""))
        ws.write(fila, COL_APELLIDO1 - 1, str(info.apellido_1 or ""))
        ws.write(fila, COL_APELLIDO2 - 1, str(info.apellido_2 or ""))
        ws.write(fila, COL_NOMBRE1 - 1, str(info.nombre_1 or ""))
        ws.write(fila, COL_NOMBRE2 - 1, str(info.nombre_2 or ""))
        ws.write(fila, COL_RAZON_SOCIAL - 1, str(info.razon_social or ""))
        if con_direccion:
            ws.write(fila, COL_DIRECCION - 1, str(info.direccion_telefono or ""))
            ws.write(fila, COL_DPTO - 1, str(info.codigo_dane_dpto or ""))
            ws.write(fila, COL_MCP - 1, str(info.codigo_dane_mcp or ""))
        return info

    @classmethod
    def _escribir_identidad_sin_concepto(
        cls, ws, fila, nit, incluir_telefono, empresa, *, con_direccion: bool = False
    ):
        """Layouts 1005/1006/1010: A=tipo doc, B=NIT, D–H nombres/razón."""
        info = cls._info(nit, incluir_telefono, empresa)
        ws.write(fila, COL_A - 1, str(info.codigo_dian or ""))
        ws.write(fila, COL_B - 1, str(info.nit_display or ""))
        ws.write(fila, COL_C - 1, "")
        ws.write(fila, COL_D - 1, str(info.apellido_1 or ""))
        ws.write(fila, COL_E - 1, str(info.apellido_2 or ""))
        ws.write(fila, COL_F - 1, str(info.nombre_1 or ""))
        ws.write(fila, COL_G - 1, str(info.nombre_2 or ""))
        ws.write(fila, COL_H - 1, str(info.razon_social or ""))
        if con_direccion:
            ws.write(fila, COL_I - 1, str(info.direccion_telefono or ""))
            ws.write(fila, COL_J - 1, str(info.codigo_dane_dpto or ""))
            ws.write(fila, COL_K - 1, str(info.codigo_dane_mcp or ""))
            ws.write(fila, COL_L - 1, str(info.codigo_pais or ""))
        return info

    @staticmethod
    def _escribir_valores_numericos(
        ws, fila, valores: Dict[int, Decimal], col_min: int, col_max: int
    ) -> None:
        if col_max < col_min:
            return
        for col in range(col_min, col_max + 1):
            ws.write(
                fila,
                col - 1,
                DianExogenaGenerarExcelService._redondear(
                    valores.get(col, Decimal("0"))
                ),
            )

    @classmethod
    def _resolver_columna_valor(
        cls, codigo_formato: int, columna_destino: str | None
    ) -> Optional[int]:
        """Índice de columna destino si es de cuantía; None si invadiría identidad."""
        try:
            col = DianExogenaColumnaDestinoService.resolver_indice_1based(
                codigo_formato, columna_destino
            )
        except ValueError:
            return None
        if col < primera_columna_valor(codigo_formato):
            return None
        return col

    @classmethod
    def _rango_valores_seguro(cls, codigo_formato: int) -> tuple[int, int]:
        return DianExogenaColumnaDestinoService.rango_indices_valor_desde(
            codigo_formato,
            col_minima_1based=primera_columna_valor(codigo_formato),
        )

    @classmethod
    def _excel_1001(cls, ws, ejecucion_uuid, incluir_telefono, empresa) -> None:
        filas = (
            TmpDianExogenaNitsCuenta.objects.filter(ejecucion_uuid=ejecucion_uuid)
            .values("concepto_dian", "nit", "columna_destino")
            .annotate(valor_t=Sum("valor"))
            .order_by("concepto_dian", "nit", "columna_destino")
        )
        fila = FILA_INICIO
        concepto_actual = nit_actual = None
        valores: Dict[int, Decimal] = {}
        for reg in filas:
            if not reg["valor_t"]:
                continue
            if reg["concepto_dian"] != concepto_actual or reg["nit"] != nit_actual:
                if concepto_actual is not None:
                    cls._escribir_fila_1001(
                        ws,
                        fila,
                        concepto_actual,
                        nit_actual,
                        valores,
                        incluir_telefono,
                        empresa,
                    )
                    fila += 1
                concepto_actual, nit_actual = reg["concepto_dian"], reg["nit"]
                valores = {}
            col = cls._resolver_columna_valor(1001, reg["columna_destino"] or None)
            if col is None:
                continue
            # Conservar signo (modos DC/CD pueden dejar saldo negativo).
            valores[col] = valores.get(col, Decimal("0")) + Decimal(str(reg["valor_t"]))
        if concepto_actual is not None:
            cls._escribir_fila_1001(
                ws,
                fila,
                concepto_actual,
                nit_actual,
                valores,
                incluir_telefono,
                empresa,
            )

    @classmethod
    def _escribir_fila_1001(
        cls, ws, fila, concepto, nit, valores, incluir_telefono, empresa
    ):
        info = cls._escribir_tercero_completo(
            ws, fila, concepto, nit, incluir_telefono, empresa
        )
        ws.write(fila, COL_PAIS - 1, f"'{info.codigo_pais}" if info.codigo_pais else "")
        col_min, col_max = cls._rango_valores_seguro(1001)
        cls._escribir_valores_numericos(ws, fila, valores, col_min, col_max)

    @classmethod
    def _excel_1003(cls, ws, ejecucion_uuid, incluir_telefono, empresa) -> None:
        fila = FILA_INICIO
        for reg in TmpDianExogenaNits.objects.filter(
            ejecucion_uuid=ejecucion_uuid
        ).order_by("concepto_dian", "nit"):
            if abs(reg.valor) < 1:
                continue
            cls._escribir_tercero_completo(
                ws, fila, reg.concepto_dian, reg.nit, incluir_telefono, empresa
            )
            ws.write(fila, COL_M - 1, cls._redondear(reg.valor_base))
            ws.write(fila, COL_N - 1, cls._redondear(reg.valor))
            fila += 1

    @classmethod
    def _excel_1004(cls, ws, ejecucion_uuid, incluir_telefono, empresa) -> None:
        cls._excel_agrupado_nits(
            ws,
            ejecucion_uuid,
            incluir_telefono,
            empresa,
            codigo_formato=1004,
            con_email=True,
        )

    @classmethod
    def _excel_1005(cls, ws, ejecucion_uuid, incluir_telefono, empresa) -> None:
        fila = FILA_INICIO
        nit_ant = None
        for reg in TmpDianExogenaNits.objects.filter(
            ejecucion_uuid=ejecucion_uuid
        ).order_by("nit", "columna_destino"):
            if abs(reg.valor) < 1:
                continue
            if reg.nit != nit_ant:
                if nit_ant is not None:
                    fila += 1
                else:
                    fila = FILA_INICIO
                cls._escribir_identidad_sin_concepto(
                    ws, fila, reg.nit, incluir_telefono, empresa, con_direccion=False
                )
                ws.write(fila, COL_I - 1, 0)
                ws.write(fila, COL_J - 1, 0)
                nit_ant = reg.nit
            col = cls._resolver_columna_valor(1005, reg.columna_destino or None)
            if col is None:
                continue
            ws.write(fila, col - 1, cls._redondear(reg.valor))

    @classmethod
    def _excel_1006(cls, ws, ejecucion_uuid, incluir_telefono, empresa) -> None:
        fila = FILA_INICIO - 1
        nit_ant = None
        for reg in TmpDianExogenaNits.objects.filter(
            ejecucion_uuid=ejecucion_uuid
        ).order_by("nit", "columna_destino"):
            if reg.valor == 0:
                continue
            if reg.nit != nit_ant:
                fila += 1
                cls._escribir_identidad_sin_concepto(
                    ws, fila, reg.nit, incluir_telefono, empresa, con_direccion=False
                )
                for c in range(COL_I, COL_K + 1):
                    ws.write(fila, c - 1, 0)
                nit_ant = reg.nit
            col = cls._resolver_columna_valor(1006, reg.columna_destino or None)
            if col is None:
                continue
            ws.write(fila, col - 1, cls._redondear(reg.valor))

    @classmethod
    def _excel_1007(cls, ws, ejecucion_uuid, incluir_telefono, empresa) -> None:
        fila = FILA_INICIO
        concepto_actual = nit_actual = None
        valores: Dict[int, Decimal] = {}
        devolucion = Decimal("0")
        for reg in TmpDianExogenaNitsCuenta.objects.filter(
            ejecucion_uuid=ejecucion_uuid
        ).order_by("concepto_dian", "nit", "cuenta"):
            if reg.valor == 0 and reg.valor_devolucion == 0:
                continue
            if reg.concepto_dian != concepto_actual or reg.nit != nit_actual:
                if concepto_actual is not None:
                    cls._escribir_fila_1007(
                        ws,
                        fila,
                        concepto_actual,
                        nit_actual,
                        valores,
                        devolucion,
                        incluir_telefono,
                        empresa,
                    )
                    fila += 1
                concepto_actual, nit_actual = reg.concepto_dian, reg.nit
                valores, devolucion = {}, Decimal("0")
            col = cls._resolver_columna_valor(1007, reg.columna_destino or None)
            if col is not None:
                valores[col] = valores.get(col, Decimal("0")) + reg.valor
            devolucion += reg.valor_devolucion
        if concepto_actual is not None:
            cls._escribir_fila_1007(
                ws,
                fila,
                concepto_actual,
                nit_actual,
                valores,
                devolucion,
                incluir_telefono,
                empresa,
            )

    @classmethod
    def _escribir_fila_1007(
        cls, ws, fila, concepto, nit, valores, devolucion, incluir_telefono, empresa
    ):
        info = cls._escribir_tercero_completo(
            ws, fila, concepto, nit, incluir_telefono, empresa, con_direccion=False
        )
        ws.write(fila, COL_I - 1, f"'{info.codigo_pais}" if info.codigo_pais else "")
        # J = ingresos brutos; K = devoluciones (no proviene del catálogo de destino).
        ws.write(fila, COL_J - 1, cls._redondear(valores.get(COL_J, Decimal("0"))))
        ws.write(fila, COL_K - 1, cls._redondear(devolucion))

    @classmethod
    def _excel_1008_1009(cls, ws, ejecucion_uuid, incluir_telefono, empresa) -> None:
        fila = FILA_INICIO
        for reg in TmpDianExogenaNits.objects.filter(
            ejecucion_uuid=ejecucion_uuid
        ).order_by("concepto_dian", "nit"):
            if abs(reg.valor) < 1:
                continue
            cls._escribir_tercero_completo(
                ws, fila, reg.concepto_dian, reg.nit, incluir_telefono, empresa
            )
            ws.write(fila, COL_N - 1, cls._redondear(reg.valor))
            fila += 1

    @classmethod
    def _excel_1010(cls, ws, ejecucion_uuid, incluir_telefono, empresa) -> None:
        filas = (
            TmpDianExogenaNits.objects.filter(ejecucion_uuid=ejecucion_uuid)
            .values("nit", "columna_destino")
            .annotate(valor_t=Sum("valor"))
            .order_by("nit", "columna_destino")
        )
        fila = FILA_INICIO
        nit_ant = None
        for reg in filas:
            if not reg["valor_t"]:
                continue
            if reg["nit"] != nit_ant:
                if nit_ant is not None:
                    fila += 1
                else:
                    fila = FILA_INICIO
                cls._escribir_identidad_sin_concepto(
                    ws,
                    fila,
                    reg["nit"],
                    incluir_telefono,
                    empresa,
                    con_direccion=True,
                )
                for c in range(COL_M, COL_O + 1):
                    ws.write(fila, c - 1, 0)
                nit_ant = reg["nit"]
            col = cls._resolver_columna_valor(1010, reg["columna_destino"] or None)
            if col is None:
                continue
            ws.write(fila, col - 1, cls._redondear(Decimal(str(reg["valor_t"]))))

    @classmethod
    def _excel_1011(cls, ws, ejecucion_uuid, incluir_telefono, empresa) -> None:
        fila = FILA_INICIO
        for reg in TmpDianExogenaNits.objects.filter(ejecucion_uuid=ejecucion_uuid):
            if abs(reg.valor) < 1:
                continue
            ws.write(fila, COL_A - 1, reg.concepto_dian)
            ws.write(fila, COL_B - 1, cls._redondear(reg.valor))
            fila += 1

    @classmethod
    def _excel_1012(cls, ws, ejecucion_uuid, incluir_telefono, empresa) -> None:
        fila = FILA_INICIO
        for reg in TmpDianExogenaNits.objects.filter(ejecucion_uuid=ejecucion_uuid):
            if abs(reg.valor) < 1:
                continue
            info = cls._escribir_tercero_completo(
                ws,
                fila,
                reg.concepto_dian,
                reg.nit,
                incluir_telefono,
                empresa,
                con_direccion=False,
            )
            ws.write(
                fila, COL_J - 1, f"'{info.codigo_pais}" if info.codigo_pais else ""
            )
            ws.write(fila, COL_K - 1, cls._redondear(reg.valor))
            fila += 1

    @classmethod
    def _excel_2275(cls, ws, ejecucion_uuid, incluir_telefono, empresa) -> None:
        fila = FILA_INICIO
        for reg in TmpDianExogenaNits.objects.filter(ejecucion_uuid=ejecucion_uuid):
            if abs(reg.valor) < 1:
                continue
            info = cls._info(reg.nit, incluir_telefono, empresa)
            ws.write(
                fila,
                COL_A - 1,
                reg.concepto_dian if reg.concepto_dian is not None else "",
            )
            ws.write(fila, COL_B - 1, str(info.codigo_dian or ""))
            ws.write(fila, COL_C - 1, str(info.nit_display or ""))
            ws.write(fila, COL_D - 1, str(info.apellido_1 or ""))
            ws.write(fila, COL_E - 1, str(info.apellido_2 or ""))
            ws.write(fila, COL_F - 1, str(info.nombre_1 or ""))
            ws.write(fila, COL_G - 1, str(info.nombre_2 or ""))
            ws.write(fila, COL_H - 1, str(info.razon_social or ""))
            ws.write(fila, COL_I - 1, str(info.direccion_telefono or ""))
            ws.write(fila, COL_J - 1, str(info.codigo_dane_dpto or ""))
            ws.write(fila, COL_K - 1, str(info.codigo_dane_mcp or ""))
            ws.write(fila, COL_L - 1, str(info.codigo_pais or ""))
            ws.write(fila, COL_M - 1, "")
            ws.write(fila, COL_N - 1, cls._redondear(reg.valor))
            fila += 1

    @classmethod
    def _excel_2276(cls, ws, ejecucion_uuid, incluir_telefono, empresa) -> None:
        dpto_emp, mcp_emp, _ = DianExogenaTerceroInfoService.codigos_ubicacion_empresa(
            empresa
        )
        col_min, col_max = cls._rango_valores_seguro(2276)
        fila_actual = None
        concepto_actual = nit_actual = None
        valores: Dict[int, Decimal] = {}

        registros = TmpDianExogenaNitsCuenta.objects.filter(
            ejecucion_uuid=ejecucion_uuid
        ).order_by("concepto_dian", "nit", "columna_destino")

        for reg in registros:
            if reg.valor == 0:
                continue
            if reg.concepto_dian != concepto_actual or reg.nit != nit_actual:
                if concepto_actual is not None:
                    cls._escribir_fila_2276(
                        ws,
                        fila_actual,
                        concepto_actual,
                        nit_actual,
                        valores,
                        incluir_telefono,
                        empresa,
                        dpto_emp,
                        mcp_emp,
                        col_min,
                        col_max,
                    )
                concepto_actual = reg.concepto_dian
                nit_actual = reg.nit
                fila_actual = FILA_INICIO if fila_actual is None else fila_actual + 1
                valores = {col: Decimal("0") for col in range(col_min, col_max + 1)}

            col = cls._resolver_columna_valor(2276, reg.columna_destino or None)
            if col is None:
                continue
            valores[col] = valores.get(col, Decimal("0")) + reg.valor

        if concepto_actual is not None:
            cls._escribir_fila_2276(
                ws,
                fila_actual,
                concepto_actual,
                nit_actual,
                valores,
                incluir_telefono,
                empresa,
                dpto_emp,
                mcp_emp,
                col_min,
                col_max,
            )

    @classmethod
    def _escribir_fila_2276(
        cls,
        ws,
        fila,
        concepto,
        nit,
        valores,
        incluir_telefono,
        empresa,
        dpto_emp,
        mcp_emp,
        col_min,
        col_max,
    ) -> None:
        info = cls._info(nit, incluir_telefono, empresa)
        ws.write(fila, COL_A - 1, concepto if concepto is not None else "")
        ws.write(fila, COL_B - 1, str(info.codigo_dian or ""))
        ws.write(fila, COL_C - 1, str(info.nit_display or ""))
        ws.write(fila, COL_D - 1, str(info.apellido_1 or ""))
        ws.write(fila, COL_E - 1, str(info.apellido_2 or ""))
        ws.write(fila, COL_F - 1, str(info.nombre_1 or ""))
        ws.write(fila, COL_G - 1, str(info.nombre_2 or ""))
        ws.write(fila, COL_H - 1, str(info.direccion_telefono or ""))
        ws.write(fila, COL_I - 1, str(dpto_emp or ""))
        ws.write(fila, COL_J - 1, str(mcp_emp or ""))
        ws.write(fila, COL_K - 1, str(info.codigo_pais or ""))
        cls._escribir_valores_numericos(ws, fila, valores, col_min, col_max)

    @classmethod
    def _excel_1647(cls, ws, ejecucion_uuid, incluir_telefono, empresa) -> None:
        fila = FILA_INICIO
        for reg in TmpDianExogenaFormato1647.objects.filter(
            ejecucion_uuid=ejecucion_uuid
        ):
            ws.write(
                fila,
                COL_A - 1,
                reg.concepto_dian if reg.concepto_dian is not None else "",
            )
            ws.write(fila, COL_B - 1, str(reg.tercero_origen_tipo_ident or ""))
            ws.write(fila, COL_C - 1, str(reg.tercero_origen_nit or ""))
            ws.write(fila, COL_D - 1, str(reg.tercero_origen_dv or ""))
            ws.write(fila, COL_E - 1, str(reg.tercero_origen_apellido1 or ""))
            ws.write(fila, COL_F - 1, str(reg.tercero_origen_apellido2 or ""))
            ws.write(fila, COL_G - 1, str(reg.tercero_origen_nombre1 or ""))
            ws.write(fila, COL_H - 1, str(reg.tercero_origen_nombre2 or ""))
            ws.write(fila, COL_I - 1, str(reg.tercero_origen_razon_social or ""))
            ws.write(fila, COL_J - 1, str(reg.tercero_origen_pais or ""))
            ws.write(fila, COL_K - 1, cls._redondear(reg.valor_operacion))
            ws.write(fila, COL_L - 1, cls._redondear(reg.valor_reintegro))
            ws.write(fila, COL_M - 1, cls._redondear(reg.valor_retencion))
            ws.write(fila, COL_N - 1, str(reg.tercero_destino_tipo_ident or ""))
            ws.write(fila, COL_O - 1, str(reg.tercero_destino_nit or ""))
            ws.write(fila, COL_P - 1, str(reg.tercero_destino_apellido1 or ""))
            ws.write(fila, COL_Q - 1, str(reg.tercero_destino_apellido2 or ""))
            ws.write(fila, COL_R - 1, str(reg.tercero_destino_nombre1 or ""))
            ws.write(fila, COL_S - 1, str(reg.tercero_destino_nombre2 or ""))
            ws.write(fila, COL_T - 1, str(reg.tercero_destino_razon_social or ""))
            ws.write(fila, COL_U - 1, str(reg.tercero_destino_direccion or ""))
            ws.write(fila, COL_V - 1, str(reg.tercero_destino_departamento or ""))
            ws.write(fila, COL_W - 1, str(reg.tercero_destino_municipio or ""))
            ws.write(fila, COL_X - 1, str(reg.tercero_destino_pais or ""))
            fila += 1

    @classmethod
    def _excel_agrupado_nits(
        cls,
        ws,
        ejecucion_uuid,
        incluir_telefono,
        empresa,
        *,
        codigo_formato: int,
        con_email: bool,
    ) -> None:
        fila = FILA_INICIO
        concepto_actual = nit_actual = None
        valores: Dict[int, Decimal] = {}
        for reg in TmpDianExogenaNits.objects.filter(
            ejecucion_uuid=ejecucion_uuid
        ).order_by("concepto_dian", "nit", "columna_destino"):
            if reg.valor == 0:
                continue
            if reg.concepto_dian != concepto_actual or reg.nit != nit_actual:
                if concepto_actual is not None:
                    cls._escribir_fila_agrupada(
                        ws,
                        fila,
                        concepto_actual,
                        nit_actual,
                        valores,
                        incluir_telefono,
                        empresa,
                        codigo_formato,
                        con_email,
                    )
                    fila += 1
                concepto_actual, nit_actual = reg.concepto_dian, reg.nit
                valores = {}
            col = cls._resolver_columna_valor(
                codigo_formato, reg.columna_destino or None
            )
            if col is None:
                continue
            valores[col] = valores.get(col, Decimal("0")) + reg.valor
        if concepto_actual is not None:
            cls._escribir_fila_agrupada(
                ws,
                fila,
                concepto_actual,
                nit_actual,
                valores,
                incluir_telefono,
                empresa,
                codigo_formato,
                con_email,
            )

    @classmethod
    def _escribir_fila_agrupada(
        cls,
        ws,
        fila,
        concepto,
        nit,
        valores,
        incluir_telefono,
        empresa,
        codigo_formato,
        con_email,
    ):
        info = cls._escribir_tercero_completo(
            ws, fila, concepto, nit, incluir_telefono, empresa, con_direccion=True
        )
        ws.write(fila, COL_PAIS - 1, str(info.codigo_pais or ""))
        if con_email:
            ws.write(fila, COL_M - 1, "")
        col_min, col_max = cls._rango_valores_seguro(codigo_formato)
        if valores:
            col_max = max(col_max, max(valores.keys()))
        for col in range(col_min, col_max + 1):
            v = valores.get(col, Decimal("0"))
            ws.write(fila, col - 1, cls._redondear(v))

    @staticmethod
    def _advertencias_nit(anio: int) -> List[str]:
        from ewoa.contabilidad.models.documento_ct_item import DocumentoCtItem

        qs = (
            DocumentoCtItem.objects.filter(
                documento__anio=anio,
                documento__anulado=False,
                cuenta_contable__requiere_nit=True,
                tercero__isnull=True,
            )
            .exclude(documento__mes=13)
            .values_list("cuenta_contable__cuenta_contable", flat=True)
            .distinct()[:10]
        )
        cuentas = list(qs)
        if not cuentas:
            return []
        return ["Cuentas con movimiento sin NIT: " + ", ".join(cuentas)]
