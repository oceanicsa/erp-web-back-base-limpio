"""Generación del asiento contable de depreciación (Fase 2).

Por cada activo con periodo GUARDADO se crea un ``DocumentoCt`` tipo **DP**
(clase 106). Las líneas del asiento salen de:

1. Parametrización por tipo de activo (si existe y está activa).
2. Parametrización global activa.
3. Fallback: débito cuenta gasto / crédito cuenta acumulada del activo.

Centro de costo: solo desde la bodega de la compra del maestro (sin fallback).
"""

from __future__ import annotations

import calendar
from decimal import Decimal
from typing import Any

from django.contrib.auth.models import AbstractUser

from ewoa.common.errors.errores_periodo import PeriodoClosedError, PeriodoNotFoundError
from ewoa.common.models.tercero import Tercero
from ewoa.common.utils.periodo_utils import periodo_existe_y_esta_abierto
from ewoa.contabilidad.errors.errores_depreciacion import (
    DepreciacionCentroCostoRequeridoError,
    DepreciacionDatosInvalidosError,
    DepreciacionDocumentoPermissionError,
    DepreciacionPeriodoCerradoError,
    DepreciacionPeriodoNoExisteError,
    DepreciacionPermissionError,
    DepreciacionSinPeriodosPendientesError,
    DepreciacionTipoComprobanteError,
)
from ewoa.contabilidad.errors.errores_documento_ct import DocumentoCtPermissionError
from ewoa.contabilidad.models.depreciacion_periodo import DepreciacionPeriodo
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.models.tipo_comprobante import (
    ClaseDocumentoComprobanteChoices,
    TipoComprobante,
)
from ewoa.contabilidad.services.depreciacion_constants import (
    CODIGO_TIPO_COMPROBANTE_DEPRECIACION,
    EstadoDepreciacionPeriodoChoices,
)
from ewoa.contabilidad.services.depreciacion_service import _validar_periodo
from ewoa.contabilidad.services.documento_ct_item_service import DocumentoCtItemService
from ewoa.contabilidad.services.documento_ct_service import DocumentoCtService
from ewoa.contabilidad.services.parametrizacion_asiento_depreciacion_service import (
    ParametrizacionAsientoDepreciacionService,
)
from ewoa.core.tenant_transaction import atomic_tenant


