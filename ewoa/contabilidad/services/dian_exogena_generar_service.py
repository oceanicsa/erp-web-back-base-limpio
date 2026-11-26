"""Orquestador — generación información exógena DIAN."""

from __future__ import annotations

import logging
import uuid
from decimal import Decimal
from typing import Any, Dict

from django.contrib.auth.models import AbstractUser
from django.db import transaction
from django.http import HttpResponse

from ewoa.audit.utils import create_log_manual
from ewoa.contabilidad.constants.dian_exogena_generar import FORMATOS_IMPLEMENTADOS
from ewoa.contabilidad.errors.errores_exogena_generar import (
    ExogenaGenerarCuantiaMinimaInvalidaError,
    ExogenaGenerarCuentaAnticipoRequeridaError,
    ExogenaGenerarDatoRequeridoError,
    ExogenaGenerarFormatoInactivoError,
    ExogenaGenerarFormatoNoEncontradoError,
    ExogenaGenerarFormatoNoImplementadoError,
    ExogenaGenerarPermissionError,
    ExogenaGenerarUvtAnioNoEncontradoError,
)
from ewoa.contabilidad.models.dian_exogena import DianExogenaFormato
from ewoa.contabilidad.models.dian_exogena_tmp import (
    TmpDianExogenaFormato1647,
    TmpDianExogenaNits,
    TmpDianExogenaNitsCuenta,
)
from ewoa.contabilidad.services.dian_exogena_generar_excel_service import (
    DianExogenaGenerarExcelService,
)
from ewoa.contabilidad.services.dian_exogena_generar_procesador import (
    DianExogenaGenerarProcesador,
)
from ewoa.contabilidad.utils.exogena_formato_utils import (
    calcular_cuantia_minima_pesos,
    obtener_valor_uvt_vigente,
    resolve_db_alias,
)

logger = logging.getLogger(__name__)


