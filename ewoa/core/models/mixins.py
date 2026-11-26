import abc
import ast
import logging
from typing import Any, Dict, FrozenSet, List, NamedTuple, Optional, Tuple, Type

from django.core.exceptions import FieldDoesNotExist, ValidationError
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from ewoa.core.utils.exporter_excel_pdf import ExcelGenerator, ExportarColumnaProp
from ewoa.core.utils.validators import (
    normalizar_codigo,
    normalizar_descripcion,
    validar_codigo,
    validar_descripcion,
)

from .abstract import AbstractModelMeta

LOGGER = logging.getLogger(__name__)

MSJ_ERROR_INACTIVO = _("no está activo")


class ActivoModel(models.Model):

    activo = models.BooleanField(_("activo"), default=True, null=False, blank=False)

    class ErrorInactivo(ValidationError):
        """
        Instance is inactive.
        """

    class Meta:
        abstract = True

    def check_activo(self) -> None:
        if not self.activo:
            raise self.ErrorInactivo(
                f"{self.__class__._meta.verbose_name} {self} {MSJ_ERROR_INACTIVO}"
            )


class CampoDescripcionTipoImportar(NamedTuple):
    llave: str
    titulo: str
    tipo: Type
    opciones: Optional[List[Tuple[str, str]]] = (
        None  # Lista de tuplas (valor, descripción) para campos choice
    )
    obligatorio: bool = False

    def titulo_con_obligatorio(self) -> str:
        """
        Título para UI y encabezados Excel; marca obligatorios con « *».
        """
        if self.obligatorio:
            return f"{self.titulo} *"
        return self.titulo

    def __str__(self) -> str:
        """
        Genera el título con las opciones formateadas si existen.
        """
        titulo = self.titulo_con_obligatorio()
        opciones = self.opciones
        if opciones is not None and isinstance(opciones, list) and len(opciones) > 0:
            opciones_str = ", ".join(
                f"{valor}: {descripcion}" for valor, descripcion in opciones  # type: ignore[arg-type]
            )
            return f"{titulo} ({opciones_str})"
        return titulo


def serializar_titulos_campos_importar(
    campos: List[CampoDescripcionTipoImportar],
) -> List[str]:
    """
    Serializa títulos de campos importables para API y UI.
    """
    from ewoa.importer.codigo_auto import excluir_codigo_catalogo_de_campos

    return [
        c.titulo_con_obligatorio() for c in excluir_codigo_catalogo_de_campos(campos)
    ]


class ModeloImportableExportable(models.Model, metaclass=AbstractModelMeta):  # type: ignore[misc]
    """
    Defines interface all import models must implement.
    """

    class Meta:
        abstract = True

    class FoundExistingInstance(Exception):
        """
        When importing in only_create mode, an instance matching the key was found.
        """

    @classmethod
    @abc.abstractmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        pass

    @classmethod
    @abc.abstractmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        pass

    @classmethod
    def obtener_filas_ejemplo_importar(cls) -> List[Dict[str, Any]]:
        """
        Filas de ejemplo para la plantilla Excel de importación.
        """
        return []


class CodigoDescripcionModel(ModeloImportableExportable):

    codigo = models.SlugField(
        _("código"), max_length=20, unique=True, validators=[validar_codigo]
    )
    descripcion = models.CharField(
        _("descripción"),
        max_length=250,
        unique=True,
        null=False,
        blank=False,
        validators=[validar_descripcion],
    )

    def clean(self):
        """
        Normaliza la descripción según la configuración de case.
        """
        super().clean()
        if hasattr(self, "descripcion") and self.descripcion:
            self.descripcion = normalizar_descripcion(self.descripcion)

    class Meta:
        abstract = True
        ordering = ["codigo"]

    @property
    def display_name(self) -> str:
        return str(self)

    def __str__(self):
        return f"{self.codigo} - {self.descripcion}"

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="codigo", titulo="Código", ancho_porcentaje=30),
            ExportarColumnaProp(
                llave="descripcion", titulo="Descripción", ancho_porcentaje=70
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        # Excel nunca pide ``codigo``: se auto-asigna en el importer.
        return [
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Descripción", tipo=str
            ),
        ]


class CodigoDescripcionModelUnico(CodigoDescripcionModel):
    codigo = models.SlugField(_("código"), max_length=100, unique=True)
    descripcion = models.CharField(
        _("descripción"),
        max_length=300,
        unique=True,
        validators=[validar_descripcion],
    )

    class Meta:
        abstract = True


