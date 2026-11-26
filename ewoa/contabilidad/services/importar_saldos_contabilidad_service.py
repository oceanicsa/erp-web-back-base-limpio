"""
Importación masiva de saldos de cuentas contables desde Excel.
"""

# pylint: disable=too-many-instance-attributes,too-many-return-statements
# pylint: disable=too-many-arguments,broad-exception-caught,try-except-raise

from __future__ import annotations

import json
import logging
from calendar import monthrange
from types import SimpleNamespace
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, List, Optional, Tuple, Type, Union

from django.contrib.auth.models import AbstractUser
from django.db import IntegrityError

from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.common.models.tercero import Tercero
from ewoa.contabilidad.constants.saldos_contabilidad_importacion_constants import (
    CODIGO_TIPO_COMPROBANTE_SALDOS_INICIALES,
    OBSERVACION_SALDOS_CUENTAS_CONTABLES,
)
from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_importar_saldos_contabilidad import (
    ImportarSaldosContabilidadError,
)
from ewoa.contabilidad.models.cuenta_base_retencion import CuentaBaseRetencion
from ewoa.contabilidad.models.documento_ct import (
    DocumentoCt,
    EstadoEdicionDocumentoCtChoices,
)
from ewoa.contabilidad.models.documento_ct_item import (
    DebitoCreditoChoices,
    DocumentoCtItem,
)
from ewoa.contabilidad.models.importacion_saldos_contabilidad import (
    ImportacionSaldosContabilidadEjecucion,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas, TipoCuentaChoices
from ewoa.contabilidad.models.tipo_comprobante import (
    ClaseDocumentoComprobanteChoices,
    TipoComprobante,
)
from ewoa.contabilidad.services.documento_ct_service import recalcular_totales_documento
from ewoa.contabilidad.services.importar_saldos_cuentas_puc_service import (
    ERROR_CUENTA_NO_EXISTE,
    CuentaPendienteImportacionSaldos,
    crear_cuentas_desde_definiciones_importacion,
    crear_cuentas_importacion_saldos_con_errores,
    detectar_cuentas_faltantes_en_archivo,
    mapa_cuentas_pendientes_desde_definiciones,
    validar_definiciones_cubren_faltantes,
)
from ewoa.contabilidad.services.tipo_comprobante_consecutivo_service import (
    TipoComprobanteConsecutivoService,
)
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.importer.models.interface import ImportModelInterface
from ewoa.importer.utils import get_import_instances_from_excel
from ewoa.importer.validacion_importacion import (
    mensaje_excepcion_importacion,
    normalizar_identificacion_excel,
)
from ewoa.inventory.models.bodega import Bodega

LOGGER = logging.getLogger(__name__)

_SOLUCION_CORREGIR_FILA = "Corrija el valor en el archivo e importe nuevamente."
_SOLUCION_CAMPO_OBLIGATORIO = "Complete el campo indicado en la fila correspondiente."

_MAPA_COLUMNA_LLAVE = {
    "Cuenta contable": "cuenta_contable",
    "Saldo": "saldo",
    "Naturaleza (D/C)": "naturaleza",
    "NIT tercero": "tercero_identificacion",
    "Centro de costo": "centro_costo_descripcion",
    "Tarifa": "tarifa",
}


@dataclass
class FilaSaldosValidada:
    cuenta: PlanDeCuentas | CuentaPendienteImportacionSaldos
    valor_movimiento: Decimal
    debito_credito: str
    tercero: Tercero | None
    centro_costo: CentroDeCosto | None
    tarifa_origen: Decimal
    valor_tarifa_origen: Decimal
    base_tarifa_origen: Decimal
    tarifa_iva_origen: Decimal


@dataclass
class ImportarSaldosContabilidadContext:
    user: AbstractUser
    bodega: Bodega
    periodo: Periodo
    fecha_documento: date
    confirmar_descuadrado: bool
    cuentas_pendientes: Dict[str, CuentaPendienteImportacionSaldos] | None = None


class ImportarSaldosContabilidadService:
    @classmethod
    def validate_permission(cls, user: AbstractUser) -> None:
        if not user.is_authenticated or not user.has_perm(
            "contabilidad.add_documentoct"
        ):
            raise ImportarSaldosContabilidadError(
                code="IMPSAL_001",
                message="No tiene permiso para importar saldos contables.",
                solution="Solicite permisos al administrador del sistema.",
                field="permiso",
                status_code=403,
            )

    @classmethod
    def _validar_permiso_crear_puc(cls, user: AbstractUser) -> None:
        if not user.has_perm("contabilidad.add_plandecuentas"):
            raise ImportarSaldosContabilidadError(
                code="IMPSAL_020",
                message="No tiene permiso para crear cuentas en el plan de cuentas.",
                solution=(
                    "Solicite permiso de adición en Plan de Cuentas o cree las "
                    "cuentas manualmente antes de importar."
                ),
                field="permiso",
                status_code=403,
            )

    @classmethod
    def _parse_bool(cls, valor: Any) -> bool:
        if isinstance(valor, bool):
            return valor
        return str(valor or "").strip().lower() in {"1", "true", "si", "sí", "yes"}

    @classmethod
    def resolve_periodo(cls, periodo_id: Any) -> Periodo:
        if periodo_id in (None, ""):
            raise ImportarSaldosContabilidadError(
                code="IMPSAL_002",
                message="Debe indicar el periodo contable para la importación.",
                solution="Seleccione un periodo contable abierto.",
                field="periodo",
            )
        try:
            periodo = Periodo.objects.get(pk=int(periodo_id))
        except (Periodo.DoesNotExist, TypeError, ValueError):
            raise ImportarSaldosContabilidadError(
                code="IMPSAL_003",
                message="El periodo contable indicado no existe.",
                solution="Seleccione un periodo registrado en el sistema.",
                field="periodo",
            ) from None
        if periodo.estado != EstadoPeriodoChoices.ABIERTO:
            raise ImportarSaldosContabilidadError(
                code="IMPSAL_004",
                message="El periodo contable seleccionado está cerrado.",
                solution="Abra el periodo o seleccione uno abierto.",
                field="periodo",
            )
        if periodo.mes == 13:
            raise ImportarSaldosContabilidadError(
                code="IMPSAL_015",
                message=(
                    "No se permite importar saldos en el periodo de cierre anual "
                    "(mes 13)."
                ),
                solution="Seleccione un periodo mensual (mes 1 a 12).",
                field="periodo",
            )
        return periodo

    @classmethod
    def resolve_bodega(cls, bodega_id: Any) -> Bodega:
        if bodega_id not in (None, ""):
            try:
                return Bodega.objects.get(pk=int(bodega_id), activo=True)
            except (Bodega.DoesNotExist, TypeError, ValueError):
                raise ImportarSaldosContabilidadError(
                    code="IMPSAL_005",
                    message="La bodega indicada no existe o está inactiva.",
                    solution="Seleccione una bodega activa registrada en el sistema.",
                    field="bodega",
                ) from None

        activas = list(Bodega.objects.filter(activo=True).order_by("id"))
        if not activas:
            raise ImportarSaldosContabilidadError(
                code="IMPSAL_006",
                message="No hay bodegas activas para asignar el consecutivo contable.",
                solution="Configure al menos una bodega activa.",
                field="bodega",
            )
        if len(activas) > 1:
            raise ImportarSaldosContabilidadError(
                code="IMPSAL_014",
                message=(
                    "Debe indicar la bodega para la importación "
                    "cuando hay más de una bodega activa."
                ),
                solution="Seleccione la bodega que define el prefijo y consecutivo.",
                field="bodega",
            )
        return activas[0]

    @classmethod
    def obtener_tipo_comprobante(cls) -> TipoComprobante:
        tipo = TipoComprobante.objects.filter(
            codigo=CODIGO_TIPO_COMPROBANTE_SALDOS_INICIALES, activo=True
        ).first()
        if tipo is None:
            tipo = (
                TipoComprobante.objects.filter(
                    clase_documento=ClaseDocumentoComprobanteChoices.SALDOS_INICIALES,
                    activo=True,
                )
                .order_by("id")
                .first()
            )
        if tipo is None:
            raise ImportarSaldosContabilidadError(
                code="IMPSAL_007",
                message=(
                    "No existe tipo de comprobante de saldos iniciales configurado."
                ),
                solution=(
                    "Cree y active un tipo de comprobante con clase "
                    "«Saldos Iniciales» (código sugerido: SI)."
                ),
                field="tipo_comprobante",
            )
        return tipo

    @classmethod
    def _validar_periodo_sin_documento_saldos(
        cls, tipo: TipoComprobante, periodo: Periodo
    ) -> None:
        if DocumentoCt.objects.filter(
            tipo_comprobante=tipo,
            anio=periodo.anio,
            mes=periodo.mes,
            anulado=False,
        ).exists():
            raise ImportarSaldosContabilidadError(
                code="IMPSAL_013",
                message="Ya existe un documento de saldos iniciales para este periodo.",
                solution="Anule el documento anterior antes de volver a importar.",
                field="periodo",
            )

    @classmethod
    def ultimo_dia_periodo(cls, anio: int, mes: int) -> int:
        if mes == 13:
            return 31
        return monthrange(anio, mes)[1]

    @classmethod
    def fecha_lookup_cuenta_base(cls, periodo: Periodo) -> date:
        if periodo.mes == 13:
            return date(periodo.anio, 12, 31)
        dia = cls.ultimo_dia_periodo(periodo.anio, periodo.mes)
        return date(periodo.anio, periodo.mes, dia)

    @classmethod
    def _fila_excel_instancia(cls, inst: Any, fallback: int) -> int:
        return int(getattr(inst, "_excel_fila", fallback))

    @classmethod
    def _resolver_cuenta(
        cls,
        codigo_raw: Any,
        *,
        cuentas_pendientes: Dict[str, CuentaPendienteImportacionSaldos] | None = None,
    ) -> tuple[
        PlanDeCuentas | CuentaPendienteImportacionSaldos | None,
        str | None,
        str | None,
    ]:
        codigo = str(codigo_raw or "").strip()
        if not codigo:
            return None, "La cuenta contable es obligatoria.", None
        cuenta = PlanDeCuentas.objects.filter(cuenta_contable=codigo).first()
        if cuenta is None:
            pendiente = (cuentas_pendientes or {}).get(codigo)
            if pendiente is not None:
                return pendiente, None, None
            return (
                None,
                f"No existe la cuenta contable {codigo}.",
                ERROR_CUENTA_NO_EXISTE,
            )
        if not cuenta.activo:
            return None, f"La cuenta contable {codigo} no está activa.", None
        if cuenta.tipo_cuenta != TipoCuentaChoices.DETALLE:
            return (
                None,
                f"La cuenta contable {codigo} debe ser de tipo detalle/movimiento.",
                None,
            )
        return cuenta, None, None

    @classmethod
    def _resolver_naturaleza(cls, valor: Any) -> str | None:
        dc = str(valor or "").strip().upper()
        if dc in (DebitoCreditoChoices.DEBITO, DebitoCreditoChoices.CREDITO):
            return dc
        if dc in {"DEBITO", "DÉBITO", "DEB"}:
            return DebitoCreditoChoices.DEBITO
        if dc in {"CREDITO", "CRÉDITO", "CRE"}:
            return DebitoCreditoChoices.CREDITO
        return None

    @classmethod
    def _resolver_tercero(cls, nit_raw: Any) -> Tercero | str | None:
        nit = normalizar_identificacion_excel(nit_raw)
        if not nit:
            return None
        tercero = Tercero.objects.filter(identificacion=nit).first()
        if tercero is None:
            return f"No existe tercero con identificación {nit}."
        if not tercero.activo:
            return f"El tercero {nit} no está activo."
        return tercero

    @classmethod
    def _resolver_centro_costo(cls, descripcion_raw: Any) -> CentroDeCosto | str | None:
        descripcion = str(descripcion_raw or "").strip()
        if not descripcion:
            return None
        centros = list(
            CentroDeCosto.objects.filter(descripcion__iexact=descripcion, activo=True)
        )
        if not centros:
            return f"No existe centro de costo activo con descripción «{descripcion}»."
        if len(centros) > 1:
            return (
                "Existen varios centros de costo activos con descripción "
                f"«{descripcion}»."
            )
        return centros[0]

    @classmethod
    def _resolver_tarifa_cuenta_base(
        cls,
        cuenta: PlanDeCuentas,
        valor_movimiento: Decimal,
        tarifa_excel: Any,
        fecha_documento: date,
    ) -> tuple[Decimal, Decimal, Decimal, Decimal] | str:
        tiene_tarifa_excel = tarifa_excel not in (None, "")
        if not isinstance(cuenta, PlanDeCuentas):
            if tiene_tarifa_excel:
                return (
                    f"La cuenta {cuenta.cuenta_contable} no está configurada "
                    "como cuenta con base/retención; no aplique tarifa en el archivo."
                )
            return Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0")

        config = (
            CuentaBaseRetencion.objects.filter(
                cuenta_contable=cuenta,
                fecha__lte=fecha_documento,
            )
            .order_by("-fecha")
            .first()
        )

        if config is None:
            if tiene_tarifa_excel:
                return (
                    f"La cuenta {cuenta.cuenta_contable} no está configurada "
                    "como cuenta con base/retención; no aplique tarifa en el archivo."
                )
            return Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0")

        porcentaje: Decimal | None = None
        if tiene_tarifa_excel:
            try:
                porcentaje = Decimal(str(tarifa_excel))
            except Exception:
                return "La tarifa indicada no es numérica."
        else:
            porcentaje = config.porcentaje

        if porcentaje is None or porcentaje <= 0:
            return f"La cuenta {cuenta.cuenta_contable} requiere tarifa mayor a cero."

        valor_tarifa = valor_movimiento
        base = (valor_movimiento * Decimal("100") / porcentaje).quantize(
            Decimal("0.000001"), rounding=ROUND_HALF_UP
        )
        return porcentaje, valor_tarifa, base, Decimal("0")

    @classmethod
    def validar_fila(
        cls, fila: Any, ctx: ImportarSaldosContabilidadContext
    ) -> Union[FilaSaldosValidada, str]:
        cuenta_result, msg_cuenta, _tipo_cuenta = cls._resolver_cuenta(
            fila.cuenta_contable,
            cuentas_pendientes=ctx.cuentas_pendientes,
        )
        if msg_cuenta:
            return msg_cuenta

        if fila.saldo is None:
            return "El saldo es obligatorio."
        try:
            valor = Decimal(str(fila.saldo))
        except Exception:
            return "El saldo no es numérico."
        if valor <= 0:
            return "El saldo debe ser mayor a cero."

        naturaleza = cls._resolver_naturaleza(fila.naturaleza)
        if naturaleza is None:
            return "La naturaleza debe ser D (débito) o C (crédito)."

        tercero_result = cls._resolver_tercero(fila.tercero_identificacion)
        if isinstance(tercero_result, str):
            return tercero_result
        if cuenta_result.requiere_nit and tercero_result is None:
            return f"La cuenta {cuenta_result.cuenta_contable} requiere NIT de tercero."
        if not cuenta_result.requiere_nit and tercero_result is not None:
            tercero_result = None

        centro_result = cls._resolver_centro_costo(fila.centro_costo_descripcion)
        if isinstance(centro_result, str):
            return centro_result
        if cuenta_result.requiere_centro_costo and centro_result is None:
            return (
                f"La cuenta {cuenta_result.cuenta_contable} requiere centro de costo."
            )
        if not cuenta_result.requiere_centro_costo and centro_result is not None:
            centro_result = None

        tarifa_result = cls._resolver_tarifa_cuenta_base(
            cuenta_result,
            valor,
            fila.tarifa,
            ctx.fecha_documento,
        )
        if isinstance(tarifa_result, str):
            return tarifa_result

        tarifa_origen, valor_tarifa, base_tarifa, tarifa_iva = tarifa_result
        return FilaSaldosValidada(
            cuenta=cuenta_result,
            valor_movimiento=valor,
            debito_credito=naturaleza,
            tercero=tercero_result,
            centro_costo=centro_result,
            tarifa_origen=tarifa_origen,
            valor_tarifa_origen=valor_tarifa,
            base_tarifa_origen=base_tarifa,
            tarifa_iva_origen=tarifa_iva,
        )

    @classmethod
    def _columna_error(cls, mensaje: str) -> str:
        texto = (mensaje or "").lower()
        if "requiere nit" in texto or ("tercero" in texto and "cuenta" not in texto):
            return "NIT tercero"
        if "centro de costo" in texto or ("centro" in texto and "costo" in texto):
            return "Centro de costo"
        if "naturaleza" in texto or "débito" in texto or "crédito" in texto:
            return "Naturaleza (D/C)"
        if "tarifa" in texto or "base/retención" in texto:
            return "Tarifa"
        if "saldo" in texto:
            return "Saldo"
        if "cuenta" in texto:
            return "Cuenta contable"
        return "General"

    @classmethod
    def _valor_celda_fila(cls, inst: Any, columna: str) -> str:
        llave = _MAPA_COLUMNA_LLAVE.get(columna)
        if llave:
            raw = getattr(inst, llave, None)
            if raw is None or (isinstance(raw, str) and not raw.strip()):
                return "(vacío)"
            return str(raw)
        raw = getattr(inst, "cuenta_contable", None)
        return str(raw) if raw not in (None, "") else "N/A"

    @classmethod
    def _instancia_por_cuenta_contable(
        cls, instances: List[Any], cuenta_contable: str
    ) -> Any | None:
        codigo = str(cuenta_contable or "").strip()
        if not codigo:
            return None
        for inst in instances:
            if str(getattr(inst, "cuenta_contable", "") or "").strip() == codigo:
                return inst
        return None

    @classmethod
    def _errores_creacion_puc_a_detalle(
        cls,
        errores_por_cuenta: Dict[str, str],
        instances: List[Any],
    ) -> List[Dict[str, Any]]:
        detalle: List[Dict[str, Any]] = []
        for codigo, mensaje in sorted(errores_por_cuenta.items()):
            inst = cls._instancia_por_cuenta_contable(instances, codigo)
            fila = (
                cls._fila_excel_instancia(inst, 0)
                if inst is not None
                else 0
            )
            detalle.append(
                cls._construir_error_fila(
                    fila=fila,
                    columna="Cuenta contable",
                    inst=inst
                    or SimpleNamespace(cuenta_contable=codigo, naturaleza=""),
                    mensaje=mensaje,
                    tipo_error="Plan de cuentas",
                    solution=(
                        "Corrija la estructura del plan de cuentas o la cuenta "
                        "indicada en el archivo e importe nuevamente."
                    ),
                )
            )
        return detalle

    @classmethod
    def _construir_error_fila(
        cls,
        *,
        fila: int,
        columna: str,
        inst: Any,
        mensaje: str,
        tipo_error: str = "Validación",
        solution: str = _SOLUCION_CORREGIR_FILA,
    ) -> Dict[str, Any]:
        return {
            "fila": fila,
            "columna": columna,
            "valor": cls._valor_celda_fila(inst, columna),
            "error": mensaje,
            "tipo_error": tipo_error,
            "solution": solution,
        }

    @classmethod
    def _validar_obligatorios(
        cls, instances: List[Any], campos_esperados
    ) -> List[Dict[str, Any]]:
        errores: List[Dict[str, Any]] = []
        for idx, inst in enumerate(instances):
            fila = cls._fila_excel_instancia(inst, idx + 2)
            for campo in campos_esperados:
                if not campo.obligatorio:
                    continue
                raw = getattr(inst, campo.llave, None)
                if raw is None or (isinstance(raw, str) and not raw.strip()):
                    errores.append(
                        {
                            "fila": fila,
                            "columna": campo.titulo,
                            "valor": "(vacío)",
                            "error": f"El campo '{campo.titulo}' es obligatorio.",
                            "tipo_error": "Campo requerido",
                            "solution": _SOLUCION_CAMPO_OBLIGATORIO,
                        }
                    )
        return errores

    @classmethod
    def _totales_filas(cls, filas: List[FilaSaldosValidada]) -> tuple[Decimal, Decimal]:
        total_debitos = Decimal("0")
        total_creditos = Decimal("0")
        for fila in filas:
            if fila.debito_credito == DebitoCreditoChoices.DEBITO:
                total_debitos += fila.valor_movimiento
            else:
                total_creditos += fila.valor_movimiento
        return total_debitos, total_creditos

    @classmethod
    def _materializar_cuentas_en_filas(cls, filas: List[FilaSaldosValidada]) -> None:
        for fila in filas:
            if isinstance(fila.cuenta, CuentaPendienteImportacionSaldos):
                fila.cuenta = PlanDeCuentas.objects.get(
                    cuenta_contable=fila.cuenta.cuenta_contable
                )

    @classmethod
    @atomic_tenant
    def _persistir_importacion(  # pylint: disable=too-many-locals
        cls,
        ctx: ImportarSaldosContabilidadContext,
        filas: List[FilaSaldosValidada],
        *,
        cant_procesados: int,
        cuentas_nuevas: List[Dict[str, Any]] | None = None,
    ) -> DocumentoCt:
        if cuentas_nuevas:
            cls._validar_permiso_crear_puc(ctx.user)
            crear_cuentas_desde_definiciones_importacion(cuentas_nuevas, user=ctx.user)
            cls._materializar_cuentas_en_filas(filas)

        tipo = cls.obtener_tipo_comprobante()
        cls._validar_periodo_sin_documento_saldos(tipo, ctx.periodo)

        total_debitos, total_creditos = cls._totales_filas(filas)
        esta_descuadrado = total_debitos != total_creditos
        estado_edicion = (
            EstadoEdicionDocumentoCtChoices.EN_EDICION
            if esta_descuadrado
            else EstadoEdicionDocumentoCtChoices.CERRADO
        )

        consecutivo_svc = TipoComprobanteConsecutivoService
        numero = consecutivo_svc.obtener_siguiente_consecutivo_e_incrementar(
            tipo, ctx.bodega, None
        )
        periodo = ctx.periodo
        dia = cls.ultimo_dia_periodo(periodo.anio, periodo.mes)
        documento = DocumentoCt.objects.create(
            tipo_comprobante=tipo,
            prefijo=ctx.bodega.prefijo,
            numero_documento=numero,
            anio=periodo.anio,
            mes=periodo.mes,
            dia=dia,
            fecha_texto=DocumentoCt.construir_fecha_texto(
                periodo.anio, periodo.mes, dia
            ),
            observaciones=OBSERVACION_SALDOS_CUENTAS_CONTABLES,
            anulado=False,
            estado_edicion=estado_edicion,
            usuario=ctx.user,
        )

        items = [
            DocumentoCtItem(
                documento=documento,
                numero_item=idx,
                cuenta_contable=fila.cuenta,
                tercero=fila.tercero,
                centro_costo=fila.centro_costo,
                valor_movimiento=fila.valor_movimiento,
                debito_credito=fila.debito_credito,
                tarifa_origen=fila.tarifa_origen,
                valor_tarifa_origen=fila.valor_tarifa_origen,
                base_tarifa_origen=fila.base_tarifa_origen,
                tarifa_iva_origen=fila.tarifa_iva_origen,
                observaciones=OBSERVACION_SALDOS_CUENTAS_CONTABLES,
            )
            for idx, fila in enumerate(filas, start=1)
        ]
        DocumentoCtItem.objects.bulk_create(items)
        recalcular_totales_documento(documento.pk)
        documento.refresh_from_db()

        ImportacionSaldosContabilidadEjecucion.objects.create(
            usuario=ctx.user,
            periodo=ctx.periodo,
            bodega=ctx.bodega,
            documento=documento,
            cant_procesados=cant_procesados,
            cant_creados=len(filas),
            cant_con_error=0,
            confirmo_descuadrado=ctx.confirmar_descuadrado and esta_descuadrado,
        )
        return documento

    @classmethod
    def _registrar_ejecucion_fallida(
        cls,
        ctx: ImportarSaldosContabilidadContext,
        *,
        cant_procesados: int,
        cant_con_error: int,
    ) -> None:
        ImportacionSaldosContabilidadEjecucion.objects.create(
            usuario=ctx.user,
            periodo=ctx.periodo,
            bodega=ctx.bodega,
            documento=None,
            cant_procesados=cant_procesados,
            cant_creados=0,
            cant_con_error=cant_con_error,
            confirmo_descuadrado=False,
        )

    @classmethod
    def _parse_cuentas_nuevas(cls, raw: Any) -> List[Dict[str, Any]]:
        if raw in (None, ""):
            return []
        if isinstance(raw, list):
            return raw
        if isinstance(raw, str):
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                raise ImportarSaldosContabilidadError(
                    code="IMPSAL_019",
                    message="El formato de cuentas nuevas no es válido.",
                    solution="Envíe un arreglo JSON con las cuentas a crear.",
                    field="cuentas_nuevas",
                ) from None
            if not isinstance(parsed, list):
                raise ImportarSaldosContabilidadError(
                    code="IMPSAL_019",
                    message="El formato de cuentas nuevas no es válido.",
                    solution="Envíe un arreglo JSON con las cuentas a crear.",
                    field="cuentas_nuevas",
                )
            return parsed
        raise ImportarSaldosContabilidadError(
            code="IMPSAL_019",
            message="El formato de cuentas nuevas no es válido.",
            solution="Envíe un arreglo JSON con las cuentas a crear.",
            field="cuentas_nuevas",
        )

    @classmethod
    # pylint: disable=too-many-locals,too-many-branches,too-many-statements
    def procesar_archivo(
        cls,
        *,
        request,
        import_model: Type[ImportModelInterface],
    ) -> Tuple[bool, Optional[Dict[str, Any]], Dict[str, Any]]:
        cls.validate_permission(request.user)
        periodo = cls.resolve_periodo(request.data.get("periodo"))
        bodega = cls.resolve_bodega(request.data.get("bodega"))
        confirmar_descuadrado = cls._parse_bool(
            request.data.get("confirmar_descuadrado")
        )
        fecha_documento = cls.fecha_lookup_cuenta_base(periodo)

        if "file" not in request.FILES:
            raise ImportarSaldosContabilidadError(
                code="IMPSAL_009",
                message="Falta el archivo Excel.",
                solution="Adjunte un archivo .xlsx con los saldos a importar.",
                field="file",
            )

        file = request.FILES["file"]
        if not file.name.lower().endswith(".xlsx"):
            raise ImportarSaldosContabilidadError(
                code="IMPSAL_010",
                message="El archivo debe ser Excel (.xlsx).",
                solution="Descargue la plantilla oficial y guarde como .xlsx.",
                field="file",
            )

        try:
            instances, errores_parsing = get_import_instances_from_excel(
                file, import_model, None
            )
        except Exception as exc:
            LOGGER.warning("Error al leer Excel de saldos contables: %s", exc)
            raise ImportarSaldosContabilidadError(
                code="IMPSAL_010",
                message="El archivo debe ser Excel (.xlsx).",
                solution="Descargue la plantilla oficial y guarde como .xlsx.",
                field="file",
            ) from None

        cuentas_nuevas = cls._parse_cuentas_nuevas(request.data.get("cuentas_nuevas"))
        faltantes_archivo = detectar_cuentas_faltantes_en_archivo(instances)
        cuentas_pendientes = None
        if cuentas_nuevas:
            cls._validar_permiso_crear_puc(request.user)
            if faltantes_archivo:
                validar_definiciones_cubren_faltantes(faltantes_archivo, cuentas_nuevas)
            cuentas_pendientes = mapa_cuentas_pendientes_desde_definiciones(
                cuentas_nuevas
            )

        ctx = ImportarSaldosContabilidadContext(
            user=request.user,
            bodega=bodega,
            periodo=periodo,
            fecha_documento=fecha_documento,
            confirmar_descuadrado=confirmar_descuadrado,
            cuentas_pendientes=cuentas_pendientes,
        )

        campos = import_model().destination_model().obtener_campos_importar()
        errores_obligatorios = cls._validar_obligatorios(instances, campos)

        errores_detalle = list(errores_parsing) + errores_obligatorios
        filas_con_error_obligatorio = {e["fila"] for e in errores_obligatorios}
        instances_validas = [
            inst
            for inst in instances
            if cls._fila_excel_instancia(inst, 0) not in filas_con_error_obligatorio
        ]

        cant_procesados = len(instances) + len(errores_parsing)
        cant_con_error = len(errores_parsing) + len(errores_obligatorios)
        filas_validadas: List[FilaSaldosValidada] = []
        errores_cuenta_inexistente: List[Dict[str, Any]] = []

        for import_instance in instances_validas:
            fila_excel = cls._fila_excel_instancia(import_instance, 0)
            try:
                resultado = cls.validar_fila(import_instance, ctx)
                if isinstance(resultado, str):
                    _, _, tipo_cuenta_err = cls._resolver_cuenta(
                        import_instance.cuenta_contable,
                        cuentas_pendientes=ctx.cuentas_pendientes,
                    )
                    if tipo_cuenta_err == ERROR_CUENTA_NO_EXISTE:
                        errores_cuenta_inexistente.append(
                            cls._construir_error_fila(
                                fila=fila_excel,
                                columna="Cuenta contable",
                                inst=import_instance,
                                mensaje=resultado,
                            )
                        )
                        continue
                    cant_con_error += 1
                    errores_detalle.append(
                        cls._construir_error_fila(
                            fila=fila_excel,
                            columna=cls._columna_error(resultado),
                            inst=import_instance,
                            mensaje=resultado,
                        )
                    )
                else:
                    filas_validadas.append(resultado)
            except ImportModelInterface.FoundExistingInstance as exc:
                cant_con_error += 1
                errores_detalle.append(
                    cls._construir_error_fila(
                        fila=fila_excel,
                        columna="Cuenta contable",
                        inst=import_instance,
                        mensaje=str(exc),
                    )
                )
            except Exception as exc:  # pylint: disable=broad-except
                cant_con_error += 1
                msg_error = mensaje_excepcion_importacion(exc)
                errores_detalle.append(
                    cls._construir_error_fila(
                        fila=fila_excel,
                        columna=cls._columna_error(msg_error),
                        inst=import_instance,
                        mensaje=msg_error,
                    )
                )

        contadores: Dict[str, Any] = {
            "cant_procesados": cant_procesados,
            "cant_creados": 0,
            "cant_con_error": cant_con_error,
            "errores_detalle": errores_detalle,
            "documento_id": None,
            "documento_prefijo": None,
            "documento_numero": None,
            "requiere_confirmacion_descuadrado": False,
            "requiere_crear_cuentas": False,
            "cuentas_faltantes": [],
        }

        if errores_cuenta_inexistente and not cuentas_nuevas:
            faltantes = detectar_cuentas_faltantes_en_archivo(instances_validas)
            if faltantes and not errores_detalle:
                contadores["requiere_crear_cuentas"] = True
                contadores["cuentas_faltantes"] = [
                    item.como_dict() for item in faltantes
                ]
                contadores["cant_con_error"] = len(errores_cuenta_inexistente)
                return True, None, contadores
            cant_con_error += len(errores_cuenta_inexistente)
            errores_detalle.extend(errores_cuenta_inexistente)
        elif errores_cuenta_inexistente:
            cant_con_error += len(errores_cuenta_inexistente)
            errores_detalle.extend(errores_cuenta_inexistente)

        if errores_detalle and cant_con_error > 0:
            cls._registrar_ejecucion_fallida(
                ctx,
                cant_procesados=cant_procesados,
                cant_con_error=cant_con_error,
            )
            cls._adjuntar_reporte_errores(contadores, import_model)
            return True, None, contadores

        if not filas_validadas:
            raise ImportarSaldosContabilidadError(
                code="IMPSAL_011",
                message="El archivo no contiene filas válidas para importar.",
                solution="Agregue al menos una fila con saldos en el archivo.",
                field="file",
            )

        total_debitos, total_creditos = cls._totales_filas(filas_validadas)
        if total_debitos != total_creditos and not confirmar_descuadrado:
            contadores["requiere_confirmacion_descuadrado"] = True
            contadores["cant_filas_validas"] = len(filas_validadas)
            return True, None, contadores

        if cuentas_nuevas and filas_validadas:
            errores_creacion_puc = crear_cuentas_importacion_saldos_con_errores(
                cuentas_nuevas,
                user=ctx.user,
            )
            if errores_creacion_puc:
                errores_puc_detalle = cls._errores_creacion_puc_a_detalle(
                    errores_creacion_puc,
                    instances_validas,
                )
                cant_con_error += len(errores_puc_detalle)
                errores_detalle.extend(errores_puc_detalle)
                contadores["cant_con_error"] = cant_con_error
                contadores["errores_detalle"] = errores_detalle
                cls._registrar_ejecucion_fallida(
                    ctx,
                    cant_procesados=cant_procesados,
                    cant_con_error=cant_con_error,
                )
                cls._adjuntar_reporte_errores(contadores, import_model)
                return True, None, contadores

        try:
            documento = cls._persistir_importacion(
                ctx,
                filas_validadas,
                cant_procesados=cant_procesados,
                cuentas_nuevas=cuentas_nuevas or None,
            )
        except ImportarSaldosContabilidadError:
            raise
        except ContabilidadError as exc:
            mensaje = str(getattr(exc, "detail", exc))
            if isinstance(exc.detail, dict):
                errors = exc.detail.get("errors")
                if isinstance(errors, list) and errors:
                    mensaje = str(errors[0].get("message", mensaje))
                elif exc.detail.get("message"):
                    mensaje = str(exc.detail["message"])
            errores_detalle.append(
                cls._construir_error_fila(
                    fila=0,
                    columna="Cuenta contable",
                    inst=SimpleNamespace(cuenta_contable="", naturaleza=""),
                    mensaje=mensaje,
                    tipo_error="Plan de cuentas",
                    solution=(
                        "Corrija la estructura del plan de cuentas o la cuenta "
                        "indicada en el archivo e importe nuevamente."
                    ),
                )
            )
            contadores["cant_con_error"] = cant_con_error + 1
            contadores["errores_detalle"] = errores_detalle
            cls._registrar_ejecucion_fallida(
                ctx,
                cant_procesados=cant_procesados,
                cant_con_error=contadores["cant_con_error"],
            )
            cls._adjuntar_reporte_errores(contadores, import_model)
            return True, None, contadores
        except IntegrityError:
            LOGGER.exception("Error de integridad al importar saldos contables")
            raise ImportarSaldosContabilidadError(
                code="IMPSAL_012",
                message="No se pudo crear el documento de saldos contables.",
                solution=(
                    "Verifique consecutivos y datos del periodo, e intente de nuevo."
                ),
                field="documento",
            ) from None

        contadores["cant_creados"] = len(filas_validadas)
        contadores["documento_id"] = documento.id
        contadores["documento_prefijo"] = documento.prefijo
        contadores["documento_numero"] = documento.numero_documento
        return True, None, contadores

    @classmethod
    def _adjuntar_reporte_errores(
        cls, contadores: Dict[str, Any], import_model: Type[ImportModelInterface]
    ) -> None:
        try:
            from ewoa.importer.utils.s3_error_reports import generate_error_report_s3

            nombre_modelo = import_model().destination_model()._meta.verbose_name
            url_reporte = generate_error_report_s3(
                contadores.get("errores_detalle") or [], nombre_modelo
            )
            if url_reporte:
                contadores["archivo_errores"] = url_reporte
        except Exception as exc:
            LOGGER.warning(
                "No se pudo generar el archivo de errores de saldos contables: %s",
                exc,
            )
