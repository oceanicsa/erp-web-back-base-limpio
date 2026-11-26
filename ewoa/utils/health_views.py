import datetime
from zoneinfo import ZoneInfo

from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response


@api_view(["GET"])
@permission_classes([AllowAny])
def health_check(request):
    """
    Vista pública de salud - No requiere autenticación
    Retorna 200 OK con información básica del servidor
    """
    # Zona horaria de Colombia
    colombia_tz = ZoneInfo("America/Bogota")
    current_time = datetime.datetime.now(colombia_tz)

    return Response(
        {
            "status": "ok",
            "message": "Servidor funcionando correctamente",
            "timestamp": current_time.isoformat(),
            "timezone": "America/Bogota",
        },
        status=status.HTTP_200_OK,
    )


@api_view(["GET", "POST", "PUT", "DELETE"])
@permission_classes([AllowAny])
def api_test(request):
    """
    Vista de prueba para cualquier método HTTP.
    """
    return Response(
        {
            "method": request.method,
            "status": "success",
            "message": f"Método {request.method} ejecutado correctamente",
        },
        status=status.HTTP_200_OK,
    )
