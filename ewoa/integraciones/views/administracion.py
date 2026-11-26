"""
API interna (admin ERP) para credenciales y bandeja.
"""

from __future__ import annotations

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.integraciones.constants import SCOPE_DEFECTO_CREDENCIAL
from ewoa.integraciones.errors.errores_integracion import IntegracionError
from ewoa.integraciones.models.cliente import IntegracionCliente
from ewoa.integraciones.models.mensaje import IntegracionMensaje
from ewoa.integraciones.services.admin_operaciones_service import (
    IntegracionAdminOperacionesService,
)
from ewoa.integraciones.services.cliente_service import IntegracionClienteService
from ewoa.integraciones.services.conexion_admin_service import (
    IntegracionConexionAdminService,
)
from ewoa.integraciones.services.conexion_config_service import (
    IntegracionConexionConfigService,
)
from ewoa.integraciones.services.mensaje_ingesta_service import (
    IntegracionMensajeIngestaService,
)


class IntegracionClienteListCreateView(APIView):
    """
    GET/POST /api/integraciones/admin/clientes/
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not request.user.is_staff:
            return Response(status=status.HTTP_403_FORBIDDEN)
        empresa_id = getattr(request.user, "empresa_id", None)
        items = IntegracionCliente.objects.using("default").filter(
            empresa_id=empresa_id
        )
        data = [
            {
                "id": str(c.id),
                "client_id": c.client_id,
                "nombre": c.nombre,
                "scopes": c.scopes,
                "activo": c.activo,
                "compat_sistext_headers": c.compat_sistext_headers,
                "webhook_url": c.webhook_url,
                "conexion_id": str(c.conexion_id) if c.conexion_id else None,
                "usuario_integracion_id": c.usuario_integracion_id or None,
            }
            for c in items
        ]
        return Response({"data": data})

    def post(self, request):
        if not request.user.is_staff:
            return Response(status=status.HTTP_403_FORBIDDEN)
        empresa_id = getattr(request.user, "empresa_id", None)
        if not empresa_id:
            return Response(
                {"message": "Usuario sin empresa en sesión"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        body = request.data if isinstance(request.data, dict) else {}
        nombre = str(body.get("nombre") or "Integración").strip()
        scopes = str(body.get("scopes") or SCOPE_DEFECTO_CREDENCIAL)
        uid = body.get("usuario_integracion_id")
        usuario_integracion_id = int(uid) if uid is not None else None
        creado = IntegracionClienteService.crear(
            empresa_id=empresa_id,
            nombre=nombre,
            scopes=scopes,
            compat_sistext_headers=bool(body.get("compat_sistext_headers")),
            usuario_integracion_id=usuario_integracion_id,
        )
        cliente = creado["cliente"]
        return Response(
            {
                "client_id": cliente.client_id,
                "client_secret": creado["client_secret"],
                "conexion_id": creado.get("conexion_id"),
                "mensaje": "Guarde el secreto; no se volverá a mostrar.",
            },
            status=status.HTTP_201_CREATED,
        )


class IntegracionClienteDetailView(APIView):
    """
    PATCH y rotación de secreto.
    """

    permission_classes = [IsAuthenticated]

    def patch(self, request, cliente_id):
        if not request.user.is_staff:
            return Response(status=status.HTTP_403_FORBIDDEN)
        empresa_id = getattr(request.user, "empresa_id", None)
        body = request.data if isinstance(request.data, dict) else {}
        try:
            import uuid as uuid_mod

            data = IntegracionAdminOperacionesService.actualizar_cliente(
                empresa_id=empresa_id,
                cliente_pk=uuid_mod.UUID(str(cliente_id)),
                datos=body,
            )
        except IntegracionError as exc:
            return Response(exc.to_dict(), status=exc.status_code)
        return Response(data)


class IntegracionClienteRotarSecretoView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, cliente_id):
        if not request.user.is_staff:
            return Response(status=status.HTTP_403_FORBIDDEN)
        cliente = (
            IntegracionCliente.objects.using("default")
            .filter(
                id=cliente_id,
                empresa_id=getattr(request.user, "empresa_id", None),
            )
            .first()
        )
        if cliente is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        secret = IntegracionClienteService.rotar_secret(cliente)
        return Response(
            {
                "client_id": cliente.client_id,
                "client_secret": secret,
                "mensaje": "Guarde el secreto; no se volverá a mostrar.",
            }
        )


class IntegracionMensajeBandejaView(APIView):
    """
    GET /api/integraciones/admin/mensajes/
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not request.user.is_staff:
            return Response(status=status.HTTP_403_FORBIDDEN)
        estado = request.query_params.get("estado")
        qs = IntegracionMensaje.objects.all().order_by("-recibido_en")
        if estado:
            qs = qs.filter(estado=estado)
        qs = qs[:100]
        data = [IntegracionMensajeIngestaService.serializar_mensaje(m) for m in qs]
        return Response({"data": data})


class IntegracionMensajeAdminDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, mensaje_id):
        if not request.user.is_staff:
            return Response(status=status.HTTP_403_FORBIDDEN)
        try:
            import uuid as uuid_mod

            data = IntegracionAdminOperacionesService.obtener_mensaje_detalle(
                empresa_id=getattr(request.user, "empresa_id", None),
                mensaje_id=uuid_mod.UUID(str(mensaje_id)),
            )
        except IntegracionError as exc:
            return Response(exc.to_dict(), status=exc.status_code)
        return Response(data)


class IntegracionMensajeReintentarView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, mensaje_id):
        if not request.user.is_staff:
            return Response(status=status.HTTP_403_FORBIDDEN)
        try:
            import uuid as uuid_mod

            data = IntegracionAdminOperacionesService.reintentar_mensaje(
                empresa_id=getattr(request.user, "empresa_id", None),
                mensaje_id=uuid_mod.UUID(str(mensaje_id)),
            )
        except IntegracionError as exc:
            return Response(exc.to_dict(), status=exc.status_code)
        return Response(data)


class IntegracionMensajeReenviarWebhookView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, mensaje_id):
        if not request.user.is_staff:
            return Response(status=status.HTTP_403_FORBIDDEN)
        try:
            import uuid as uuid_mod

            data = IntegracionAdminOperacionesService.reenviar_webhook(
                empresa_id=getattr(request.user, "empresa_id", None),
                mensaje_id=uuid_mod.UUID(str(mensaje_id)),
            )
        except IntegracionError as exc:
            return Response(exc.to_dict(), status=exc.status_code)
        return Response(data)