class CodigoDescripcionActivoModel(CodigoDescripcionModel, ActivoModel):

    class Meta:
        abstract = True


class CodigoDescripcionActivoForItemsModel(CodigoDescripcionActivoModel):
    class Meta:
        abstract = True


class SearchableMixin:
    search_date_param = "search_date"
    search_param = "search"
    search_fields = []
    search_date_fields = []

    def get_serializer_class(self):
        if (
            self.request.method == "GET"
            and self.search_param in self.request.query_params
        ):
            return self.serializer_class
        return self.serializer_class

    def get_queryset(self):
        # Importación local para evitar circular import
        from ewoa.common.utils.registrar_log_estadisticas import (
            registrar_log_estadisticas,
        )

        registrar_log_estadisticas(self)

        queryset = super().get_queryset()
        search_query = self.request.query_params.get(self.search_param, None)
        search_date_query = self.request.query_params.get(self.search_date_param, None)

        if search_query and self.search_fields:
            query = Q()
            has_valid_filters = False

            for field in self.search_fields:
                if "__" in field:
                    query |= Q(**{f"{field}__unaccent": search_query})
                    has_valid_filters = True
                    continue

                try:
                    model_field = queryset.model._meta.get_field(field)
                except FieldDoesNotExist:
                    query |= Q(**{f"{field}__unaccent": search_query})
                    has_valid_filters = True
                    continue

                if self._is_text_field(model_field):
                    query |= Q(**{f"{field}__unaccent": search_query})
                    has_valid_filters = True
                elif self._is_numeric_field(model_field):
                    # Validar que el valor de búsqueda sea numérico
                    try:
                        # Intentar convertir a número según el tipo de campo
                        if isinstance(
                            model_field,
                            (
                                models.IntegerField,
                                models.BigIntegerField,
                                models.SmallIntegerField,
                            ),
                        ):
                            numeric_value = int(search_query)
                            query |= Q(**{field: numeric_value})
                            has_valid_filters = True
                        elif isinstance(
                            model_field, (models.DecimalField, models.FloatField)
                        ):
                            numeric_value = float(search_query)
                            query |= Q(**{field: numeric_value})
                            has_valid_filters = True
                    except (ValueError, TypeError):
                        # Si no es numérico, simplemente ignorar este campo (no buscar en él)
                        continue
                else:
                    query |= Q(**{field: search_query})
                    has_valid_filters = True

            # Si no hay filtros válidos, devolver queryset vacío
            if not has_valid_filters:
                return queryset.none()

            queryset = queryset.filter(query)
            return queryset

        elif search_date_query and self.search_date_fields:
            queryset = self._apply_date_filters(queryset, search_date_query)
            return queryset
        else:
            return queryset

    @staticmethod
    def _is_text_field(field: models.Field) -> bool:
        text_field_types = (
            models.CharField,
            models.TextField,
            models.EmailField,
            models.SlugField,
        )
        return isinstance(field, text_field_types)

    @staticmethod
    def _is_numeric_field(field: models.Field) -> bool:
        """
        Verificar si un campo es numérico.
        """
        numeric_field_types = (
            models.IntegerField,
            models.BigIntegerField,
            models.SmallIntegerField,
            models.PositiveIntegerField,
            models.PositiveSmallIntegerField,
            models.DecimalField,
            models.FloatField,
        )
        return isinstance(field, numeric_field_types)

    def _raise_search_validation_error(self, field: str, search_query: str):
        """
        Lanzar error de validación para búsqueda en campos numéricos.
        """
        error_message = f"El campo '{field}' es numérico. El valor de búsqueda '{search_query}' no es válido"
        solution_message = (
            f"Ingrese un valor numérico válido para buscar en el campo {field}"
        )

        # Intentar usar el error de validación del ViewSet si está disponible
        if hasattr(self, "exception_classes") and self.exception_classes:
            # Buscar ValidationError en las clases de excepción
            for exc_class in self.exception_classes:
                if "ValidationError" in exc_class.__name__:
                    # Construir detail con el formato estándar
                    detail = {
                        "message": error_message,
                        "errors": [
                            {
                                "code": getattr(
                                    exc_class, "default_code", "VALIDATION_ERROR"
                                ),
                                "message": error_message,
                                "solution": solution_message,
                                "field": field,
                            }
                        ],
                    }
                    raise exc_class(message=error_message, detail=detail)

        # Si no hay error personalizado, usar uno genérico de DRF
        from rest_framework.exceptions import ValidationError as DRFValidationError

        raise DRFValidationError(
            {
                field: [
                    f"El campo '{field}' es numérico. El valor '{search_query}' no es válido. Ingrese un número."
                ]
            }
        )

    def _apply_date_filters(self, queryset, search_date_query):
        """
        Aplica filtros de fecha basados en el formato de la consulta.
        """
        try:
            filter_dict = self._parse_date_query(search_date_query)
            if filter_dict:
                queryset = queryset.filter(**filter_dict)
            else:
                # Fallback al comportamiento original
                queryset = self._apply_simple_date_filter(queryset, search_date_query)
        except Exception:
            # Si falla cualquier parsing, usar comportamiento original
            queryset = self._apply_simple_date_filter(queryset, search_date_query)

        return queryset

    def _parse_date_query(self, search_date_query):
        """
        Parsea la consulta de fecha y retorna un diccionario de filtros.
        """
        # Caso 1: Filtros complejos entre comillas dobles
        if search_date_query.startswith('"') and search_date_query.endswith('"'):
            return self._parse_quoted_filters(search_date_query[1:-1])

        # Caso 2: Múltiples filtros separados por comas
        elif "," in search_date_query:
            return self._parse_comma_separated_filters(search_date_query)

        # Caso 3: Un solo filtro con operador
        elif "=" in search_date_query:
            return self._parse_single_filter(search_date_query)

        # Caso 4: Fecha simple (sin operadores)
        return None

    def _parse_quoted_filters(self, filter_string):
        """
        Parsea filtros entre comillas dobles usando ast.literal_eval.
        """
        try:
            import ast

            return ast.literal_eval(f"dict({filter_string})")
        except (SyntaxError, NameError, ValueError, TypeError):
            return None

    def _parse_comma_separated_filters(self, search_date_query):
        """
        Parsea filtros separados por comas.
        """
        filter_dict = {}
        filters = search_date_query.split(",")

        for filter_part in filters:
            filter_part = filter_part.strip()
            if "=" in filter_part:
                key, value = filter_part.split("=", 1)
                key = key.strip()
                value = value.strip().strip("'").strip('"')
                filter_dict[key] = value

        return filter_dict if filter_dict else None

    def _parse_single_filter(self, search_date_query):
        """
        Parsea un solo filtro con operador.
        """
        field_operator, value = search_date_query.split("=", 1)
        field_operator = field_operator.strip()
        value = value.strip().strip("'").strip('"')
        return {field_operator: value}

    def _apply_simple_date_filter(self, queryset, search_date_query):
        """
        Aplica el filtro de fecha original a todos los campos search_date_fields.
        """
        for field in self.search_date_fields:
            queryset = queryset.filter(**{f"{field}__date": search_date_query})
        return queryset


