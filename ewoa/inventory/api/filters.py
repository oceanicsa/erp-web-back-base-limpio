import re

from django.db.models import CharField, Q
from django.db.models.functions import Cast
from django_filters import (
    BooleanFilter,
    CharFilter,
    DateFilter,
    DateFromToRangeFilter,
    NumberFilter,
)
from django_filters import rest_framework as filters

from ewoa.contabilidad.constants.estado_interfaz_contabilidad import (
    EN_PROCESO,
    INTERFAZADO,
    PENDIENTE_CONTABILIDAD,
    SIN_INTERFAZAR,
)

from ..models import Bodega
from ..models.documentos import Documento, OrigenChoices
from ..models.productos import Producto
from ..models.resoluciones import Resolucion
from ..models.tipo_documento import TipoDocumento


def _parse_int_id_list(value):
    """
    Convierte query param (int, str CSV o lista) en lista de IDs enteros.
    """
    if not value:
        return []

    if isinstance(value, list):
        raw = value
    elif isinstance(value, str) and "," in value:
        raw = [v.strip() for v in value.split(",") if v.strip()]
    else:
        raw = [value]

    ids = []
    for item in raw:
        try:
            ids.append(int(item))
        except (TypeError, ValueError):
            continue
    return ids


class TipoDocumentoFilter(filters.FilterSet):
    """
    Filtros para tipos de documento (list / todos).
    """

    naturaleza = CharFilter(field_name="naturaleza", lookup_expr="exact")
    clase_documento = NumberFilter(field_name="clase_documento", lookup_expr="exact")
    activo = BooleanFilter(field_name="activo", lookup_expr="exact")

    class Meta:
        model = TipoDocumento
        fields = ["naturaleza", "clase_documento", "activo"]


class ProductoFilter(filters.FilterSet):
    """
    Filtros para el listado de productos (búsqueda avanzada).
    """

    grupo = NumberFilter(field_name="grupo", lookup_expr="exact", label="Grupo (ID)")
    subgrupo = NumberFilter(
        field_name="subgrupo", lookup_expr="exact", label="Subgrupo (ID)"
    )
    tarifa_iva = NumberFilter(
        field_name="tarifa_iva", lookup_expr="exact", label="Tarifa IVA (ID)"
    )
    maneja_existencias = BooleanFilter(
        field_name="maneja_existencias",
        lookup_expr="exact",
        label="Maneja existencias",
    )
    activo = BooleanFilter(field_name="activo", lookup_expr="exact", label="Activo")
    referencia = CharFilter(
        field_name="referencia", lookup_expr="exact", label="Referencia"
    )

    class Meta:
        model = Producto
        fields = [
            "grupo",
            "subgrupo",
            "tarifa_iva",
            "maneja_existencias",
            "activo",
            "referencia",
        ]


class BodegaFilter(filters.FilterSet):
    """
    Filtros para el listado de bodegas (búsqueda avanzada).
    """

    q = CharFilter(method="search", label="Search")
    ciudad = NumberFilter(field_name="ciudad", lookup_expr="exact", label="Ciudad (ID)")
    activo = BooleanFilter(field_name="activo", lookup_expr="exact", label="Activo")
    descripcion__icontains = CharFilter(
        field_name="descripcion", lookup_expr="icontains", label="Descripción"
    )
    prefijo__icontains = CharFilter(
        field_name="prefijo", lookup_expr="icontains", label="Prefijo"
    )

    class Meta:
        model = Bodega
        fields = (
            "q",
            "ciudad",
            "activo",
            "descripcion__icontains",
            "prefijo__icontains",
        )

    def search(self, qs, name, value):
        if not value:
            return qs
        return qs.filter(Q(prefijo__icontains=value) | Q(descripcion__icontains=value))