class IntegracionConexionListView(APIView):
    """
    GET/POST /api/integraciones/admin/conexiones/
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not request.user.is_staff:
            return Response(status=status.HTTP_403_FORBIDDEN)
        empresa_id = getattr(request.user, "empresa_id", None)
        if not empresa_id:
            return Response(
                {"message": "Usuario sin empresa en sesión"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        data = IntegracionConexionAdminService.listar_conexiones(
            empresa_id=empresa_id,
        )
        return Response(data)

    def post(self, request):
        if not request.user.is_staff:
            return Response(status=status.HTTP_403_FORBIDDEN)
        empresa_id = getattr(request.user, "empresa_id", None)
        if not empresa_id:
            return Response(
                {"message": "Usuario sin empresa en sesión"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        body = request.data if isinstance(request.data, dict) else {}
        try:
            data = IntegracionConexionConfigService.crear(
                empresa_id=empresa_id,
                datos=body,
            )
        except IntegracionError as exc:
            return Response(exc.to_dict(), status=exc.status_code)
        return Response(data, status=status.HTTP_201_CREATED)


class IntegracionConexionDetailView(APIView):
    """
    GET/PATCH /api/integraciones/admin/conexiones/<conexion_id>/
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, conexion_id):
        if not request.user.is_staff:
            return Response(status=status.HTTP_403_FORBIDDEN)
        empresa_id = getattr(request.user, "empresa_id", None)
        if not empresa_id:
            return Response(
                {"message": "Usuario sin empresa en sesión"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            import uuid as uuid_mod

            data = IntegracionConexionAdminService.obtener_conexion(
                empresa_id=empresa_id,
                conexion_id=uuid_mod.UUID(str(conexion_id)),
            )
        except IntegracionError as exc:
            return Response(exc.to_dict(), status=exc.status_code)
        return Response(data)

    def patch(self, request, conexion_id):
        if not request.user.is_staff:
            return Response(status=status.HTTP_403_FORBIDDEN)
        empresa_id = getattr(request.user, "empresa_id", None)
        if not empresa_id:
            return Response(
                {"message": "Usuario sin empresa en sesión"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        body = request.data if isinstance(request.data, dict) else {}
        try:
            import uuid as uuid_mod

            data = IntegracionConexionConfigService.actualizar(
                empresa_id=empresa_id,
                conexion_id=uuid_mod.UUID(str(conexion_id)),
                datos=body,
            )
        except IntegracionError as exc:
            return Response(exc.to_dict(), status=exc.status_code)
        return Response(data)


class IntegracionConexionEjecucionesListView(APIView):
    """
    GET /api/integraciones/admin/conexiones/<conexion_id>/ejecuciones/
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, conexion_id):
        if not request.user.is_staff:
            return Response(status=status.HTTP_403_FORBIDDEN)
        empresa_id = getattr(request.user, "empresa_id", None)
        if not empresa_id:
            return Response(
                {"message": "Usuario sin empresa en sesión"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            import uuid as uuid_mod

            page = int(request.query_params.get("page", 1))
            page_size = int(
                request.query_params.get(
                    "pageSize", request.query_params.get("page_size", 10)
                )
            )
            data = IntegracionConexionAdminService.listar_ejecuciones(
                empresa_id=empresa_id,
                conexion_id=uuid_mod.UUID(str(conexion_id)),
                desde=request.query_params.get("desde"),
                hasta=request.query_params.get("hasta"),
                resultado=request.query_params.get("resultado"),
                page=page,
                page_size=page_size,
            )
        except IntegracionError as exc:
            return Response(exc.to_dict(), status=exc.status_code)
        except ValueError:
            return Response(
                {"message": "Parámetros de paginación inválidos"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(data)


class IntegracionConexionEjecutarPullView(APIView):
    """
    POST /api/integraciones/admin/conexiones/<conexion_id>/ejecutar-pull/
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, conexion_id):
        if not request.user.is_staff:
            return Response(status=status.HTTP_403_FORBIDDEN)
        empresa_id = getattr(request.user, "empresa_id", None)
        if not empresa_id:
            return Response(
                {"message": "Usuario sin empresa en sesión"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            import uuid as uuid_mod

            data = IntegracionConexionAdminService.ejecutar_pull_manual(
                empresa_id=empresa_id,
                conexion_id=uuid_mod.UUID(str(conexion_id)),
                usuario_id=getattr(request.user, "id", None),
            )
        except IntegracionError as exc:
            return Response(exc.to_dict(), status=exc.status_code)
        return Response(data, status=status.HTTP_201_CREATED)


class IntegracionConexionEjecutarEnvioView(APIView):
    """
    POST /api/integraciones/admin/conexiones/<conexion_id>/ejecutar-envio/
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, conexion_id):
        if not request.user.is_staff:
            return Response(status=status.HTTP_403_FORBIDDEN)
        empresa_id = getattr(request.user, "empresa_id", None)
        if not empresa_id:
            return Response(
                {"message": "Usuario sin empresa en sesión"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            import uuid as uuid_mod

            data = IntegracionConexionAdminService.ejecutar_envio_manual(
                empresa_id=empresa_id,
                conexion_id=uuid_mod.UUID(str(conexion_id)),
                usuario_id=getattr(request.user, "id", None),
            )
        except IntegracionError as exc:
            return Response(exc.to_dict(), status=exc.status_code)
        return Response(data, status=status.HTTP_201_CREATED)


class IntegracionEjecucionItemsListView(APIView):
    """
    GET /api/integraciones/admin/ejecuciones/<ejecucion_id>/items/
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, ejecucion_id):
        if not request.user.is_staff:
            return Response(status=status.HTTP_403_FORBIDDEN)
        empresa_id = getattr(request.user, "empresa_id", None)
        if not empresa_id:
            return Response(
                {"message": "Usuario sin empresa en sesión"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            page = int(request.query_params.get("page", 1))
            page_size = int(
                request.query_params.get(
                    "pageSize", request.query_params.get("page_size", 10)
                )
            )
            data = IntegracionConexionAdminService.listar_items_ejecucion(
                empresa_id=empresa_id,
                ejecucion_id=int(ejecucion_id),
                resultado=request.query_params.get("resultado"),
                page=page,
                page_size=page_size,
            )
        except IntegracionError as exc:
            return Response(exc.to_dict(), status=exc.status_code)
        except ValueError:
            return Response(
                {"message": "Parámetros inválidos"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(data)