class DianExogenaGenerarService:
    @classmethod
    def generar_formato(
        cls, user: AbstractUser, datos: Dict[str, Any], request=None
    ) -> HttpResponse:
        cls._validar_permiso(user)
        formato_id = datos.get("formato")
        anio = datos.get("anio")
        if formato_id is None:
            raise ExogenaGenerarDatoRequeridoError("formato")
        if anio is None:
            raise ExogenaGenerarDatoRequeridoError("anio")

        incluir_telefono = bool(datos.get("incluir_telefono_en_dir", False))
        cuantia_uvts_override = datos.get("cuantia_minina_uvts")

        if (
            cuantia_uvts_override is not None
            and Decimal(str(cuantia_uvts_override)) < 0
        ):
            raise ExogenaGenerarCuantiaMinimaInvalidaError()

        try:
            formato = DianExogenaFormato.objects.get(pk=int(formato_id))
        except (DianExogenaFormato.DoesNotExist, TypeError, ValueError) as exc:
            raise ExogenaGenerarFormatoNoEncontradoError() from exc

        if not formato.activo:
            raise ExogenaGenerarFormatoInactivoError()

        if formato.formato not in FORMATOS_IMPLEMENTADOS:
            raise ExogenaGenerarFormatoNoImplementadoError(formato.formato)

        cuenta_anticipo = str(datos.get("cuenta_anticipo") or "").strip()
        solo_terceros_empleado = bool(datos.get("solo_terceros_empleado", False))
        if formato.formato == 1647 and not cuenta_anticipo:
            raise ExogenaGenerarCuentaAnticipoRequeridaError()

        cuantia_uvts = (
            Decimal(str(cuantia_uvts_override))
            if cuantia_uvts_override is not None
            else formato.cuantia_minima_uvts
        )
        cuantia_minima_pesos = cls._cuantia_minima_pesos_o_error(
            cuantia_uvts, using=resolve_db_alias(formato), anio=int(anio)
        )

        ejecucion_uuid = uuid.uuid4()
        empresa = getattr(user, "empresa", None)

        with transaction.atomic():
            cls._limpiar_ejecucion(ejecucion_uuid)
            DianExogenaGenerarProcesador.procesar(
                codigo_formato=formato.formato,
                ejecucion_uuid=ejecucion_uuid,
                formato=formato,
                anio=int(anio),
                cuantia_minima_pesos=cuantia_minima_pesos,
                solo_terceros_empleado=solo_terceros_empleado,
                cuenta_anticipo=cuenta_anticipo,
            )

        try:
            response = DianExogenaGenerarExcelService.generar(
                codigo_formato=formato.formato,
                ejecucion_uuid=ejecucion_uuid,
                anio=int(anio),
                incluir_telefono_en_dir=incluir_telefono,
                empresa=empresa,
            )
        finally:
            cls._limpiar_ejecucion(ejecucion_uuid)

        cls._registrar_log(request, formato, int(anio))
        return response

    @classmethod
    def generar_todos(
        cls, user: AbstractUser, datos: Dict[str, Any], request=None
    ) -> HttpResponse:
        cls._validar_permiso(user)
        anio = datos.get("anio")
        if anio is None:
            raise ExogenaGenerarDatoRequeridoError("anio")

        incluir_telefono = bool(datos.get("incluir_telefono_en_dir", False))
        cuantia_uvts_global = datos.get("cuantia_minina_uvts")
        cuenta_anticipo = str(datos.get("cuenta_anticipo") or "").strip()
        solo_terceros_empleado = bool(datos.get("solo_terceros_empleado", False))

        if cuantia_uvts_global is not None and Decimal(str(cuantia_uvts_global)) < 0:
            raise ExogenaGenerarCuantiaMinimaInvalidaError()

        formatos = list(
            DianExogenaFormato.objects.filter(
                activo=True,
                formato__in=FORMATOS_IMPLEMENTADOS,
            ).order_by("formato")
        )

        if any(f.formato == 1647 for f in formatos) and not cuenta_anticipo:
            raise ExogenaGenerarCuentaAnticipoRequeridaError()

        empresa = getattr(user, "empresa", None)
        rb, wb = DianExogenaGenerarExcelService.abrir_plantilla_completa()

        for formato in formatos:
            cuantia_uvts = (
                Decimal(str(cuantia_uvts_global))
                if cuantia_uvts_global is not None
                else formato.cuantia_minima_uvts
            )
            cuantia_minima_pesos = cls._cuantia_minima_pesos_o_error(
                cuantia_uvts, using=resolve_db_alias(formato), anio=int(anio)
            )
            ejecucion_uuid = uuid.uuid4()

            with transaction.atomic():
                cls._limpiar_ejecucion(ejecucion_uuid)
                DianExogenaGenerarProcesador.procesar(
                    codigo_formato=formato.formato,
                    ejecucion_uuid=ejecucion_uuid,
                    formato=formato,
                    anio=int(anio),
                    cuantia_minima_pesos=cuantia_minima_pesos,
                    solo_terceros_empleado=solo_terceros_empleado,
                    cuenta_anticipo=cuenta_anticipo,
                )

            try:
                DianExogenaGenerarExcelService.escribir_formato(
                    rb=rb,
                    wb=wb,
                    codigo_formato=formato.formato,
                    ejecucion_uuid=ejecucion_uuid,
                    incluir_telefono_en_dir=incluir_telefono,
                    empresa=empresa,
                )
            finally:
                cls._limpiar_ejecucion(ejecucion_uuid)

        response = DianExogenaGenerarExcelService.respuesta_todos(
            wb,
            anio=int(anio),
            advertencias=DianExogenaGenerarExcelService.advertencias_nit(int(anio)),
        )

        cls._registrar_log_todos(request, int(anio), [f.formato for f in formatos])
        return response

    @staticmethod
    def _registrar_log_todos(request, anio: int, codigos: list[int]) -> None:
        if request is None:
            return
        create_log_manual(
            request,
            f"Generar todos los formatos exógena año {anio}",
            additional_data={
                "origen": "Formato Exógena",
                "tipo_accion": "generar_todos",
                "anio": anio,
                "formatos": codigos,
            },
        )

    @staticmethod
    def _cuantia_minima_pesos_o_error(
        cuantia_uvts: Decimal, *, using: str, anio: int
    ) -> Decimal:
        """Convierte UVTs a pesos; si hay umbral y falta UVT del año, bloquea."""
        if (
            cuantia_uvts > 0
            and obtener_valor_uvt_vigente(using=using, anio=anio) is None
        ):
            raise ExogenaGenerarUvtAnioNoEncontradoError(anio)
        return calcular_cuantia_minima_pesos(cuantia_uvts, using=using, anio=anio)

    @staticmethod
    def _validar_permiso(user: AbstractUser | None) -> None:
        if user is None or not user.has_perm(
            "contabilidad.dianexogenaformato_generate"
        ):
            raise ExogenaGenerarPermissionError()

    @staticmethod
    def _limpiar_ejecucion(ejecucion_uuid) -> None:
        TmpDianExogenaNitsCuenta.objects.filter(ejecucion_uuid=ejecucion_uuid).delete()
        TmpDianExogenaNits.objects.filter(ejecucion_uuid=ejecucion_uuid).delete()
        TmpDianExogenaFormato1647.objects.filter(ejecucion_uuid=ejecucion_uuid).delete()

    @staticmethod
    def _registrar_log(request, formato: DianExogenaFormato, anio: int) -> None:
        if request is None:
            return
        create_log_manual(
            request,
            f"Generar formato exógena {formato.formato} año {anio}",
            additional_data={
                "origen": "Formato Exógena",
                "tipo_accion": "generar",
                "formato": formato.formato,
                "anio": anio,
            },
        )