class ResolucionFilter(filters.FilterSet):
    """
    FilterSet para Resoluciones con filtros avanzados.
    """

    numero_resolucion = CharFilter(
        field_name="numero_resolucion",
        lookup_expr="icontains",
        label="Número de resolución",
    )
    tipo_documento = NumberFilter(
        method="filter_tipo_documento_multiple",
        label="Tipos de documento (múltiples)",
    )
    bodega = NumberFilter(
        method="filter_bodega_multiple",
        label="Bodegas (múltiples)",
    )
    tipo = NumberFilter(field_name="tipo", lookup_expr="exact", label="Tipo")
    fecha_expedicion = DateFromToRangeFilter(
        field_name="fecha_expedicion",
        label="Fecha de expedición (rango)",
    )

    class Meta:
        model = Resolucion
        fields = [
            "numero_resolucion",
            "tipo_documento",
            "bodega",
            "tipo",
            "fecha_expedicion",
        ]

    def filter_tipo_documento_multiple(self, queryset, name, value):
        """Filtra por múltiples tipos de documento.

        Acepta valores separados por comas: ?tipo_documento=1,2,3
        O múltiples parámetros: ?tipo_documento=1&tipo_documento=2
        """
        tipo_documento_ids = _parse_int_id_list(value)
        if not tipo_documento_ids:
            return queryset.none() if value else queryset
        return queryset.filter(tipo_documento_id__in=tipo_documento_ids)

    def filter_bodega_multiple(self, queryset, name, value):
        """Filtra por múltiples bodegas.

        Acepta valores separados por comas: ?bodega=1,2,3
        O múltiples parámetros: ?bodega=1&bodega=2
        """
        bodega_ids = _parse_int_id_list(value)
        if not bodega_ids:
            return queryset.none() if value else queryset
        return queryset.filter(bodega_id__in=bodega_ids)