def obtener_excel_base_de_campos(
    campos: List[CampoDescripcionTipoImportar],
    nombre: str,
    modelo_cls: Optional[Type] = None,
    filas_ejemplo: Optional[List[Dict[str, Any]]] = None,
    request: Optional[object] = None,
    columnas_bloqueadas_llaves: Optional[FrozenSet[str]] = None,
):
    from ewoa.importer.codigo_auto import excluir_codigo_catalogo_de_campos

    campos = excluir_codigo_catalogo_de_campos(campos)
    columnas = [ExportarColumnaProp(llave=c.llave, titulo=str(c)) for c in campos]
    if filas_ejemplo is None:
        filas_ejemplo = []
        if modelo_cls is not None and hasattr(
            modelo_cls, "obtener_filas_ejemplo_importar"
        ):
            filas_ejemplo = modelo_cls.obtener_filas_ejemplo_importar()
    nombre_limpio = str(nombre).replace("/", "_").replace(" ", "_")
    titulo = f"Importar {nombre}"
    excel = ExcelGenerator(file_name=f"importar_{nombre_limpio}.xlsx")
    return excel.generar(
        header=titulo,
        columnas=columnas,
        data_source=filas_ejemplo,
        mostrar_fecha_hora_generacion=False,
        request=request,
        nombre_hoja=str(nombre)[:31],
        plantilla_importacion=True,
        columnas_bloqueadas_llaves=columnas_bloqueadas_llaves,
    )


