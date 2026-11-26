import logging
from typing import Type

from django.http import HttpResponseBadRequest
from django.utils.translation import gettext_lazy as _
from rest_framework import viewsets
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.core.models.mixins import (
    CodigoDescripcionModel,
    serializar_titulos_campos_importar,
)
from ewoa.importer.utils import add_or_create_from_excel_handling_exceptions

from ..models import ImportarCodigoDescripcion, ImportChoicesCodeDescription
from ..models.interface import ImportModelInterface

LOGGER = logging.getLogger(__name__)


class ImportCodeDescriptionViewSet(viewsets.ViewSet):
    def list(self, request, table):
        if table.upper() not in ImportChoicesCodeDescription:
            return HttpResponseBadRequest("Unknown table")
        return Response(
            {
                "fields": serializar_titulos_campos_importar(
                    CodigoDescripcionModel.obtener_campos_importar()
                )
            }
        )

    def create(self, request, table):
        if table.upper() not in ImportChoicesCodeDescription:
            return HttpResponseBadRequest("Unknown table")
        success, messages = add_or_create_from_excel_handling_exceptions(
            request=request,
            table=ImportChoicesCodeDescription(table.upper()),
            import_model=ImportarCodigoDescripcion,
        )
        response_messages = [msg.as_dict() for msg in messages]
        return Response({"success": success, "messages": response_messages})


class ImportModelViewSet(viewsets.GenericViewSet):
    permission_classes = [DjangoModelPermissions]
    import_model: Type[ImportModelInterface]

    def get_queryset(self):
        # Necessary to check object permissions
        return self.import_model.objects.none()

    def list(self, request):
        return Response(
            {
                "fields": serializar_titulos_campos_importar(
                    self.import_model().destination_model().obtener_campos_importar()
                )
            }
        )

    def create(self, request):
        success, messages = add_or_create_from_excel_handling_exceptions(
            request=request,
            import_model=self.import_model,
        )
        response_messages = [msg.as_dict() for msg in messages]
        return Response({"success": success, "messages": response_messages})
