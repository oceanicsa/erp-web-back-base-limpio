"""
Servicios de negocio — documentos contables (cabecera).
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import IntegrityError
from django.db.models import Case, DecimalField, F, Q, QuerySet, Sum, Value, When
from django.utils import timezone

from ewoa.common.models.tercero import Tercero
from ewoa.common.utils.periodo_utils import periodo_existe_y_esta_abierto
from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_documento_ct import (
    DocumentoCtAnuladoError,
    DocumentoCtCerradoError,
    DocumentoCtDatoRequeridoError,
    DocumentoCtDatosInvalidosError,
    DocumentoCtDescuadradoError,
    DocumentoCtEnEdicionError,
    DocumentoCtExistenteError,
    DocumentoCtNoEncontradoError,
    DocumentoCtPermissionError,
    DocumentoCtSinItemsError,
)
from ewoa.contabilidad.errors.errores_tipo_comprobante import (
    TipoComprobanteInactivoError,
    TipoComprobanteNoEncontradoError,
)
from ewoa.contabilidad.models.documento_ct import (
    DocumentoCt,
    EstadoEdicionDocumentoCtChoices,
)
from ewoa.contabilidad.models.documento_ct_anulado_item import DocumentoCtAnuladoItem
from ewoa.contabilidad.models.documento_ct_item import (
    DebitoCreditoChoices,
    DocumentoCtItem,
)
from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante
from ewoa.contabilidad.services.documento_ct_asiento_ajuste_util import (
    marcar_asiento_ajustado_manual,
)
from ewoa.contabilidad.services.tipo_comprobante_consecutivo_service import (
    TipoComprobanteConsecutivoService,
)
from ewoa.contabilidad.utils.validadores_numericos import INTEGER_MAX, entero_en_rango
from ewoa.core.tenant_transaction import atomic_tenant, resolve_tenant_db_alias
from ewoa.inventory.models.bodega import Bodega

_CAMPOS_REQUERIDOS_CREAR = ("tipo_comprobante", "prefijo", "anio", "mes", "dia")
_CAMPOS_REQUERIDOS_MODIFICAR = ("prefijo", "anio", "mes", "dia")
_FECHA_FILTRO_RE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")


def _campo_presente(payload: dict, campo: str) -> bool:
    return campo in payload and payload[campo] not in (None, "")


def _validar_limite_entero(numero: int, campo: str) -> None:
    if not entero_en_rango(numero, maximo=INTEGER_MAX):
        raise DocumentoCtDatosInvalidosError.por_campo(
            campo, "excede el límite numérico permitido"
        )


def _entero_positivo(valor: Any, campo: str) -> int:
    if isinstance(valor, bool):
        raise DocumentoCtDatosInvalidosError.por_campo(campo, "no es válido")
    try:
        numero = int(valor)
    except (TypeError, ValueError) as exc:
        raise DocumentoCtDatosInvalidosError.por_campo(campo, "no es válido") from exc
    _validar_limite_entero(numero, campo)
    return numero


def _validar_permiso_adicionar(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.add_documentoct"):
        raise DocumentoCtPermissionError(action="adicionar")


def _validar_permiso_modificar(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.change_documentoct"):
        raise DocumentoCtPermissionError(action="modificar")


def _validar_permiso_eliminar(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.delete_documentoct"):
        raise DocumentoCtPermissionError(action="eliminar")


def _validar_permiso_ver(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.view_documentoct"):
        raise DocumentoCtPermissionError(action="ver")


def _parse_fecha_filtro(valor: str, campo: str) -> str:
    """
    Convierte YYYY-MM-DD a fecha_texto normalizada (admite mes 13).
    """
    coincidencia = _FECHA_FILTRO_RE.match(str(valor).strip())
    if not coincidencia:
        raise DocumentoCtDatosInvalidosError.por_campo(
            campo, "no tiene un formato de fecha válido"
        )
    anio = int(coincidencia.group(1))
    mes = int(coincidencia.group(2))
    dia = int(coincidencia.group(3))
    if not (2000 <= anio <= 2999):
        raise DocumentoCtDatosInvalidosError.por_campo(campo, "no es válido")
    if not (1 <= mes <= 13):
        raise DocumentoCtDatosInvalidosError.por_campo(campo, "no es válido")
    if not (1 <= dia <= 31):
        raise DocumentoCtDatosInvalidosError.por_campo(campo, "no es válido")
    return DocumentoCt.construir_fecha_texto(anio, mes, dia)


def _entero_query_opcional(query_params: Any, param_name: str) -> int | None:
    """
    Entero opcional; error si el parámetro viene pero no es numérico.
    """
    if param_name not in query_params:
        return None
    raw = query_params.get(param_name)
    if raw in (None, ""):
        return None
    if isinstance(raw, bool):
        raise DocumentoCtDatosInvalidosError.por_campo(param_name, "no es válido")
    try:
        numero = int(raw)
    except (TypeError, ValueError) as exc:
        raise DocumentoCtDatosInvalidosError.por_campo(
            param_name, "no es válido"
        ) from exc
    _validar_limite_entero(numero, param_name)
    return numero


def _parse_filtros_listado(query_params: Any) -> dict[str, Any]:
    tipo_raw = query_params.get("tipo_comprobante")
    if tipo_raw in (None, ""):
        raise DocumentoCtDatoRequeridoError(field="tipo_comprobante")
    if isinstance(tipo_raw, bool):
        raise DocumentoCtDatosInvalidosError.por_campo(
            "tipo_comprobante", "no es válido"
        )
    try:
        tipo_comprobante_id = int(tipo_raw)
    except (TypeError, ValueError) as exc:
        raise DocumentoCtDatosInvalidosError.por_campo(
            "tipo_comprobante", "no es válido"
        ) from exc

    tipo = TipoComprobante.objects.filter(pk=tipo_comprobante_id).first()
    if tipo is None:
        raise TipoComprobanteNoEncontradoError()

    fecha_inicial = None
    fecha_final = None
    if "fecha_inicial" in query_params:
        raw = query_params.get("fecha_inicial")
        if raw not in (None, ""):
            fecha_inicial = _parse_fecha_filtro(raw, "fecha_inicial")
    if "fecha_final" in query_params:
        raw = query_params.get("fecha_final")
        if raw not in (None, ""):
            fecha_final = _parse_fecha_filtro(raw, "fecha_final")

    if fecha_inicial and fecha_final and fecha_inicial > fecha_final:
        raise DocumentoCtDatosInvalidosError(
            "La fecha inicial no puede ser posterior a la fecha final.",
            field="fecha_inicial",
        )

    prefijo = None
    if "prefijo" in query_params:
        raw_prefijo = query_params.get("prefijo")
        if raw_prefijo not in (None, ""):
            prefijo = str(raw_prefijo).strip()

    numero_documento = _entero_query_opcional(query_params, "numero_documento")
    tercero_id = _entero_query_opcional(query_params, "tercero")
    documento_inv_origen_id = _entero_query_opcional(
        query_params, "documento_inv_origen"
    )
    recibo_origen_id = _entero_query_opcional(query_params, "recibo_origen_id")
    if recibo_origen_id is None:
        recibo_origen_id = _entero_query_opcional(query_params, "recibo_origen")
    comp_egreso_origen_id = _entero_query_opcional(
        query_params, "comp_egreso_origen_id"
    )
    if comp_egreso_origen_id is None:
        comp_egreso_origen_id = _entero_query_opcional(
            query_params, "comp_egreso_origen"
        )
    pos_recibo_ingreso_origen_id = _entero_query_opcional(
        query_params, "pos_recibo_ingreso_origen_id"
    )
    pos_recibo_egreso_origen_id = _entero_query_opcional(
        query_params, "pos_recibo_egreso_origen_id"
    )

    return {
        "tipo_comprobante_id": tipo_comprobante_id,
        "fecha_inicial": fecha_inicial,
        "fecha_final": fecha_final,
        "prefijo": prefijo,
        "numero_documento": numero_documento,
        "tercero_id": tercero_id,
        "documento_inv_origen_id": documento_inv_origen_id,
        "recibo_origen_id": recibo_origen_id,
        "comp_egreso_origen_id": comp_egreso_origen_id,
        "pos_recibo_ingreso_origen_id": pos_recibo_ingreso_origen_id,
        "pos_recibo_egreso_origen_id": pos_recibo_egreso_origen_id,
    }


_CAMPOS_ORDEN_LISTADO_CT = frozenset(
    {
        "anio",
        "mes",
        "dia",
        "id",
        "numero_documento",
        "prefijo",
        "fecha_texto",
    }
)


def _parse_ordering_listado(query_params: Any) -> tuple[str, ...]:
    raw = query_params.get("ordering")
    if raw in (None, ""):
        return ("prefijo", "numero_documento")
    campos: list[str] = []
    for parte in str(raw).split(","):
        parte = parte.strip()
        if not parte:
            continue
        base = parte[1:] if parte.startswith("-") else parte
        if base not in _CAMPOS_ORDEN_LISTADO_CT:
            raise DocumentoCtDatosInvalidosError.por_campo("ordering", "no es válido")
        campos.append(parte)
    if not campos:
        return ("prefijo", "numero_documento")
    return tuple(campos)


def _parse_anulado_filtro(query_params: Any) -> bool | None:
    if "anulado" not in query_params:
        return None
    raw = query_params.get("anulado")
    if raw in (None, ""):
        return None
    texto = str(raw).strip().lower()
    if texto in ("1", "true", "yes", "si", "sí"):
        return True
    if texto in ("0", "false", "no"):
        return False
    raise DocumentoCtDatosInvalidosError.por_campo("anulado", "no es válido")


def _aplicar_filtro_busqueda_listado(queryset: QuerySet, query_params: Any) -> QuerySet:
    raw = query_params.get("busqueda")
    if raw in (None, ""):
        return queryset
    texto = str(raw).strip()
    if not texto:
        return queryset
    coincidencia = re.match(r"^(\d+)\s*-\s*(\d+)$", texto)
    if coincidencia:
        return queryset.filter(
            prefijo=coincidencia.group(1),
            numero_documento=int(coincidencia.group(2)),
        )
    if texto.isdigit():
        return queryset.filter(numero_documento=int(texto))
    return queryset.filter(
        Q(tercero__descripcion__icontains=texto)
        | Q(tercero__identificacion__icontains=texto)
        | Q(observaciones__icontains=texto)
        | Q(documento_externo__icontains=texto)
    )


def _obtener_documento_para_mutacion(documento_id: int) -> DocumentoCt:
    # Solo FK requeridas: select_related con tercero (nullable) + FOR UPDATE
    # provoca outer join y PostgreSQL rechaza el lock.
    documento = (
        DocumentoCt.objects.select_for_update()
        .select_related("tipo_comprobante")
        .filter(pk=documento_id)
        .first()
    )
    if documento is None:
        raise DocumentoCtNoEncontradoError()
    return documento


def recalcular_totales_documento(
    documento_id: int, *, db_alias: str | None = None
) -> None:
    """
    Actualiza total_debitos y total_creditos de la cabecera según sus ítems.
    """
    alias = db_alias or resolve_tenant_db_alias()
    decimal_out = DecimalField(max_digits=20, decimal_places=6)
    agregados = (
        DocumentoCtItem.objects.using(alias)
        .filter(documento_id=documento_id)
        .aggregate(
            total_debitos=Sum(
                Case(
                    When(
                        debito_credito=DebitoCreditoChoices.DEBITO,
                        then=F("valor_movimiento"),
                    ),
                    default=Value(Decimal("0")),
                    output_field=decimal_out,
                )
            ),
            total_creditos=Sum(
                Case(
                    When(
                        debito_credito=DebitoCreditoChoices.CREDITO,
                        then=F("valor_movimiento"),
                    ),
                    default=Value(Decimal("0")),
                    output_field=decimal_out,
                )
            ),
        )
    )
    documento = (
        DocumentoCt.objects.using(alias)
        .filter(pk=documento_id)
        .only("anio", "mes")
        .first()
    )
    DocumentoCt.objects.using(alias).filter(pk=documento_id).update(
        total_debitos=agregados["total_debitos"] or Decimal("0"),
        total_creditos=agregados["total_creditos"] or Decimal("0"),
        updated_at=timezone.now(),
    )
    if documento is not None:
        from ewoa.contabilidad.services.indicadores_contables_service import (
            IndicadoresContablesService,
        )

        IndicadoresContablesService.invalidar_cache_periodo(
            documento.anio,
            documento.mes,
            db_alias=alias,
        )


def _archivar_items_y_eliminar(documento: DocumentoCt) -> int:
    """Copia ítems a ctm_documento_anulado_item y los elimina.

    Debe ejecutarse con anulado=False para que el trigger de saldos revierta los
    movimientos en DELETE.
    """
    items = list(
        DocumentoCtItem.objects.filter(documento=documento).order_by("numero_item")
    )
    if not items:
        return 0

    DocumentoCtAnuladoItem.objects.bulk_create(
        [
            DocumentoCtAnuladoItem(
                documento=documento,
                item_id_origen=item.pk,
                numero_item=item.numero_item,
                cuenta_contable_id=item.cuenta_contable_id,
                tercero_id=item.tercero_id,
                centro_costo_id=item.centro_costo_id,
                valor_movimiento=item.valor_movimiento,
                debito_credito=item.debito_credito,
                tarifa_origen=item.tarifa_origen,
                valor_tarifa_origen=item.valor_tarifa_origen,
                base_tarifa_origen=item.base_tarifa_origen,
                tarifa_iva_origen=item.tarifa_iva_origen,
                observaciones=item.observaciones,
                regla_motor=getattr(item, "regla_motor", None) or {},
                item_created_at=item.created_at,
                item_updated_at=item.updated_at,
            )
            for item in items
        ]
    )
    DocumentoCtItem.objects.filter(documento=documento).delete()
    return len(items)


def _obtener_documento_editable(documento_id: int) -> DocumentoCt:
    documento = (
        DocumentoCt.objects.select_for_update()
        .select_related("tipo_comprobante")
        .filter(pk=documento_id)
        .first()
    )
    if documento is None:
        raise DocumentoCtNoEncontradoError()
    if documento.anulado:
        raise DocumentoCtAnuladoError()
    if not documento.en_estado_edicion():
        raise DocumentoCtCerradoError()
    return documento


def _validar_duplicado_documento(
    tipo_comprobante_id: int,
    prefijo: str,
    numero_documento: int,
    *,
    excluir_id: int,
) -> None:
    if (
        DocumentoCt.objects.filter(
            tipo_comprobante_id=tipo_comprobante_id,
            prefijo=prefijo,
            numero_documento=numero_documento,
        )
        .exclude(pk=excluir_id)
        .exists()
    ):
        raise DocumentoCtExistenteError()


def _validar_fecha(anio: int, mes: int, dia: int) -> None:
    if not (2000 <= anio <= 2999):
        raise DocumentoCtDatosInvalidosError(
            "El año debe estar entre 2000 y 2999.", field="anio"
        )
    if not (1 <= mes <= 13):
        raise DocumentoCtDatosInvalidosError(
            "El mes debe estar entre 1 y 13.", field="mes"
        )
    if not (1 <= dia <= 31):
        raise DocumentoCtDatosInvalidosError(
            "El día debe estar entre 1 y 31.", field="dia"
        )
    if mes <= 12:
        try:
            date(anio, mes, dia)
        except ValueError as exc:
            raise DocumentoCtDatosInvalidosError(
                f"La fecha {anio}-{mes:02d}-{dia:02d} no es válida.",
                field="dia",
            ) from exc


def _obtener_tipo_comprobante(tipo_id: Any) -> TipoComprobante:
    if tipo_id in (None, ""):
        raise DocumentoCtDatoRequeridoError(field="tipo_comprobante")
    try:
        pk = int(tipo_id)
    except (TypeError, ValueError) as exc:
        raise TipoComprobanteNoEncontradoError() from exc

    tipo = TipoComprobante.objects.filter(pk=pk).first()
    if tipo is None:
        raise TipoComprobanteNoEncontradoError()
    if not tipo.activo:
        raise TipoComprobanteInactivoError()
    return tipo


def _validar_prefijo_bodega(prefijo: str) -> Bodega:
    prefijo_norm = str(prefijo).strip()
    if not prefijo_norm:
        raise DocumentoCtDatoRequeridoError(field="prefijo")
    if len(prefijo_norm) > 5:
        raise DocumentoCtDatosInvalidosError(
            "El prefijo no puede superar 5 caracteres.", field="prefijo"
        )

    bodega = Bodega.objects.filter(prefijo=prefijo_norm).first()
    if bodega is None:
        raise DocumentoCtDatosInvalidosError(
            f"El prefijo '{prefijo_norm}' no corresponde a una bodega registrada.",
            field="prefijo",
        )
    return bodega


def _validar_tercero_opcional(tercero_id: Any) -> Tercero | None:
    if tercero_id in (None, ""):
        return None
    try:
        pk = int(tercero_id)
    except (TypeError, ValueError) as exc:
        raise ContabilidadError(
            code="TER_003",
            message="Tercero no existe.",
            solution="Seleccione un tercero válido.",
            field="tercero",
            status_code=404,
        ) from exc

    tercero = Tercero.objects.filter(pk=pk).first()
    if tercero is None:
        raise ContabilidadError(
            code="TER_003",
            message="Tercero no existe.",
            solution="Seleccione un tercero válido.",
            field="tercero",
            status_code=404,
        )
    if not tercero.activo:
        raise ContabilidadError(
            code="TER_007",
            message="Tercero inactivo.",
            solution="Seleccione un tercero activo.",
            field="tercero",
            status_code=400,
        )
    return tercero


def _resolver_numero_documento(
    tipo: TipoComprobante,
    bodega: Bodega,
    numero_documento: Any,
) -> int:
    numero_solicitado: int | None = None
    if numero_documento not in (None, ""):
        numero_solicitado = _entero_positivo(numero_documento, "numero_documento")
        if numero_solicitado < 0:
            raise DocumentoCtDatosInvalidosError(
                "El número de documento no puede ser negativo.",
                field="numero_documento",
            )
    return (
        TipoComprobanteConsecutivoService.obtener_siguiente_consecutivo_e_incrementar(
            tipo, bodega, numero_solicitado
        )
    )


def _obtener_bodega_por_id(bodega_id: Any) -> Bodega:
    if bodega_id in (None, ""):
        raise DocumentoCtDatoRequeridoError(field="bodega")
    try:
        pk = int(bodega_id)
    except (TypeError, ValueError) as exc:
        raise DocumentoCtDatosInvalidosError(
            "El id de bodega no es válido.",
            field="bodega",
        ) from exc
    bodega = Bodega.objects.filter(pk=pk).first()
    if bodega is None:
        raise DocumentoCtDatosInvalidosError(
            "La bodega indicada no existe.",
            field="bodega",
        )
    return bodega


class DocumentoCtService:
    @staticmethod
    def validar_permiso_ver(user: AbstractUser | None) -> None:
        _validar_permiso_ver(user)

    @staticmethod
    def obtener_numero_sugerido(
        user: AbstractUser,
        *,
        tipo_comprobante_id: Any,
        bodega_id: Any,
    ) -> int:
        """
        Peek del siguiente número (no incrementa; informativo para el alta).
        """
        _validar_permiso_adicionar(user)
        tipo = _obtener_tipo_comprobante(tipo_comprobante_id)
        bodega = _obtener_bodega_por_id(bodega_id)
        return TipoComprobanteConsecutivoService.obtener_numero_sugerido(tipo, bodega)

    @staticmethod
    def consultar(user: AbstractUser, query_params: Any) -> QuerySet:
        _validar_permiso_ver(user)
        filtros = _parse_filtros_listado(query_params)

        queryset = DocumentoCt.objects.select_related(
            "tipo_comprobante",
            "tercero",
            "usuario",
        ).filter(tipo_comprobante_id=filtros["tipo_comprobante_id"])

        if filtros["fecha_inicial"]:
            queryset = queryset.filter(fecha_texto__gte=filtros["fecha_inicial"])
        if filtros["fecha_final"]:
            queryset = queryset.filter(fecha_texto__lte=filtros["fecha_final"])
        if filtros["prefijo"] is not None:
            queryset = queryset.filter(prefijo=filtros["prefijo"])
        if filtros["numero_documento"] is not None:
            queryset = queryset.filter(numero_documento=filtros["numero_documento"])
        if filtros["tercero_id"] is not None:
            if not Tercero.objects.filter(pk=filtros["tercero_id"]).exists():
                return queryset.none()
            queryset = queryset.filter(tercero_id=filtros["tercero_id"])
        if filtros["documento_inv_origen_id"] is not None:
            queryset = queryset.filter(
                documento_inv_origen_id=filtros["documento_inv_origen_id"]
            )
        if filtros["recibo_origen_id"] is not None:
            queryset = queryset.filter(recibo_origen_id=filtros["recibo_origen_id"])
        if filtros["comp_egreso_origen_id"] is not None:
            queryset = queryset.filter(
                comp_egreso_origen_id=filtros["comp_egreso_origen_id"]
            )
        if filtros["pos_recibo_ingreso_origen_id"] is not None:
            queryset = queryset.filter(
                pos_recibo_ingreso_origen_id=filtros["pos_recibo_ingreso_origen_id"]
            )
        if filtros["pos_recibo_egreso_origen_id"] is not None:
            queryset = queryset.filter(
                pos_recibo_egreso_origen_id=filtros["pos_recibo_egreso_origen_id"]
            )

        anulado = _parse_anulado_filtro(query_params)
        if anulado is not None:
            queryset = queryset.filter(anulado=anulado)

        estado_edicion = _entero_query_opcional(query_params, "estado_edicion")
        if estado_edicion is not None:
            queryset = queryset.filter(estado_edicion=estado_edicion, anulado=False)

        queryset = _aplicar_filtro_busqueda_listado(queryset, query_params)

        return queryset.order_by(*_parse_ordering_listado(query_params))

    @staticmethod
    def obtener_editable(documento_id: int) -> DocumentoCt:
        return _obtener_documento_editable(documento_id)

    @staticmethod
    def obtener(user: AbstractUser, documento_id: int) -> DocumentoCt:
        _validar_permiso_ver(user)
        documento = (
            DocumentoCt.objects.select_related(
                "tipo_comprobante",
                "tercero",
                "usuario",
                "asiento_ajustado_por",
            )
            .prefetch_related("items")
            .filter(pk=documento_id)
            .first()
        )
        if documento is None:
            raise DocumentoCtNoEncontradoError()
        return documento

    @staticmethod
    @atomic_tenant
    def adicionar(user: AbstractUser, payload: dict) -> DocumentoCt:
        _validar_permiso_adicionar(user)

        for campo in _CAMPOS_REQUERIDOS_CREAR:
            if not _campo_presente(payload, campo):
                raise DocumentoCtDatoRequeridoError(field=campo)

        tipo = _obtener_tipo_comprobante(payload.get("tipo_comprobante"))
        bodega = _validar_prefijo_bodega(payload.get("prefijo"))
        prefijo = bodega.prefijo

        anio = _entero_positivo(payload.get("anio"), "anio")
        mes = _entero_positivo(payload.get("mes"), "mes")
        dia = _entero_positivo(payload.get("dia"), "dia")
        _validar_fecha(anio, mes, dia)
        periodo_existe_y_esta_abierto(anio, mes)

        tercero = _validar_tercero_opcional(payload.get("tercero"))
        numero = _resolver_numero_documento(
            tipo, bodega, payload.get("numero_documento")
        )

        if DocumentoCt.objects.filter(
            tipo_comprobante=tipo,
            prefijo=prefijo,
            numero_documento=numero,
        ).exists():
            raise DocumentoCtExistenteError()

        documento_externo = str(payload.get("documento_externo") or "").strip()[:50]
        observaciones = str(payload.get("observaciones") or "").strip()

        fecha_texto = DocumentoCt.construir_fecha_texto(anio, mes, dia)

        try:
            return DocumentoCt.objects.create(
                tipo_comprobante=tipo,
                prefijo=prefijo,
                numero_documento=numero,
                anio=anio,
                mes=mes,
                dia=dia,
                fecha_texto=fecha_texto,
                tercero=tercero,
                documento_externo=documento_externo,
                observaciones=observaciones,
                anulado=False,
                estado_edicion=EstadoEdicionDocumentoCtChoices.EN_EDICION,
                usuario=user,
            )
        except IntegrityError as exc:
            raise DocumentoCtExistenteError() from exc

    @staticmethod
    @atomic_tenant
    def modificar(
        user: AbstractUser,
        documento_id: int,
        payload: dict,
        *,
        actualizar_tercero: bool = False,
    ) -> DocumentoCt:
        _validar_permiso_modificar(user)

        for campo in _CAMPOS_REQUERIDOS_MODIFICAR:
            if not _campo_presente(payload, campo):
                raise DocumentoCtDatoRequeridoError(field=campo)

        documento = _obtener_documento_editable(documento_id)

        bodega = _validar_prefijo_bodega(payload.get("prefijo"))
        prefijo = bodega.prefijo

        anio = _entero_positivo(payload.get("anio"), "anio")
        mes = _entero_positivo(payload.get("mes"), "mes")
        dia = _entero_positivo(payload.get("dia"), "dia")
        _validar_fecha(anio, mes, dia)

        # Validar que el periodo origen (actual del documento) esté abierto
        periodo_existe_y_esta_abierto(documento.anio, documento.mes)
        # Validar que el periodo destino también esté abierto (cuando cambia)
        if (documento.anio, documento.mes) != (anio, mes):
            periodo_existe_y_esta_abierto(anio, mes)

        if _campo_presente(payload, "numero_documento"):
            numero_documento = _entero_positivo(
                payload.get("numero_documento"), "numero_documento"
            )
            if numero_documento < 0:
                raise DocumentoCtDatosInvalidosError(
                    "El número de documento no puede ser negativo.",
                    field="numero_documento",
                )
        else:
            numero_documento = documento.numero_documento

        _validar_duplicado_documento(
            documento.tipo_comprobante_id,
            prefijo,
            numero_documento,
            excluir_id=documento.pk,
        )

        if actualizar_tercero:
            documento.tercero = _validar_tercero_opcional(payload.get("tercero"))

        if "documento_externo" in payload:
            documento.documento_externo = str(
                payload.get("documento_externo") or ""
            ).strip()[:50]
        if "observaciones" in payload:
            documento.observaciones = str(payload.get("observaciones") or "").strip()

        documento.prefijo = prefijo
        documento.numero_documento = numero_documento
        documento.anio = anio
        documento.mes = mes
        documento.dia = dia
        documento.fecha_texto = DocumentoCt.construir_fecha_texto(anio, mes, dia)

        try:
            documento.save(
                update_fields=[
                    "prefijo",
                    "numero_documento",
                    "anio",
                    "mes",
                    "dia",
                    "fecha_texto",
                    "tercero",
                    "documento_externo",
                    "observaciones",
                    "updated_at",
                ]
            )
        except IntegrityError as exc:
            raise DocumentoCtExistenteError() from exc

        marcar_asiento_ajustado_manual(user, documento)
        return documento

    @staticmethod
    @atomic_tenant
    def eliminar(user: AbstractUser, documento: DocumentoCt) -> None:
        _validar_permiso_eliminar(user)
        periodo_existe_y_esta_abierto(documento.anio, documento.mes)
        documento.delete()

    @staticmethod
    @atomic_tenant
    def anular(user: AbstractUser, documento_id: int) -> DocumentoCt:
        _validar_permiso_modificar(user)
        documento = _obtener_documento_para_mutacion(documento_id)
        if documento.anulado:
            raise DocumentoCtAnuladoError()
        periodo_existe_y_esta_abierto(documento.anio, documento.mes)
        _archivar_items_y_eliminar(documento)
        documento.total_debitos = Decimal("0")
        documento.total_creditos = Decimal("0")
        documento.anulado = True
        documento.save(
            update_fields=[
                "total_debitos",
                "total_creditos",
                "anulado",
                "updated_at",
            ]
        )
        from ewoa.contabilidad.services.documento_ct_origen_sync_service import (
            DocumentoCtOrigenSyncService,
        )

        DocumentoCtOrigenSyncService.sincronizar_tras_anular_ct(documento)
        return documento

    @staticmethod
    @atomic_tenant
    def cerrar_edicion(user: AbstractUser, documento_id: int) -> DocumentoCt:
        _validar_permiso_modificar(user)
        documento = _obtener_documento_para_mutacion(documento_id)
        if documento.anulado:
            raise DocumentoCtAnuladoError()
        if not documento.en_estado_edicion():
            raise DocumentoCtCerradoError()
        if not documento.items.exists():
            raise DocumentoCtSinItemsError()
        if documento.esta_descuadrado():
            raise DocumentoCtDescuadradoError()
        periodo_existe_y_esta_abierto(documento.anio, documento.mes)
        documento.estado_edicion = EstadoEdicionDocumentoCtChoices.CERRADO
        documento.save(update_fields=["estado_edicion", "updated_at"])
        return documento

    @staticmethod
    @atomic_tenant
    def abrir_edicion(user: AbstractUser, documento_id: int) -> DocumentoCt:
        _validar_permiso_modificar(user)
        documento = _obtener_documento_para_mutacion(documento_id)
        if documento.anulado:
            raise DocumentoCtAnuladoError()
        if documento.en_estado_edicion():
            raise DocumentoCtEnEdicionError()
        periodo_existe_y_esta_abierto(documento.anio, documento.mes)
        documento.estado_edicion = EstadoEdicionDocumentoCtChoices.EN_EDICION
        documento.save(update_fields=["estado_edicion", "updated_at"])
        return documento
