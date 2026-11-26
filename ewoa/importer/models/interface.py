import abc
from typing import Any, Dict, Type

from django.core.exceptions import ObjectDoesNotExist
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.core.models.mixins import ModeloImportableExportable
from ewoa.importer.campos_defaults import normalizar_campos_para_create
from ewoa.importer.codigo_auto import (
    asegurar_codigo_en_campos,
    modelo_tiene_campo_codigo,
)


class AbstractModelMeta(abc.ABCMeta, type(models.Model)):  # type: ignore[misc]
    pass


class ImportModelInterface(models.Model, metaclass=AbstractModelMeta):  # type: ignore[misc]
    """Defines interface all import models must implement"""

    imported = models.BooleanField(_("imported"), default=False)

    class Meta:
        abstract = True

    class FoundExistingInstance(Exception):
        """When importing in only_create mode, an instance matching the key was found"""

    @abc.abstractmethod
    def destination_model(self) -> Type[ModeloImportableExportable]:
        pass

    def load_instance(self) -> ModeloImportableExportable:
        from ewoa.importer.codigo_auto import codigo_efectivo_desde_staging

        dest = self.destination_model()
        codigo_txt = codigo_efectivo_desde_staging(getattr(self, "codigo", None))
        if codigo_txt and modelo_tiene_campo_codigo(dest):
            return dest.objects.get(codigo=codigo_txt)  # type: ignore[attr-defined]
        # Sin código en Excel: detectar duplicado por descripción/nombre.
        etiqueta = getattr(self, "descripcion", None) or getattr(self, "nombre", None)
        if etiqueta and str(etiqueta).strip():
            texto = str(etiqueta).strip()
            if hasattr(dest, "descripcion"):
                return dest.objects.get(descripcion__iexact=texto)
            if hasattr(dest, "nombre"):
                return dest.objects.get(nombre__iexact=texto)
        raise ObjectDoesNotExist(
            f"No se pudo resolver instancia existente de {dest.__name__}"
        )

    def copiar_campos(self, instance: ModeloImportableExportable) -> None:
        for name, value in self.obtener_campos_con_valor().items():
            if not hasattr(instance, name):
                raise AttributeError(
                    f'Destination instance has no attribute "{name}" when importing {repr(self)}.'
                )
            setattr(instance, name, value)

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        llaves_importacion = {
            campo.llave for campo in self.destination_model().obtener_campos_importar()
        }
        # Incluir codigo aunque no venga en plantilla (auto-asignación).
        if modelo_tiene_campo_codigo(self.destination_model()):
            llaves_importacion.add("codigo")
        out = {
            key: value
            for key, value in self.__dict__.items()
            if key in llaves_importacion
        }
        # Si el staging tiene codigo tmp/vacío, no lo propagamos como definitivo.
        codigo = out.get("codigo")
        if codigo is not None and str(codigo).strip().startswith("tmp"):
            out["codigo"] = ""
        return out

    @classmethod
    def init(cls, **kwargs):
        field_names = {f.name for f in cls._meta.fields}
        filtered = {k: v for k, v in kwargs.items() if k in field_names}
        return cls(**filtered)

    @classmethod
    def map_excel_field_names(cls) -> Dict[str, str]:
        """
        Mapea nombres de campos del Excel a nombres de campos del modelo.

        Retorna un diccionario donde:
        - key: nombre del campo en el Excel
        - value: nombre del campo en el modelo

        Si un modelo no necesita mapeo, no debe implementar este método
        o debe retornar un diccionario vacío.

        Ejemplo:
            return {
                "subgrupo_descripcion": "sub_grupo_descripcion",
                "tarifa_ibua_anio": "tarifa_ibua_descripcion"
            }
        """
        return {}

    @property
    def display_name(self) -> str:
        return str(self)

    def __str__(self):
        return f"{self.__class__.__name__}"

    def __eq__(self, other) -> bool:
        return (
            self.obtener_campos_con_valor() == other.obtener_campos_con_valor()
            and self.imported == other.imported
        )

    def add_or_create(
        self, only_create: bool = False, save_import_instance: bool = True
    ):
        try:
            destination_instance = self.load_instance()
            # Si encontramos una instancia existente, siempre es un error
            raise self.FoundExistingInstance(f"Ya existe: {destination_instance}")
        except ObjectDoesNotExist:
            # Solo crear si no existe
            try:
                destination_model = self.destination_model()
                campos = normalizar_campos_para_create(
                    destination_model, self.obtener_campos_con_valor()
                )
                asegurar_codigo_en_campos(destination_model, campos)

                # Validar que los campos requeridos no estén vacíos
                for key, value in campos.items():
                    if key == "descripcion" and (not value or str(value).strip() == ""):
                        raise ValueError(
                            f"El campo '{key}' es requerido y no puede estar vacío"
                        )

                destination_instance = destination_model.objects.create(**campos)
                destination_instance.save()
            except ObjectDoesNotExist as e:
                # Re-raise DoesNotExist from obtener_campos_con_valor
                raise
        except self.FoundExistingInstance:
            # Re-raise FoundExistingInstance
            raise
        finally:
            if save_import_instance:
                self.imported = True
                self.save()