def crear_campo_importar_con_choices(
    llave: str,
    titulo: str,
    tipo: Type,
    choices_class: Optional[Type[models.Choices]] = None,
    obligatorio: bool = False,
) -> CampoDescripcionTipoImportar:
    """Helper para crear un CampoDescripcionTipoImportar con opciones de choices.

    Args:
        llave: Nombre del campo
        titulo: Título descriptivo del campo
        tipo: Tipo de dato (str, int, etc.)
        choices_class: Clase de choices de Django (ej: NaturalezaChoices)

    Returns:
        CampoDescripcionTipoImportar con opciones formateadas automáticamente
    """
    opciones = None
    if choices_class:
        try:
            opciones = [(choice.value, str(choice.label)) for choice in choices_class]
        except (AttributeError, TypeError):
            # Si no es una clase de choices válida, continuar sin opciones
            pass

    return CampoDescripcionTipoImportar(
        llave=llave,
        titulo=titulo,
        tipo=tipo,
        opciones=opciones,
        obligatorio=obligatorio,
    )


class FormMetadataMixin:
    def get_field_type(self, field):
        if isinstance(field, models.CharField):
            return "string"
        if isinstance(field, models.SlugField):
            return "slug"
        if isinstance(field, models.IntegerField):
            return "integer"
        if isinstance(field, models.DecimalField):
            return "decimal"
        if isinstance(field, models.BooleanField):
            return "boolean"
        if isinstance(field, models.ForeignKey):
            return "foreign_key"
        if isinstance(field, models.DateField):
            return "date"
        if isinstance(field, models.DateTimeField):
            return "datetime"
        return "unknown"

    def get_model_metadata(self, model_class):
        metaform = getattr(model_class, "MetaForm", None)
        if not metaform or not hasattr(metaform, "fields"):
            return None

        model_fields = model_class._meta.get_fields()
        meta_fields = metaform.fields
        fields_by_row = {}

        for field in model_fields:
            if field.name not in meta_fields:
                continue

            field_meta = meta_fields[field.name]

            if self.get_field_type(field) == "foreign_key":
                field_meta.setdefault("min_search_length", 3)

            # Valores por defecto de layout visual
            row_number = field_meta.get("row", 1)
            cols = field_meta.get("cols", 12)
            if cols > 12 or cols < 1:
                cols = 12  # valor de fallback seguro

            field_info = {
                "name": field.name,
                "label": field.verbose_name.title(),
                "type": self.get_field_type(field),
                "required": not getattr(field, "blank", False),
                "read_only": not getattr(field, "editable", True),
                "cols": cols,
                "posicion": field_meta.get("posicion", 99),
            }

            # Mezclar otros metadatos personalizados
            field_info.update(
                {
                    k: v
                    for k, v in field_meta.items()
                    if k not in ["cols", "row", "posicion"]
                }
            )

            if field_info["type"] == "foreign_key" and field_meta.get(
                "incluir_choices", True
            ):
                related_model = field.related_model
                filtro_choices = field_meta.get("filtro_choices", {})

                queryset = related_model.objects.filter(**filtro_choices)
                field_info["choices"] = [
                    {"value": obj.pk, "display_name": str(obj)} for obj in queryset
                ]

            if row_number not in fields_by_row:
                fields_by_row[row_number] = []
            fields_by_row[row_number].append(field_info)

        # Construir estructura ordenada por fila y por posición
        rows = [
            {"row": row, "fields": sorted(fields, key=lambda f: f.get("posicion", 99))}
            for row, fields in sorted(fields_by_row.items())
        ]

        return {"rows": rows}


class DescripcionModel(ModeloImportableExportable):
    descripcion = models.CharField(
        _("descripción"),
        max_length=250,
        unique=True,
        blank=False,
        null=False,
        validators=[validar_descripcion],
    )

    def clean(self):
        """
        Normaliza la descripción según la configuración de case.
        """
        super().clean()
        if hasattr(self, "descripcion") and self.descripcion:
            self.descripcion = normalizar_descripcion(self.descripcion)

    class Meta:
        abstract = True
        ordering = ["descripcion"]


class CreateUpdateMixin(ModeloImportableExportable, ActivoModel):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class DescripcionCreateUpdateMixin(DescripcionModel, CreateUpdateMixin):

    class Meta:
        abstract = True


class CodigoDescripcionCreateUpdateMixin(
    CodigoDescripcionModel, CreateUpdateMixin, ActivoModel
):

    class Meta:
        abstract = True


class DescripcionActivoCreateUpdateMixin(DescripcionCreateUpdateMixin):

    class Meta:
        abstract = True