def _validar_permiso_contabilizar(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.depreciacionperiodo_account"):
        raise DepreciacionPermissionError(action="contabilizar")


def _validar_periodo_abierto(anio: int, mes: int) -> None:
    try:
        periodo_existe_y_esta_abierto(anio, mes)
    except PeriodoNotFoundError as exc:
        raise DepreciacionPeriodoNoExisteError() from exc
    except PeriodoClosedError as exc:
        raise DepreciacionPeriodoCerradoError() from exc


def _obtener_tipo_comprobante_depreciacion() -> TipoComprobante:
    tipo = (
        TipoComprobante.objects.filter(
            codigo=CODIGO_TIPO_COMPROBANTE_DEPRECIACION,
            activo=True,
            clase_documento=ClaseDocumentoComprobanteChoices.DEPRECIACION,
        )
        .order_by("id")
        .first()
    )
    if tipo is None:
        raise DepreciacionTipoComprobanteError()
    return tipo


def _dia_fin_mes(anio: int, mes: int) -> int:
    return calendar.monthrange(anio, mes)[1]


def _resolver_tercero_default(user: AbstractUser) -> int | None:
    """
    Tercero para movimientos con cuenta que exige NIT.
    """
    empresa_id = getattr(user, "empresa_id", None)
    if empresa_id:
        try:
            from ewoa.core.models.suscriptor import SuscriptorEmpresa

            empresa = (
                SuscriptorEmpresa.objects.using("default")
                .filter(pk=empresa_id)
                .only("nit")
                .first()
            )
            nit = str(empresa.nit or "").strip() if empresa else ""
            if nit:
                tercero = Tercero.objects.filter(
                    identificacion=nit, activo=True
                ).first()
                if tercero is not None:
                    return tercero.pk
        except Exception:
            pass

    tercero = Tercero.objects.filter(activo=True).order_by("id").first()
    return tercero.pk if tercero is not None else None


def _cuenta_requiere_tercero(cuenta_id: int) -> bool:
    cuenta = PlanDeCuentas.objects.filter(pk=cuenta_id).only("requiere_nit").first()
    return bool(cuenta and cuenta.requiere_nit)


def _cuenta_requiere_centro_costo(cuenta_id: int) -> bool:
    cuenta = (
        PlanDeCuentas.objects.filter(pk=cuenta_id).only("requiere_centro_costo").first()
    )
    return bool(cuenta and cuenta.requiere_centro_costo)


def _resolver_centro_costo_desde_activo(activo: Any) -> int | None:
    """
    Centro de costos únicamente según bodega de la compra del maestro AF.
    """
    from ewoa.contabilidad.models.activo_fijo_documento import ActivoFijoDocumento

    maestro_id = getattr(activo, "activo_fijo_id", None)
    if not maestro_id:
        return None
    linea = (
        ActivoFijoDocumento.objects.filter(
            activo_fijo_id=maestro_id,
            documento__anulado=False,
        )
        .select_related("bodega")
        .order_by("id")
        .first()
    )
    if linea is None or not linea.bodega_id:
        return None
    centro_id = getattr(linea.bodega, "centro_costo_id", None)
    return int(centro_id) if centro_id else None


def _lineas_asiento_para_activo(activo: Any, cuota: Decimal) -> list[dict[str, Any]]:
    """
    Resuelve líneas del asiento desde parametrización o fallback del activo.
    """
    param = ParametrizacionAsientoDepreciacionService.resolver_para_activo(
        regla_depreciacion_id=getattr(activo, "regla_depreciacion_id", None)
    )
    if param is not None and param.lineas.exists():
        lineas: list[dict[str, Any]] = []
        for linea in param.lineas.all().order_by("orden", "id"):
            valor = linea.calcular_valor(cuota)
            if valor <= 0:
                continue
            lineas.append(
                {
                    "cuenta_id": linea.cuenta_contable_id,
                    "naturaleza": linea.naturaleza,
                    "valor": valor,
                }
            )
        if lineas:
            total_d = sum(
                (
                    l["valor"]
                    for l in lineas
                    if l["naturaleza"] == DebitoCreditoChoices.DEBITO
                ),
                Decimal("0"),
            )
            total_c = sum(
                (
                    l["valor"]
                    for l in lineas
                    if l["naturaleza"] == DebitoCreditoChoices.CREDITO
                ),
                Decimal("0"),
            )
            if total_d != total_c:
                raise DepreciacionDatosInvalidosError(
                    "La parametrización del asiento de depreciación no cuadra "
                    f"para el activo «{activo.descripcion}».",
                    field="lineas",
                )
            return lineas

    return [
        {
            "cuenta_id": activo.cuenta_gasto_id,
            "naturaleza": DebitoCreditoChoices.DEBITO,
            "valor": cuota,
        },
        {
            "cuenta_id": activo.cuenta_acumulada_id,
            "naturaleza": DebitoCreditoChoices.CREDITO,
            "valor": cuota,
        },
    ]


def _crear_item(
    user: AbstractUser,
    *,
    documento_id: int,
    cuenta_id: int,
    valor: Decimal,
    naturaleza: str,
    observaciones: str,
    tercero_id: int | None = None,
    centro_costo_id: int | None = None,
) -> None:
    payload: dict[str, Any] = {
        "documento": documento_id,
        "cuenta_contable": cuenta_id,
        "valor_movimiento": valor,
        "debito_credito": naturaleza,
        "observaciones": observaciones,
    }
    if tercero_id is not None:
        payload["tercero"] = tercero_id
    if centro_costo_id is not None:
        payload["centro_costo"] = centro_costo_id
    try:
        DocumentoCtItemService.adicionar(
            user,
            payload,
            registrar_ajuste_manual=False,
        )
    except DocumentoCtPermissionError as exc:
        raise DepreciacionDocumentoPermissionError() from exc


def _contabilizar_periodo_activo(
    user: AbstractUser,
    *,
    periodo: DepreciacionPeriodo,
    tipo: TipoComprobante,
    anio: int,
    mes: int,
    prefijo: str,
    dia_doc: int,
    texto_obs_base: str,
) -> dict[str, Any]:
    activo = periodo.activo_fijo
    cuota = periodo.cuota_depreciacion
    if cuota <= 0:
        raise DepreciacionDatosInvalidosError(
            "La cuota del periodo es cero.", field="cuota_depreciacion"
        )

    lineas = _lineas_asiento_para_activo(activo, cuota)
    obs_cabecera = f"{texto_obs_base} — {activo.descripcion[:180]}"
    tercero_id = _resolver_tercero_default(user)
    centro_costo_id = _resolver_centro_costo_desde_activo(activo)

    for linea in lineas:
        if _cuenta_requiere_tercero(linea["cuenta_id"]) and tercero_id is None:
            raise DepreciacionDatosInvalidosError(
                "No hay tercero activo para el asiento de depreciación.",
                field="tercero",
            )
        if (
            _cuenta_requiere_centro_costo(linea["cuenta_id"])
            and centro_costo_id is None
        ):
            raise DepreciacionCentroCostoRequeridoError()

    try:
        documento = DocumentoCtService.adicionar(
            user,
            {
                "tipo_comprobante": tipo.pk,
                "prefijo": prefijo,
                "anio": anio,
                "mes": mes,
                "dia": dia_doc,
                "observaciones": obs_cabecera,
            },
        )
    except DocumentoCtPermissionError as exc:
        raise DepreciacionDocumentoPermissionError() from exc

    obs_item = activo.descripcion[:200]
    for linea in lineas:
        item_tercero = (
            tercero_id if _cuenta_requiere_tercero(linea["cuenta_id"]) else None
        )
        item_centro = (
            centro_costo_id
            if _cuenta_requiere_centro_costo(linea["cuenta_id"])
            else None
        )
        _crear_item(
            user,
            documento_id=documento.pk,
            cuenta_id=linea["cuenta_id"],
            valor=linea["valor"],
            naturaleza=linea["naturaleza"],
            observaciones=obs_item,
            tercero_id=item_tercero,
            centro_costo_id=item_centro,
        )

    try:
        documento = DocumentoCtService.cerrar_edicion(user, documento.pk)
    except DocumentoCtPermissionError as exc:
        raise DepreciacionDocumentoPermissionError() from exc

    periodo.documento_ct = documento
    periodo.estado = EstadoDepreciacionPeriodoChoices.CONTABILIZADO
    periodo.save(update_fields=["documento_ct", "estado"])

    return {
        "periodo_id": periodo.id,
        "activo_fijo_id": activo.id,
        "documento_ct_id": documento.pk,
        "tipo_comprobante": tipo.codigo,
        "prefijo": documento.prefijo,
        "numero_documento": documento.numero_documento,
        "total_depreciacion": str(cuota),
        "lineas_asiento": len(lineas),
    }


class DepreciacionContabilizarService:
    """
    Orquesta la contabilización de depreciaciones guardadas de un mes.
    """

    @staticmethod
    @atomic_tenant
    def contabilizar_periodo(
        user: AbstractUser,
        *,
        anio: int,
        mes: int,
        prefijo: str,
        dia: int | None = None,
        activo_ids: list[int] | None = None,
        periodo_ids: list[int] | None = None,
        observaciones: str | None = None,
    ) -> dict[str, Any]:
        """
        Genera un documento DP **por activo** y marca cada periodo como CONTABILIZADO.
        """
        _validar_permiso_contabilizar(user)
        _validar_periodo(anio, mes)
        _validar_periodo_abierto(anio, mes)

        qs = (
            DepreciacionPeriodo.objects.filter(
                anio=anio,
                mes=mes,
                estado=EstadoDepreciacionPeriodoChoices.GUARDADO,
            )
            .select_related(
                "activo_fijo",
                "activo_fijo__cuenta_gasto",
                "activo_fijo__cuenta_acumulada",
                "activo_fijo__regla_depreciacion",
            )
            .order_by("activo_fijo_id", "id")
        )
        if periodo_ids is not None:
            qs = qs.filter(pk__in=periodo_ids)
        if activo_ids is not None:
            qs = qs.filter(activo_fijo_id__in=activo_ids)

        periodos = list(qs)
        if not periodos:
            raise DepreciacionSinPeriodosPendientesError()

        tipo = _obtener_tipo_comprobante_depreciacion()
        dia_doc = dia if dia is not None else _dia_fin_mes(anio, mes)

        texto_obs = observaciones or f"Depreciación {mes:02d}/{anio}"
        documentos: list[dict[str, Any]] = []
        total = Decimal("0")

        for periodo in periodos:
            doc_info = _contabilizar_periodo_activo(
                user,
                periodo=periodo,
                tipo=tipo,
                anio=anio,
                mes=mes,
                prefijo=prefijo,
                dia_doc=dia_doc,
                texto_obs_base=texto_obs,
            )
            documentos.append(doc_info)
            total += Decimal(doc_info["total_depreciacion"])

        return {
            "anio": anio,
            "mes": mes,
            "documentos": documentos,
            "periodos_contabilizados": [d["periodo_id"] for d in documentos],
            "cantidad": len(documentos),
            "total_depreciacion": str(total),
        }
