from django.core.exceptions import ObjectDoesNotExist
from django.db.models import Q
from rest_framework.decorators import action
from rest_framework.response import Response


class DynamicFormViewMixin:
    search_fields = []

    @action(detail=False, methods=["get"], url_path="search")
    def search(self, request):
        queryset = self.get_queryset()
        search_param = request.query_params.get("search")

        if search_param and self.search_fields:
            q = Q()
            for field in self.search_fields:
                q |= Q(**{f"{field}__icontains": search_param})
            queryset = queryset.filter(q)

        filtro_choices = request.query_params.dict()
        filtro_choices.pop("search", None)

        if filtro_choices:
            queryset = queryset.filter(**filtro_choices)[:10]

        return Response(self.get_display_serializer_class()(queryset, many=True).data)

    @action(detail=False, methods=["get"], url_path="meta")
    def obtener_metadatos_formulario(self, request):
        model_class = self.queryset.model
        metadata = self.get_model_metadata(model_class)

        if metadata is None:
            return Response(
                {"error": "Este modelo no tiene definida la clase MetaForm"}, status=400
            )

        modo = request.query_params.get("modo")
        id_obj = request.query_params.get("id")

        if modo in ["edit", "view"] and id_obj:
            try:
                obj = model_class.objects.get(pk=id_obj)
                initial_values = {}

                for field in model_class._meta.fields:
                    value = getattr(obj, field.name)

                    if field.is_relation:
                        if value is None:
                            initial_values[field.name] = None
                        else:
                            serializer_class = self.get_display_serializer(
                                field.related_model
                            )
                            initial_values[field.name] = serializer_class(value).data
                    else:
                        initial_values[field.name] = value

                metadata["initial_values"] = initial_values

            except ObjectDoesNotExist:
                return Response({"error": "Objeto no encontrado"}, status=404)

        return Response({"fields": metadata})

    def get_display_serializer_class(self):
        raise NotImplementedError("Debes implementar `get_display_serializer_class()`")

    def get_display_serializer(self, model_class):
        raise NotImplementedError(
            "Debes implementar `get_display_serializer(model_class)`"
        )
