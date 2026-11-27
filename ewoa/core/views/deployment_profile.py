from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.services.deployment_profile import build_deployment_profile


class DeploymentProfileView(APIView):
    """Capacidades y visibilidad UI (on-prem). Sin auth: el shell del front la consume."""

    permission_classes = [AllowAny]

    def get(self, request):
        return Response(build_deployment_profile())