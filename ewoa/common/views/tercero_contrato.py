from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from ewoa.common.errors.errores_tercero import TerceroContratoValidationError
from ewoa.common.models.tercero import Tercero, TerceroContrato
from ewoa.common.serializers.tercero_contrato import (
    TerceroContratoDetailSerializer,
    TerceroContratoListSerializer,
    TerceroContratoSerializer,
)
from ewoa.utils.permissions import get_dynamic_permissions


class TerceroContratoViewSet(viewsets.ModelViewSet):
    """
    ViewSet para manejar contratos de terceros

    Endpoints disponibles:
    - GET /api/terceros/{tercero_id}/contratos/ - Listar contratos de un tercero
    - POST /api/terceros/{tercero_id}/contratos/ - Crear contrato para un tercero
    - GET /api/terceros/{tercero_id}/contratos/{id}/ - Obtener detalle de un contrato
    - PUT/PATCH /api/terceros/{tercero_id}/contratos/{id}/ - Actualizar contrato
    - DELETE /api/terceros/{tercero_id}/contratos/{id}/ - Eliminar contrato
    """

    queryset = TerceroContrato.objects.all()
    permission_classes = [
        get_dynamic_permissions(["common.view_tercero"], methods=["GET"]),
        get_dynamic_permissions(["common.add_tercero"], methods=["POST"]),
        get_dynamic_permissions(["common.change_tercero"], methods=["PUT", "PATCH"]),
        get_dynamic_permissions(["common.delete_tercero"], methods=["DELETE"]),
    ]

    @staticmethod
    def format_serializer_error_message(
        error_msg: str, field_name: str
    ) -> tuple[str, str]:
        """
        Convierte mensajes de error técnicos en mensajes amigables para el usuario.

        Returns:
            tuple: (mensaje_amigable, solucion)
        """
        error_lower = str(error_msg).lower()

        # Mapeo de nombres de campos técnicos a nombres amigables
        friendly_names = {
            "fecha": "Fecha",
            "contrato": "Contrato",
            "descripcion": "Descripción",
            "tercero_id": "Tercero",
            "porcentaje_administracion": "Porcentaje de Administración",
            "porcentaje_imprevistos": "Porcentaje de Imprevistos",
            "porcentaje_utilidad": "Porcentaje de Utilidad",
            "observaciones": "Observaciones",
            "activo": "Activo",
            "pactado_con_aiu": "Pactado con AIU",
        }
        friendly_field_name = friendly_names.get(field_name, field_name)

        # Detectar errores de formato de fecha
        if "fecha" in field_name.lower() and (
            "formato" in error_lower or "format" in error_lower
        ):
            return (
                f"Fecha con formato erróneo. Use uno de los siguientes formatos en su lugar: YYYY-MM-DD.",
                f"Proporcione la fecha en formato YYYY-MM-DD (ejemplo: 2025-11-23)",
            )

        # Detectar errores de "objeto no existe" o "clave primaria inválida"
        if (
            "objeto no existe" in error_lower
            or "clave primaria" in error_lower
            or "invalid pk" in error_lower
            or "no existe" in error_lower
        ):
            return (
                f"El {friendly_field_name} seleccionado no existe o no está disponible",
                f"Seleccione un {friendly_field_name} válido",
            )

        # Detectar errores de "required" o "obligatorio"
        if "required" in error_lower or "obligatorio" in error_lower:
            return (
                f"El campo {friendly_field_name} es obligatorio",
                f"Proporcione un valor para el campo {friendly_field_name}",
            )

        # Detectar errores de "invalid" o "inválido"
        if "invalid" in error_lower or "inválido" in error_lower:
            return (
                f"El valor proporcionado para {friendly_field_name} no es válido",
                f"Verifique que el valor del campo {friendly_field_name} sea correcto",
            )

        # Detectar errores de contrato duplicado
        if (
            "ya existe un contrato" in error_lower
            or "contrato con este número" in error_lower
        ):
            return (
                f"Ya existe un contrato con este número",
                f"Proporcione un número de contrato único",
            )

        # Detectar errores de AIU con porcentajes en cero
        if "pactado con aiu" in error_lower and (
            "porcentaje" in error_lower or "mayor a cero" in error_lower
        ):
            return (
                f"Si el contrato está pactado con AIU, al menos uno de los porcentajes (administración, imprevistos o utilidad) debe ser mayor a cero",
                f"Configure al menos uno de los porcentajes de AIU (administración, imprevistos o utilidad) con un valor mayor a cero",
            )

        # Si no se puede convertir, devolver el mensaje original pero con el nombre del campo amigable
        return (
            str(error_msg).replace(field_name, friendly_field_name),
            f"Verifique el campo {friendly_field_name}",
        )

    def _convert_serializer_errors_to_standard_format(self, serializer_errors):
        """
        Convierte los errores del serializer al formato estándar con code, message, solution, field.

        Args:
            serializer_errors: Diccionario de errores del serializer de DRF

        Returns:
            list: Lista de errores en formato estándar
        """
        errors_list = []
        for field, error_messages in serializer_errors.items():
            if isinstance(error_messages, list):
                for error_msg in error_messages:
                    friendly_message, solution = self.format_serializer_error_message(
                        str(error_msg), field
                    )
                    errors_list.append(
                        {
                            "code": "TER_CON_001",
                            "message": friendly_message,
                            "solution": solution,
                            "field": field,
                        }
                    )
            else:
                friendly_message, solution = self.format_serializer_error_message(
                    str(error_messages), field
                )
                errors_list.append(
                    {
                        "code": "TER_CON_001",
                        "message": friendly_message,
                        "solution": solution,
                        "field": field,
                    }
                )
        return errors_list

    def get_serializer_class(self):
        """Retornar el serializer apropiado según la acción"""
        if self.action == "list":
            return TerceroContratoListSerializer
        elif self.action == "retrieve":
            return TerceroContratoDetailSerializer
        return TerceroContratoSerializer

    def get_queryset(self):
        """Filtrar contratos por tercero"""
        tercero_id = self.kwargs.get("tercero_pk")
        if tercero_id:
            return TerceroContrato.objects.filter(tercero_id=tercero_id).order_by(
                "-fecha", "-created_at"
            )
        return TerceroContrato.objects.none()

    def list(self, request, tercero_pk=None):
        """Listar contratos de un tercero específico"""
        try:
            # Verificar que el tercero existe
            tercero = get_object_or_404(Tercero, id=tercero_pk)

            # Obtener parámetros de filtrado
            search = request.query_params.get("search", "")
            activo = request.query_params.get("activo")
            pactado_con_aiu = request.query_params.get("pactado_con_aiu")

            # Construir queryset con filtros
            queryset = self.get_queryset()

            if search:
                queryset = queryset.filter(
                    Q(contrato__icontains=search)
                    | Q(descripcion__icontains=search)
                    | Q(observaciones__icontains=search)
                )

            if activo is not None:
                queryset = queryset.filter(activo=activo.lower() == "true")

            if pactado_con_aiu is not None:
                queryset = queryset.filter(
                    pactado_con_aiu=pactado_con_aiu.lower() == "true"
                )

            # Paginación
            page = self.paginate_queryset(queryset)
            if page is not None:
                serializer = self.get_serializer(page, many=True)
                return self.get_paginated_response(serializer.data)

            serializer = self.get_serializer(queryset, many=True)
            return Response(
                {
                    "success": True,
                    "data": serializer.data,
                    "tercero": {
                        "id": tercero.id,
                        "nombre": tercero.nombre_persona_o_empresa,
                        "identificacion": tercero.identificacion,
                    },
                }
            )

        except Exception as e:
            return Response(
                {"success": False, "message": f"Error al listar contratos: {str(e)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

    def create(self, request, tercero_pk=None):
        """Crear nuevo contrato para un tercero"""
        try:
            # Verificar que el tercero existe
            tercero = get_object_or_404(Tercero, id=tercero_pk)

            # Agregar tercero_id a los datos
            data = request.data.copy()
            data["tercero_id"] = tercero_pk

            serializer = self.get_serializer(data=data)
            if serializer.is_valid():
                contrato = serializer.save()
                return Response(
                    {
                        "success": True,
                        "message": "Contrato creado exitosamente",
                        "data": TerceroContratoDetailSerializer(contrato).data,
                    },
                    status=status.HTTP_201_CREATED,
                )
            else:
                # Convertir errores del serializer al formato estándar
                errors_list = self._convert_serializer_errors_to_standard_format(
                    serializer.errors
                )
                raise TerceroContratoValidationError(errors=errors_list)

        except TerceroContratoValidationError as e:
            return Response(e.detail, status=e.status_code)
        except Exception as e:
            return Response(
                {"success": False, "message": f"Error al crear contrato: {str(e)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

    def retrieve(self, request, tercero_pk=None, pk=None):
        """Obtener detalle de un contrato específico"""
        try:
            # Verificar que el tercero existe
            tercero = get_object_or_404(Tercero, id=tercero_pk)

            # Obtener el contrato
            contrato = get_object_or_404(TerceroContrato, id=pk, tercero_id=tercero_pk)

            serializer = self.get_serializer(contrato)
            return Response({"success": True, "data": serializer.data})

        except Exception as e:
            return Response(
                {"success": False, "message": f"Error al obtener contrato: {str(e)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

    def update(self, request, tercero_pk=None, pk=None):
        """Actualizar contrato existente"""
        try:
            # Verificar que el tercero existe
            tercero = get_object_or_404(Tercero, id=tercero_pk)

            # Obtener el contrato
            contrato = get_object_or_404(TerceroContrato, id=pk, tercero_id=tercero_pk)

            # Agregar tercero_id a los datos si no está presente
            data = request.data.copy()
            if "tercero_id" not in data:
                data["tercero_id"] = tercero_pk

            serializer = self.get_serializer(contrato, data=data)
            if serializer.is_valid():
                contrato = serializer.save()
                return Response(
                    {
                        "success": True,
                        "message": "Contrato actualizado exitosamente",
                        "data": TerceroContratoDetailSerializer(contrato).data,
                    }
                )
            else:
                # Convertir errores del serializer al formato estándar
                errors_list = self._convert_serializer_errors_to_standard_format(
                    serializer.errors
                )
                raise TerceroContratoValidationError(errors=errors_list)

        except TerceroContratoValidationError as e:
            return Response(e.detail, status=e.status_code)
        except Exception as e:
            return Response(
                {
                    "success": False,
                    "message": f"Error al actualizar contrato: {str(e)}",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

    def destroy(self, request, tercero_pk=None, pk=None):
        """Eliminar contrato"""
        try:
            # Verificar que el tercero existe
            tercero = get_object_or_404(Tercero, id=tercero_pk)

            # Obtener el contrato
            contrato = get_object_or_404(TerceroContrato, id=pk, tercero_id=tercero_pk)

            contrato.delete()
            return Response(
                {"success": True, "message": "Contrato eliminado exitosamente"},
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            return Response(
                {"success": False, "message": f"Error al eliminar contrato: {str(e)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

    @action(detail=False, methods=["get"], url_path="estadisticas")
    def estadisticas(self, request, tercero_pk=None):
        """Obtener estadísticas de contratos de un tercero"""
        try:
            # Verificar que el tercero existe
            tercero = get_object_or_404(Tercero, id=tercero_pk)

            queryset = self.get_queryset()

            total_contratos = queryset.count()
            contratos_activos = queryset.filter(activo=True).count()
            contratos_inactivos = queryset.filter(activo=False).count()
            contratos_pactados_aiu = queryset.filter(pactado_con_aiu=True).count()

            # Contratos por año
            from django.db.models import Count
            from django.db.models.functions import ExtractYear

            contratos_por_ano = (
                queryset.annotate(ano=ExtractYear("fecha"))
                .values("ano")
                .annotate(total=Count("id"))
                .order_by("-ano")
            )

            return Response(
                {
                    "success": True,
                    "data": {
                        "tercero": {
                            "id": tercero.id,
                            "nombre": tercero.nombre_persona_o_empresa,
                            "identificacion": tercero.identificacion,
                        },
                        "estadisticas": {
                            "total_contratos": total_contratos,
                            "contratos_activos": contratos_activos,
                            "contratos_inactivos": contratos_inactivos,
                            "contratos_pactados_aiu": contratos_pactados_aiu,
                            "contratos_por_ano": list(contratos_por_ano),
                        },
                    },
                }
            )

        except Exception as e:
            return Response(
                {
                    "success": False,
                    "message": f"Error al obtener estadísticas: {str(e)}",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
