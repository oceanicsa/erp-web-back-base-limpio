# -*- coding: utf-8 -*-
"""
Resuelve el contexto mínimo del orquestador de retenciones.

Entrada: ``Documento`` (tipo, tercero, ítems/gastos).
Salida: ``ContextoRetencion`` listo para reglas Strategy.
**No calcula tarifas**; solo normaliza bases, calidad del tercero y flags
de empresa.

Alcance base: FV / FC / Documento soporte.
Alcance condicional: NC Factura Venta si la factura origen tiene retenciones
registradas (mismas reglas FV; ``meta.omitir_monto_minimo=True``).
"""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Optional

from django.core.exceptions import ObjectDoesNotExist
from django.db import DatabaseError, connection, transaction

from ewoa.common.models.tercero import NaturalezaJuridica, SiNo
from ewoa.inventory.constants.concepto_compra_constants import ConceptoCompraChoices
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import Documento, DocumentoItem
from ewoa.inventory.services.retenciones.contratos import (
    CalidadTercero,
    CalidadTerceroDetalle,
    ClaseOperacion,
    ContextoRetencion,
    EmpresaConfigRetencion,
    ItemContextoRetencion,
    TipoItemRetencion,
)

logger = logging.getLogger(__name__)

CLASES_ORQUESTADOR = frozenset(
    {
        TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        TipoDocumentoConstants.CLASE_DOC_SOPORTE,
    }
)

_MAP_CLASE_OPERACION = {
    TipoDocumentoConstants.CLASE_FACTURA_VENTA: ClaseOperacion.FACTURA_VENTA,
    TipoDocumentoConstants.CLASE_FACTURA_COMPRA: ClaseOperacion.FACTURA_COMPRA,
    TipoDocumentoConstants.CLASE_DOC_SOPORTE: ClaseOperacion.DOC_SOPORTE,
    # NC venta: mismas reglas de cálculo que FV (param/cuentas FV).
    TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA: ClaseOperacion.FACTURA_VENTA,
}


def factura_origen_tiene_retenciones(documento: Documento) -> bool:
    """True si la factura origen de la NC es FV y tiene RF/RI > 0 en cabecera."""
    origen = getattr(documento, "factura_origen", None)
    if origen is None:
        origen_id = getattr(documento, "factura_origen_id", None)
        if origen_id in (None, ""):
            return False
        origen = (
            Documento.objects.filter(pk=origen_id)
            .select_related("tipo_de_documento")
            .only(
                "id",
                "tot_valor_retefuente",
                "tot_valor_reteica",
                "tipo_de_documento__clase_documento",
            )
            .first()
        )
    if origen is None:
        return False
    tipo_origen = getattr(origen, "tipo_de_documento", None)
    clase_origen = getattr(tipo_origen, "clase_documento", None)
    if clase_origen != TipoDocumentoConstants.CLASE_FACTURA_VENTA:
        return False
    rf = Decimal(str(origen.tot_valor_retefuente or 0))
    ri = Decimal(str(origen.tot_valor_reteica or 0))
    return rf > 0 or ri > 0


def documento_aplica_orquestador(documento: Documento) -> bool:
    """
    True si la clase está en FV/FC/DS, o es NC venta con factura origen
    que ya tiene retenciones registradas.
    """
    tipo = getattr(documento, "tipo_de_documento", None)
    clase = getattr(tipo, "clase_documento", None)
    if clase in CLASES_ORQUESTADOR:
        return True
    if clase == TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA:
        return factura_origen_tiene_retenciones(documento)
    return False


