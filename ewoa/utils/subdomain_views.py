"""
Vistas para la API de subdominios
"""

from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .subdomain_serializers import (
    ActualizarSubdominioSerializer,
    CrearSubdominioSerializer,
)
from .subdomain_service import SubdomainService


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def listar_subdominios_view(request):
    """
    Lista todos los subdominios del dominio principal

    GET /api/subdominios/
    """
    try:
        service = SubdomainService()
        result = service.listar_subdominios()

        if result["success"]:
            return Response(result, status=status.HTTP_200_OK)
        else:
            return Response(
                {"error": result["message"]},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    except Exception as e:
        return Response(
            {"error": f"Error interno del servidor: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def crear_subdominio_view(request):
    """
    Crea un nuevo subdominio

    POST /api/subdominios/crear/
    {
        "subdominio": "miempresa",
        "ip_destino": "192.168.1.100",
        "ttl": 300
    }
    """
    try:
        serializer = CrearSubdominioSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"error": "Datos inválidos", "details": serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = serializer.validated_data
        service = SubdomainService()

        result = service.crear_subdominio(
            subdominio=data["subdominio"],
            ip_destino=data.get("ip_destino"),
            ttl=data.get("ttl", 300),
        )

        if result["success"]:
            return Response(result, status=status.HTTP_201_CREATED)
        else:
            return Response(
                {"error": result["message"]}, status=status.HTTP_400_BAD_REQUEST
            )

    except Exception as e:
        return Response(
            {"error": f"Error interno del servidor: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def obtener_subdominio_view(request, subdominio):
    """
    Obtiene información de un subdominio específico

    GET /api/subdominios/{subdominio}/
    """
    try:
        service = SubdomainService()
        result = service.obtener_subdominio(subdominio)

        if result["success"]:
            return Response(result, status=status.HTTP_200_OK)
        else:
            return Response(
                {"error": result["message"]}, status=status.HTTP_404_NOT_FOUND
            )

    except Exception as e:
        return Response(
            {"error": f"Error interno del servidor: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@api_view(["PUT", "PATCH"])
@permission_classes([IsAuthenticated])
def actualizar_subdominio_view(request, subdominio):
    """
    Actualiza la IP de destino de un subdominio

    PUT /api/subdominios/{subdominio}/
    {
        "ip_destino": "192.168.1.200",
        "ttl": 600
    }
    """
    try:
        serializer = ActualizarSubdominioSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"error": "Datos inválidos", "details": serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = serializer.validated_data
        service = SubdomainService()

        result = service.actualizar_subdominio(
            subdominio=subdominio,
            ip_destino=data["ip_destino"],
            ttl=data.get("ttl", 300),
        )

        if result["success"]:
            return Response(result, status=status.HTTP_200_OK)
        else:
            return Response(
                {"error": result["message"]}, status=status.HTTP_400_BAD_REQUEST
            )

    except Exception as e:
        return Response(
            {"error": f"Error interno del servidor: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def eliminar_subdominio_view(request, subdominio):
    """
    Elimina un subdominio

    DELETE /api/subdominios/{subdominio}/
    """
    try:
        service = SubdomainService()
        result = service.eliminar_subdominio(subdominio)

        if result["success"]:
            return Response(result, status=status.HTTP_200_OK)
        else:
            return Response(
                {"error": result["message"]}, status=status.HTTP_404_NOT_FOUND
            )

    except Exception as e:
        return Response(
            {"error": f"Error interno del servidor: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def verificar_subdominio_view(request, subdominio):
    """
    Verifica si un subdominio existe

    GET /api/subdominios/{subdominio}/verificar/
    """
    try:
        service = SubdomainService()
        existe = service.subdominio_existe(subdominio)

        return Response(
            {
                "subdominio": subdominio,
                "existe": existe,
                "full_domain": (
                    f"{subdominio}.{service.domain_name}" if existe else None
                ),
            },
            status=status.HTTP_200_OK,
        )

    except Exception as e:
        return Response(
            {"error": f"Error interno del servidor: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


# Vistas sin autenticación para pruebas (solo en desarrollo)
@api_view(["GET"])
def listar_subdominios_public_view(request):
    """
    Lista todos los subdominios (sin autenticación para pruebas)

    GET /api/subdominios/public/
    """
    try:
        service = SubdomainService()
        result = service.listar_subdominios()

        return Response(result, status=status.HTTP_200_OK)

    except Exception as e:
        return Response(
            {"error": f"Error interno del servidor: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@api_view(["GET"])
def verificar_subdominio_public_view(request, subdominio):
    """
    Verifica si un subdominio existe (sin autenticación para pruebas)

    GET /api/subdominios/{subdominio}/verificar/public/
    """
    try:
        service = SubdomainService()
        existe = service.subdominio_existe(subdominio)

        return Response(
            {
                "subdominio": subdominio,
                "existe": existe,
                "full_domain": (
                    f"{subdominio}.{service.domain_name}" if existe else None
                ),
            },
            status=status.HTTP_200_OK,
        )

    except Exception as e:
        return Response(
            {"error": f"Error interno del servidor: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
