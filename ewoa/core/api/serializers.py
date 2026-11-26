"""Serializadores para los modelos de la aplicación core."""

from typing import OrderedDict

from django.utils.encoding import force_str
from rest_framework import serializers

# Importación movida dentro de la función para evitar importación circular
from rest_framework.metadata import SimpleMetadata

from ewoa.core.models.referencias_y_items import TablaGenerica


class BaseDisplaySerializer(serializers.ModelSerializer):
    value = serializers.SerializerMethodField()
    display_name = serializers.SerializerMethodField()

    class Meta:
        abstract = True
        fields = ["value", "display_name"]

    def get_value(self, obj):
        return obj.id

    def get_display_name(self, obj):
        # Intentar usar el método display_name si existe
        if hasattr(obj, "display_name"):
            return str(obj.display_name)
        # Si no existe, usar el método __str__
        return str(obj)


class FkMetadata(SimpleMetadata):
    """Clase para el serializador FkMetadata."""

    def get_serializer_info(self, serializer):
        """
        Given an instance of a serializer, return a dictionary of metadata
        about its fields.
        """
        if hasattr(serializer, "child"):
            # If this is a `ListSerializer` then we want to examine the
            # underlying child serializer instance instead.
            serializer = serializer.child
        # This is custom, it allows to reflect specific behavior defined on the serializer Meta
        try:
            extra_data = serializer.Meta.extra_data
        except AttributeError:
            extra_data = {}

        try:
            additional_fields = serializer.Meta.additional_fields
        except AttributeError:
            additional_fields = {}

        model = serializer.Meta.model

        # This is custom, it allows the View method to avoid loading all the choices
        no_choices = bool(serializer.context["request"].GET.get("no_choices", False))

        data = OrderedDict(
            [
                (
                    field_name,
                    self.get_field_info(
                        model,
                        field,
                        extra_data.get(field.field_name, {}),
                        no_choices,
                        serializer,
                    ),
                )
                for field_name, field in serializer.fields.items()
                if not isinstance(field, serializers.HiddenField)
            ]
        )
        data["additional_fields"] = additional_fields
        return data

    def get_field_info(
        self, model, field, extra_data: dict, no_choices: bool, serializer=None
    ):
        """
        Given an instance of a serializer field, return a dictionary
        of metadata about it.
        """
        field_info = OrderedDict()
        field_info["type"] = self.label_lookup[field]
        field_info["required"] = getattr(field, "required", False)

        attrs = [
            "read_only",
            "label",
            "help_text",
            "min_length",
            "max_length",
            "min_value",
            "max_value",
        ]

        for attr in attrs:
            value = getattr(field, attr, None)
            if value is not None and value != "":
                field_info[attr] = force_str(value, strings_only=True)

        if getattr(field, "child", None):
            field_info["child"] = self.get_field_info(
                field.child, extra_data, no_choices, serializer
            )
        elif getattr(field, "fields", None):
            field_info["children"] = self.get_serializer_info(field)

        if "default" in extra_data:
            field_info["default"] = extra_data["default"]
        elif model._meta.get_field(field.field_name).get_default():
            field_info["default"] = model._meta.get_field(
                field.field_name
            ).get_default()

        if "required" in extra_data:
            field_info["required"] = extra_data["required"]

        load_choices = not no_choices and not field_info.get("read_only")
        if load_choices and hasattr(field, "queryset"):
            queryset_args = extra_data.get("queryset_args", {})
            if (
                serializer
                and field.field_name == "tipo_identificacion"
                and serializer.__class__.__name__ == "TerceroSerializer"
            ):
                field_info["choices"] = [
                    {
                        "value": item.pk,
                        "display_name": force_str(item, strings_only=True),
                        "es_empresa": item.es_empresa,
                    }
                    for item in field.queryset.filter(**queryset_args)
                ]
            else:
                field_info["choices"] = [
                    {
                        "value": item.pk,
                        "display_name": force_str(item, strings_only=True),
                    }
                    for item in field.queryset.filter(**queryset_args)
                ]
        elif load_choices and hasattr(field, "choices"):
            field_info["choices"] = [
                {
                    "value": choice_value,
                    "display_name": force_str(choice_name, strings_only=True),
                }
                for choice_value, choice_name in field.choices.items()
            ]

        return field_info


class TablaGenericaSerializer(serializers.ModelSerializer):
    class Meta:
        model = TablaGenerica
        fields = "__all__"