class ResolverContextoRetencion:
    """Construye ``ContextoRetencion`` sin calcular tarifas."""

    @staticmethod
    def resolver(documento: Documento) -> ContextoRetencion:
        """
        Arma el contexto de una corrida.

        Base documento: suma de bases de ítems; si no hay detalle, usa
        ``tot_gran_total - tot_valor_iva``.
        """
        tipo = documento.tipo_de_documento
        clase = int(tipo.clase_documento) if tipo else 0
        fecha = documento.fecha
        tercero = documento.tercero

        items = ResolverContextoRetencion._resolver_items(documento)
        base_items = sum((i.base_sin_iva for i in items), Decimal("0"))
        tot_iva = Decimal(str(documento.tot_valor_iva or 0))
        tot_gt = Decimal(str(documento.tot_gran_total or 0))
        # Preferir suma de ítems; si no hay detalle, aproximar sin IVA ni impuestos especiales.
        if base_items > 0:
            base_doc = base_items
        else:
            base_doc = ResolverContextoRetencion._base_retencion_desde_cabecera(
                documento
            )

        omitir_minimo = clase == TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA
        db_alias = getattr(getattr(documento, "_state", None), "db", None)
        return ContextoRetencion(
            documento_id=documento.id,
            fecha_documento=fecha,
            anio_documento=fecha.year,
            clase_documento=clase,
            clase_operacion=_MAP_CLASE_OPERACION.get(clase, ClaseOperacion.OTRA),
            tercero_id=tercero.id if tercero else None,
            calidad_tercero=ResolverContextoRetencion._calidad_tercero(tercero),
            tipo_operacion=documento.tipo_operacion,
            items=tuple(items),
            empresa_config=ResolverContextoRetencion._empresa_config(db_alias=db_alias),
            tot_gran_total=tot_gt,
            tot_valor_iva=tot_iva,
            base_documento_sin_iva=base_doc,
            meta={
                "prefijo": documento.prefijo,
                "numero_documento": documento.numero_documento,
                "omitir_monto_minimo": omitir_minimo,
                "factura_origen_id": getattr(documento, "factura_origen_id", None),
            },
        )

    @staticmethod
    def _calidad_tercero(tercero) -> Optional[CalidadTerceroDetalle]:
        if tercero is None:
            return None
        es_declarante = bool(tercero.es_declarante)
        autorretenedor = (
            getattr(tercero, "autorretenedor_en_compra", SiNo.NO) == SiNo.SI
        )
        agente = getattr(tercero, "agente_retenedor_en_venta", SiNo.NO) == SiNo.SI
        naturaleza = getattr(tercero, "naturaleza_juridica", NaturalezaJuridica.NATURAL)
        regimen_simple = ResolverContextoRetencion._tiene_o47(tercero)
        ciudad_id = getattr(tercero, "ciudad_id", None)
        ciudad_codigo_dane = None
        ciudad_obj = getattr(tercero, "ciudad", None)
        if ciudad_obj is not None:
            raw_dane = getattr(ciudad_obj, "codigo_dane", None)
            ciudad_codigo_dane = (str(raw_dane).strip() if raw_dane else None) or None
        elif ciudad_id is not None:
            ter_db = getattr(getattr(tercero, "_state", None), "db", None)
            ciudad_codigo_dane = ResolverContextoRetencion._codigo_dane_ciudad_id(
                int(ciudad_id),
                db_alias=ter_db,
            )
        return CalidadTerceroDetalle(
            es_declarante=es_declarante,
            naturaleza_juridica=str(naturaleza or ""),
            autorretenedor_en_compra=autorretenedor,
            agente_retenedor_en_venta=agente,
            regimen_simple_o47=regimen_simple,
            calidad=(
                CalidadTercero.DECLARANTE
                if es_declarante
                else CalidadTercero.NO_DECLARANTE
            ),
            ciudad_id=int(ciudad_id) if ciudad_id is not None else None,
            ciudad_codigo_dane=ciudad_codigo_dane,
        )

    @staticmethod
    def _tiene_o47(tercero) -> bool:
        try:
            with transaction.atomic():
                return tercero.responsabilidades_dian.filter(
                    responsabilidad__codigo="O-47"
                ).exists()
        except (AttributeError, ObjectDoesNotExist, DatabaseError) as exc:
            logger.warning(
                "No se pudo resolver O-47 para tercero %s: %s",
                getattr(tercero, "pk", None),
                exc,
                exc_info=True,
            )
            return False

    @staticmethod
    def _empresa_es_regimen_simple(empresa) -> bool:
        regimen = getattr(empresa, "regimen", None)
        if regimen is None:
            return False
        desc = (getattr(regimen, "descripcion", None) or "").lower()
        return "simple" in desc

    @staticmethod
    def _parse_empresa_id_from_alias(alias: Optional[str]) -> Optional[int]:
        if not alias or not str(alias).startswith("empresa_"):
            return None
        try:
            return int(str(alias).split("_", 1)[1])
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _codigo_dane_ciudad_id(
        ciudad_id: Optional[int],
        *,
        db_alias: Optional[str] = None,
    ) -> Optional[str]:
        """Solo ``codigo_dane`` (sin join a ``region`` en catálogo desactualizado)."""
        if ciudad_id is None:
            return None
        try:
            from ewoa.common.models.pais import Ciudad

            qs = Ciudad.objects.filter(pk=int(ciudad_id))
            if db_alias:
                qs = qs.using(db_alias)
            with transaction.atomic(using=db_alias or "default"):
                raw = qs.values_list("codigo_dane", flat=True).first()
        except (DatabaseError, TypeError, ValueError):
            return None
        if not raw:
            return None
        s = str(raw).strip()
        return s or None

    @staticmethod
    def _resolver_empresa_id_tenant(*, db_alias: Optional[str] = None) -> Optional[int]:
        """
        ID de SuscriptorEmpresa del request/tenant.

        El router multi-tenant usa ``get_current_db_name()`` / empresa del
        middleware; ``connection.alias`` suele quedar en ``default``. También
        acepta el alias del documento (``documento._state.db``).
        """
        try:
            from ewoa.core.middleware import get_current_db_name, get_current_empresa
        except ImportError:
            get_current_db_name = None  # type: ignore[assignment]
            get_current_empresa = None  # type: ignore[assignment]

        if get_current_empresa is not None:
            empresa = get_current_empresa()
            if empresa is not None and getattr(empresa, "pk", None) is not None:
                return int(empresa.pk)

        # BD del documento (p. ej. ``empresa_483``) antes que ``default`` genérico.
        parsed_doc = ResolverContextoRetencion._parse_empresa_id_from_alias(db_alias)
        if parsed_doc is not None:
            return parsed_doc

        for candidate in (
            get_current_db_name() if get_current_db_name is not None else None,
            getattr(connection, "alias", None),
        ):
            empresa_id = ResolverContextoRetencion._parse_empresa_id_from_alias(
                candidate
            )
            if empresa_id is not None:
                return empresa_id
        return None

    @staticmethod
    def _empresa_config(*, db_alias: Optional[str] = None) -> EmpresaConfigRetencion:
        """
        Resuelve empresa del tenant por alias ``empresa_<id>`` (no ``.first()``).
        Carga flags reales cuando existen en SuscriptorEmpresa.
        """
        tipo_persona = None
        ciudad_id = None
        ciudad_codigo_dane = None
        es_regimen_simple = None
        es_agente_retenedor = None
        es_exenta_retencion = None
        practicar_simple = False
        extras: dict = {}
        try:
            from ewoa.core.models.suscriptor import SuscriptorEmpresa

            with transaction.atomic():
                empresa_id = ResolverContextoRetencion._resolver_empresa_id_tenant(
                    db_alias=db_alias
                )
                extras["empresa_id_resuelto"] = empresa_id
                extras["documento_db_alias"] = db_alias
                empresa = None
                if empresa_id is not None:
                    empresa = (
                        SuscriptorEmpresa.objects.using("default")
                        .select_related("regimen")
                        .filter(pk=empresa_id)
                        .only(
                            "id",
                            "tipo_persona",
                            "ciudad_id",
                            "es_agente_retenedor",
                            "es_exenta_retencion",
                            "practicar_retencion_regimen_simple",
                            "regimen_id",
                            "regimen__descripcion",
                        )
                        .first()
                    )
            if empresa is not None:
                extras["suscriptor_empresa_id"] = empresa.pk
                tipo_persona = getattr(empresa, "tipo_persona", None) or "natural"
                cid = getattr(empresa, "ciudad_id", None)
                ciudad_id = int(cid) if cid is not None else None
                ciudad_codigo_dane = ResolverContextoRetencion._codigo_dane_ciudad_id(
                    ciudad_id,
                    db_alias="default",
                )
                if not ciudad_codigo_dane and db_alias:
                    ciudad_codigo_dane = (
                        ResolverContextoRetencion._codigo_dane_ciudad_id(
                            ciudad_id,
                            db_alias=db_alias,
                        )
                    )
                es_regimen_simple = (
                    ResolverContextoRetencion._empresa_es_regimen_simple(empresa)
                )
                es_agente_retenedor = bool(
                    getattr(empresa, "es_agente_retenedor", True)
                )
                es_exenta_retencion = bool(
                    getattr(empresa, "es_exenta_retencion", False)
                )
                practicar_simple = bool(
                    getattr(empresa, "practicar_retencion_regimen_simple", False)
                )
        except (ImportError, DatabaseError, ObjectDoesNotExist) as exc:
            logger.warning(
                "No se pudo resolver config empresa para retenciones: %s",
                exc,
                exc_info=True,
            )

        return EmpresaConfigRetencion(
            es_agente_retenedor=es_agente_retenedor,
            es_exenta_retencion=es_exenta_retencion,
            es_regimen_simple=es_regimen_simple,
            practicar_retencion_regimen_simple=practicar_simple,
            tipo_persona=tipo_persona,
            ciudad_id=ciudad_id,
            ciudad_codigo_dane=ciudad_codigo_dane,
            extras=extras,
        )

    @staticmethod
    def _dec_campo(obj, *nombres: str) -> Decimal:
        for nombre in nombres:
            if hasattr(obj, nombre):
                return Decimal(str(getattr(obj, nombre) or 0))
        return Decimal("0")

    @staticmethod
    def _base_retencion_item_producto(row) -> Decimal:
        """
        Base RF del ítem: valor de la operación sin IVA ni impuestos especiales.

        Preferir ``tot_base`` (neto comercial). Si falta, restar IVA + INC/IBUA/ICUI/
        licor/cigarrillo/ICL de ``tot_gran_total``.
        """
        tot_base = ResolverContextoRetencion._dec_campo(row, "tot_base")
        if tot_base > 0:
            return tot_base
        return max(
            ResolverContextoRetencion._dec_campo(row, "tot_gran_total")
            - ResolverContextoRetencion._dec_campo(row, "tot_valor_iva")
            - ResolverContextoRetencion._dec_campo(row, "tot_valor_inc")
            - ResolverContextoRetencion._dec_campo(row, "ibua_valor", "tot_valor_ibua")
            - ResolverContextoRetencion._dec_campo(row, "icui_valor", "tot_valor_icui")
            - ResolverContextoRetencion._dec_campo(
                row, "licor_valor", "tot_valor_licor"
            )
            - ResolverContextoRetencion._dec_campo(
                row, "cigarrillo_valor", "tot_valor_cigarrillo"
            )
            - ResolverContextoRetencion._dec_campo(
                row, "impuesto_icl_valor", "tot_valor_icl"
            ),
            Decimal("0"),
        )

    @staticmethod
    def _base_retencion_desde_cabecera(documento: Documento) -> Decimal:
        return max(
            ResolverContextoRetencion._dec_campo(documento, "tot_gran_total")
            - ResolverContextoRetencion._dec_campo(documento, "tot_valor_iva")
            - ResolverContextoRetencion._dec_campo(documento, "tot_valor_inc")
            - ResolverContextoRetencion._dec_campo(documento, "tot_valor_ibua")
            - ResolverContextoRetencion._dec_campo(documento, "tot_valor_icui")
            - ResolverContextoRetencion._dec_campo(documento, "tot_valor_licor")
            - ResolverContextoRetencion._dec_campo(documento, "tot_valor_cigarrillo"),
            Decimal("0"),
        )

    @staticmethod
    def _resolver_items(documento: Documento) -> list[ItemContextoRetencion]:
        items: list[ItemContextoRetencion] = []

        qs = (
            DocumentoItem.objects.filter(documento_id=documento.id)
            .select_related(
                "producto",
                "producto__tipo_inventario",
                "producto__grupo",
            )
            .all()
        )
        for row in qs:
            concepto = None
            tipo_item = TipoItemRetencion.PRODUCTO
            producto = row.producto
            if producto is not None:
                ti = getattr(producto, "tipo_inventario", None)
                if ti is not None:
                    concepto = getattr(ti, "concepto_compra", None)
                    if concepto in (
                        ConceptoCompraChoices.SERVICIOS,
                        ConceptoCompraChoices.HONORARIOS,
                        ConceptoCompraChoices.ARRENDAMIENTOS,
                    ):
                        tipo_item = TipoItemRetencion.SERVICIO
            base = ResolverContextoRetencion._base_retencion_item_producto(row)
            tipo_inv_id = None
            grupo_id = None
            if producto is not None:
                tipo_inv_id = getattr(producto, "tipo_inventario_id", None)
                grupo_id = getattr(producto, "grupo_id", None)
            items.append(
                ItemContextoRetencion(
                    origen="producto",
                    tipo_item=tipo_item,
                    referencia_id=row.id,
                    concepto_compra=concepto,
                    base_sin_iva=max(base, Decimal("0")),
                    descripcion=str(getattr(producto, "descripcion", "") or ""),
                    tipo_inventario_id=tipo_inv_id,
                    grupo_id=grupo_id,
                )
            )

        try:
            from ewoa.inventory.models.gasto_documento import GastoDocumento
        except ImportError:
            GastoDocumento = None  # type: ignore[misc, assignment]

        if GastoDocumento is not None:
            for g in GastoDocumento.objects.filter(
                documento_id=documento.id
            ).select_related("gasto"):
                base = Decimal(str(getattr(g, "valor_base", 0) or 0))
                gasto = getattr(g, "gasto", None)
                items.append(
                    ItemContextoRetencion(
                        origen="gasto",
                        tipo_item=TipoItemRetencion.GASTO,
                        referencia_id=g.id,
                        concepto_compra=None,
                        base_sin_iva=max(base, Decimal("0")),
                        descripcion=str(
                            getattr(gasto, "nombre", "")
                            or getattr(gasto, "descripcion", "")
                            or "gasto"
                        ),
                        gasto_id=getattr(g, "gasto_id", None),
                    )
                )

        try:
            from ewoa.contabilidad.models.activo_fijo_documento import (
                ActivoFijoDocumento,
            )
        except ImportError:
            ActivoFijoDocumento = None  # type: ignore[misc, assignment]

        if ActivoFijoDocumento is not None:
            for af in ActivoFijoDocumento.objects.filter(documento_id=documento.id):
                base = Decimal(str(getattr(af, "tot_gran_total", 0) or 0)) - Decimal(
                    str(getattr(af, "tot_valor_iva", 0) or 0)
                )
                items.append(
                    ItemContextoRetencion(
                        origen="activo_fijo",
                        tipo_item=TipoItemRetencion.ACTIVO_FIJO,
                        referencia_id=af.id,
                        base_sin_iva=max(base, Decimal("0")),
                        descripcion="activo_fijo",
                    )
                )

        return items