class DocumentoFilter(filters.FilterSet):
    """
    FilterSet para Documentos con filtros avanzados.
    """

    fecha_desde = DateFilter(
        field_name="fecha",
        lookup_expr="gte",
        label="Fecha desde",
    )
    fecha_hasta = DateFilter(
        field_name="fecha",
        lookup_expr="lte",
        label="Fecha hasta",
    )
    bodega = NumberFilter(
        method="filter_bodega",
        label="Bodega",
    )
    tipo_documento = NumberFilter(
        field_name="tipo_de_documento",
        lookup_expr="exact",
        label="Tipo de documento",
    )
    tipo_de_documento = NumberFilter(
        field_name="tipo_de_documento",
        lookup_expr="exact",
        label="Tipo de documento (alias)",
    )
    tercero = NumberFilter(
        field_name="tercero",
        lookup_expr="exact",
        label="Tercero",
    )
    documento_externo = CharFilter(
        field_name="documento_externo",
        lookup_expr="exact",
        label="Documento externo",
    )
    prefijo = CharFilter(
        field_name="prefijo",
        lookup_expr="exact",
        label="Prefijo",
    )
    numero_documento = NumberFilter(
        field_name="numero_documento",
        lookup_expr="exact",
        label="Número de documento",
    )
    search = CharFilter(
        method="filter_search_numero_documento",
        label="Búsqueda por prefijo-número o número de documento",
    )
    estado_interfaz_contabilidad = NumberFilter(
        field_name="estado_interfaz_contabilidad",
        lookup_expr="exact",
        label="Estado interfaz contabilidad",
    )
    estado_contabilidad = CharFilter(
        method="filter_estado_contabilidad",
        label="Estado contabilización (contabilizado, pendiente, en_proceso)",
    )
    clase_documento = NumberFilter(
        field_name="tipo_de_documento__clase_documento",
        lookup_expr="exact",
        label="Clase de documento",
    )
    factura_origen = NumberFilter(
        field_name="factura_origen",
        lookup_expr="exact",
        label="Factura origen (notas referenciadas)",
    )
    anulado = BooleanFilter(
        field_name="anulado",
        lookup_expr="exact",
        label="Anulado",
    )
    origen = NumberFilter(
        field_name="origen",
        lookup_expr="exact",
        label="Origen del documento",
    )
    venta_virtual = BooleanFilter(
        method="filter_venta_virtual",
        label="Solo ventas tienda virtual (origen=7)",
    )

    class Meta:
        model = Documento
        fields = [
            "fecha_desde",
            "fecha_hasta",
            "bodega",
            "tipo_documento",
            "tipo_de_documento",
            "tercero",
            "documento_externo",
            "prefijo",
            "numero_documento",
            "search",
            "estado_interfaz_contabilidad",
            "estado_contabilidad",
            "clase_documento",
            "factura_origen",
            "anulado",
            "origen",
            "venta_virtual",
        ]

    def filter_venta_virtual(self, queryset, name, value):
        if value in (True, "true", "True", "1", 1):
            return queryset.filter(origen=OrigenChoices.TIENDA_VIRTUAL)
        if value in (False, "false", "False", "0", 0):
            return queryset.exclude(origen=OrigenChoices.TIENDA_VIRTUAL)
        return queryset

    def filter_estado_contabilidad(self, queryset, name, value):
        if not value:
            return queryset
        grupo = str(value).strip().lower()
        if grupo == "contabilizado":
            return queryset.filter(estado_interfaz_contabilidad=INTERFAZADO)
        if grupo == "pendiente":
            return queryset.filter(
                estado_interfaz_contabilidad__in=(
                    SIN_INTERFAZAR,
                    PENDIENTE_CONTABILIDAD,
                )
            )
        if grupo in {"en_proceso", "en-proceso"}:
            return queryset.filter(estado_interfaz_contabilidad=EN_PROCESO)
        return queryset.none()

    def filter_bodega(self, queryset, name, value):
        """Filtra documentos que tengan items en la bodega especificada.

        Como Documento no tiene bodega directamente, filtra por los items del documento.
        """
        if not value:
            return queryset

        try:
            bodega_id = int(value)
        except (ValueError, TypeError):
            return queryset.none()

        # Filtrar documentos que tengan al menos un item en la bodega especificada
        return queryset.filter(documentos_items__bodega_id=bodega_id).distinct()

    _PREFIJO_NUMERO_PATTERN = re.compile(
        r"^([A-Za-z0-9]+)\s*[-–]\s*(\d+)\s*(?:\(.+\))?$",
        re.IGNORECASE,
    )

    @staticmethod
    def _filter_numero_documento_prefijo(queryset, numero_str: str):
        """
        Coincidencia parcial al inicio del número (8 → 8, 80, 81…).
        """
        numero = str(numero_str or "").strip()
        if not numero:
            return queryset
        return queryset.annotate(
            _numero_texto=Cast(
                "numero_documento", output_field=CharField(max_length=32)
            )
        ).filter(_numero_texto__startswith=numero)

    def filter_search_numero_documento(self, queryset, name, value):
        """Filtra documentos por prefijo-número o número parcial (autocompletado).

        Ejemplos:
        - ``8`` → 01-8, 01-80, 01-81…
        - ``01-8`` → prefijo 01 y número que empiece por 8
        - ``SN-450`` → prefijo SN y número que empiece por 450
        """
        if not value:
            return queryset

        term = str(value).strip()
        if not term:
            return queryset

        match = self._PREFIJO_NUMERO_PATTERN.match(term)
        if match:
            prefijo = match.group(1)
            numero_str = match.group(2)
            qs = queryset.filter(prefijo__iexact=prefijo)
            return self._filter_numero_documento_prefijo(qs, numero_str)

        prefijo_parcial = re.match(r"^([A-Za-z0-9]+)\s*[-–]\s*$", term, re.IGNORECASE)
        if prefijo_parcial:
            return queryset.filter(prefijo__iexact=prefijo_parcial.group(1))

        if term.isdigit():
            return self._filter_numero_documento_prefijo(queryset, term)

        return queryset.filter(prefijo__icontains=term)
