import logging

from django.conf import settings
from django.contrib.auth import get_user_model, login
from django.db import transaction
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.middleware import set_current_user
from ewoa.core.services.admin_api_client import (
    complete_provisioning_login,
    get_provisioning_status,
    retry_provisioning,
)
from ewoa.users.api.views import (
    _build_authenticated_user_payload,
    _clear_other_sessions_for_user,
)

logger = logging.getLogger(__name__)
User = get_user_model()


class ProvisioningStatusView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        token = (request.query_params.get("token") or "").strip()
        if not token:
            return Response(
                {"error": "Token requerido"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            data = get_provisioning_status(token)
            return Response(data, status=status.HTTP_200_OK)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            logger.exception("Error proxy provisioning status")
            return Response(
                {"error": "No se pudo consultar el estado del provisioning"},
                status=status.HTTP_502_BAD_GATEWAY,
            )


class ProvisioningFinalizeView(APIView):
    permission_classes = [AllowAny]

    @transaction.non_atomic_requests
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def post(self, request):
        token = (request.data.get("provisioning_token") or "").strip()
        if not token:
            return Response(
                {"error": "Token de provisioning requerido"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            login_data = complete_provisioning_login(token)
            user = User.objects.get(pk=login_data["login_user_id"])

            if not request.session.session_key:
                request.session.save()
            if getattr(settings, "LOGIN_CLEAR_OTHER_SESSIONS", True):
                _clear_other_sessions_for_user(
                    user, keep_session_key=request.session.session_key
                )

            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            set_current_user(user)

            if getattr(settings, "LOGIN_SYNC_USER_TO_COMPANY_DB", True):
                from ewoa.users.utils import (
                    finalizar_asignacion_empresa_bodega_usuarios,
                    sync_user_to_company_db,
                )

                try:
                    sync_user_to_company_db(user)
                except Exception:
                    logger.warning(
                        "Sync tenant en finalize falló (no bloqueante)",
                        exc_info=True,
                    )
                # Si el tenant ya está migrado, rellena empresa_id/bodega_id ahora.
                empresa_id = getattr(user, "empresa_id", None)
                if empresa_id:
                    try:
                        final = finalizar_asignacion_empresa_bodega_usuarios(
                            int(empresa_id)
                        )
                        if final.get("skipped"):
                            logger.info(
                                "Finalize login: empresa/bodega diferido "
                                "empresa_id=%s reason=%s",
                                empresa_id,
                                final.get("reason"),
                            )
                        else:
                            logger.info(
                                "Finalize login: empresa/bodega ok "
                                "empresa_id=%s tenant_ok=%s bulk=%s",
                                empresa_id,
                                final.get("tenant_ok"),
                                final.get("bulk_updated"),
                            )
                    except Exception:
                        logger.warning(
                            "Paso final empresa/bodega en finalize falló "
                            "(no bloqueante)",
                            exc_info=True,
                        )

            response_data = _build_authenticated_user_payload(request, user)
            return Response(response_data, status=status.HTTP_200_OK)
        except User.DoesNotExist:
            return Response(
                {"error": "Usuario no encontrado"},
                status=status.HTTP_404_NOT_FOUND,
            )
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            logger.exception("Error finalizando provisioning")
            return Response(
                {"error": "No se pudo completar el inicio de sesión automático"},
                status=status.HTTP_502_BAD_GATEWAY,
            )


class ProvisioningRetryView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        token = (request.data.get("provisioning_token") or "").strip()
        if not token:
            return Response(
                {"error": "Token de provisioning requerido"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            data = retry_provisioning(token)
            return Response(data, status=status.HTTP_201_CREATED)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            logger.exception("Error proxy provisioning retry")
            return Response(
                {"error": "No se pudo reintentar el provisioning"},
                status=status.HTTP_502_BAD_GATEWAY,
            )
