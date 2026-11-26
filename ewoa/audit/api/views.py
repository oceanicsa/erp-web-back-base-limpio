"""
API views for the core app.
"""

from datetime import datetime, timedelta

from django.contrib.auth import get_user_model
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.audit.api.serializers import LogAccesoSerializer, LogEntrySerializer
from ewoa.audit.models import LogEntry
from ewoa.core.utils import viewsets
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.utils.permissions import get_dynamic_permissions


class CustomPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


class LogAccesosView(APIView):
    """
    Vista específica para logs de acceso con formato personalizado.
    """

    permission_classes = [IsAuthenticated]

    def get_fecha_relativa(self, fecha):
        """
        Convierte una fecha a formato relativo.
        """
        ahora = timezone.now()
        diferencia = ahora - fecha

        # Hoy
        if fecha.date() == ahora.date():
            return "Hoy"

        # Ayer
        if fecha.date() == (ahora - timedelta(days=1)).date():
            return "Ayer"

        # Esta semana (últimos 7 días)
        if diferencia.days < 7:
            return "Esta semana"

        # Semana pasada (7-14 días)
        if 7 <= diferencia.days < 14:
            return "Semana pasada"

        # Hace X semanas
        semanas = diferencia.days // 7
        if semanas < 4:
            return f"Hace {semanas} semanas"

        # Este mes
        if fecha.month == ahora.month and fecha.year == ahora.year:
            return "Este mes"

        # Mes pasado
        mes_pasado = ahora - timedelta(days=30)
        if fecha.month == mes_pasado.month and fecha.year == mes_pasado.year:
            return "Mes pasado"

        # Hace X meses
        meses = (ahora.year - fecha.year) * 12 + (ahora.month - fecha.month)
        if meses < 12:
            return f"Hace {meses} meses"

        # Este año
        if fecha.year == ahora.year:
            return "Este año"

        # Año pasado
        if fecha.year == ahora.year - 1:
            return "Año pasado"

        # Hace X años
        años = ahora.year - fecha.year
        return f"Hace {años} años"

    def get(self, request):
        """
        Obtiene logs de acceso con filtros específicos.
        """
        # Verificar permisos
        if not request.user.has_perm("audit.view_logentry"):
            return Response(
                {"success": False, "message": "No tiene permisos para acceder a logs"},
                status=401,
            )

        # Obtener parámetros
        fecha_inicial = request.query_params.get("fecha_inicial")
        fecha_final = request.query_params.get("fecha_final")
        usuario = request.query_params.get("usuario")

        # Validar parámetros requeridos
        if not fecha_inicial or not fecha_final:
            return Response(
                {
                    "success": False,
                    "message": "Los parámetros fecha_inicial y fecha_final son requeridos",
                },
                status=400,
            )

        try:
            # Convertir fechas
            fecha_inicial_dt = datetime.strptime(fecha_inicial, "%Y-%m-%d").replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            fecha_final_dt = datetime.strptime(fecha_final, "%Y-%m-%d").replace(
                hour=23, minute=59, second=59, microsecond=999999
            )
        except ValueError:
            return Response(
                {
                    "success": False,
                    "message": "Formato de fecha inválido. Use YYYY-MM-DD",
                },
                status=400,
            )

        # Construir filtros
        filtros = {"timestamp__gte": fecha_inicial_dt, "timestamp__lte": fecha_final_dt}

        if usuario:
            filtros["actor__username__icontains"] = usuario

        # Obtener logs de acceso y logout
        logs = (
            LogEntry.objects.filter(**filtros)
            .filter(Q(changes__icontains="login") | Q(changes__icontains="logout"))
            .order_by("timestamp")
        )

        # Procesar logs para crear la estructura solicitada
        accesos_data = []
        sesiones_activas = {}  # Para rastrear sesiones sin cerrar

        for log in logs:
            changes = log.changes or ""
            changes_lower = changes.lower()

            if "login" in changes_lower and "fallido" not in changes_lower:
                # Es un login exitoso
                sesion_data = {
                    "id": log.id,
                    "inicio_sesion": log.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                    "inicio_sesion_info": self.get_fecha_relativa(log.timestamp),
                    "usuario_id": log.actor.id if log.actor else None,
                    "usuario_nombre": (
                        log.actor.username if log.actor else "Usuario Desconocido"
                    ),
                    "user_agent": (
                        log.additional_data.get("user_agent", "")
                        if log.additional_data
                        else ""
                    ),
                    "ip": log.remote_addr or "",
                    "cierre_sesion": None,
                }

                # Guardar sesión activa
                sesiones_activas[log.actor.id if log.actor else "unknown"] = sesion_data

            elif "logout" in changes_lower:
                # Es un logout
                user_id = log.actor.id if log.actor else "unknown"

                if user_id in sesiones_activas:
                    # Cerrar sesión existente
                    sesiones_activas[user_id]["cierre_sesion"] = log.timestamp.strftime(
                        "%Y-%m-%d %H:%M:%S"
                    )
                    accesos_data.append(sesiones_activas[user_id])
                    del sesiones_activas[user_id]
                else:
                    # Logout sin login previo registrado
                    sesion_data = {
                        "id": log.id,
                        "inicio_sesion": None,
                        "inicio_sesion_info": None,
                        "usuario_id": log.actor.id if log.actor else None,
                        "usuario_nombre": (
                            log.actor.username if log.actor else "Usuario Desconocido"
                        ),
                        "user_agent": (
                            log.additional_data.get("user_agent", "")
                            if log.additional_data
                            else ""
                        ),
                        "ip": log.remote_addr or "",
                        "cierre_sesion": log.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                    }
                    accesos_data.append(sesion_data)

        # Agregar sesiones activas (sin logout)
        for sesion in sesiones_activas.values():
            accesos_data.append(sesion)

        # Ordenar por fecha de inicio (o cierre si no hay inicio)
        accesos_data.sort(
            key=lambda x: x["inicio_sesion"] or x["cierre_sesion"], reverse=True
        )

        return Response(
            {"message": "Lista de accesos", "data": accesos_data}, status=200
        )


def detect_device_type(user_agent):
    """
    Detecta el tipo de dispositivo basado en el user agent.
    """
    if not user_agent:
        return "desconocido"

    user_agent_lower = user_agent.lower()

    if any(
        keyword in user_agent_lower
        for keyword in ["mobile", "android", "iphone", "ipod"]
    ):
        return "mobile"
    elif any(keyword in user_agent_lower for keyword in ["tablet", "ipad"]):
        return "tablet"
    else:
        return "desktop"


def detect_browser(user_agent):
    """
    Detecta el navegador basado en el user agent.
    """
    if not user_agent:
        return "desconocido"

    user_agent_lower = user_agent.lower()

    if "chrome" in user_agent_lower and "edg" not in user_agent_lower:
        return "Chrome"
    elif "firefox" in user_agent_lower:
        return "Firefox"
    elif "safari" in user_agent_lower and "chrome" not in user_agent_lower:
        return "Safari"
    elif "edge" in user_agent_lower or "edg" in user_agent_lower:
        return "Edge"
    elif "opera" in user_agent_lower:
        return "Opera"
    else:
        return "Otro"


class BitacoraViewSet(viewsets.GenericViewSet):
    serializer_class = LogEntrySerializer
    queryset = LogEntry.objects.all()

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["audit.view_logentry"], methods=["GET"])
        ],
    )
    def buscar(self, request):
        object_id = request.query_params.get("object_id")
        fecha_inicial = request.query_params.get("fecha_inicial")
        fecha_final = request.query_params.get("fecha_final")
        usuario = request.query_params.get("usuario")
        tabla = request.query_params.get("tabla")
        codigo = request.query_params.get("codigo")
        tipo_acceso = request.query_params.get("tipo_acceso")
        accion = request.query_params.get("accion")

        filtros = {}

        if object_id:
            filtros["object_id"] = object_id
        if fecha_inicial:
            fecha_inicial_dt = datetime.strptime(fecha_inicial, "%Y-%m-%d").replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            filtros["timestamp__gte"] = fecha_inicial_dt
        if fecha_final:
            fecha_final_dt = datetime.strptime(fecha_final, "%Y-%m-%d").replace(
                hour=23, minute=59, second=59, microsecond=999999
            )
            filtros["timestamp__lte"] = fecha_final_dt
        if usuario:
            filtros["actor__username__icontains"] = usuario
        if tabla:
            filtros["tabla"] = tabla
        if codigo:
            filtros["human_identification__icontains"] = codigo
        if accion:
            # Mapear nombres en español a valores numéricos de ACTIONS
            accion_map = {
                "Eliminar": LogEntry.ACTIONS.delete,
                "Actualizar": LogEntry.ACTIONS.update,
                "Crear": LogEntry.ACTIONS.create,
                "Personalizado": LogEntry.ACTIONS.custom,
                "delete": LogEntry.ACTIONS.delete,
                "update": LogEntry.ACTIONS.update,
                "create": LogEntry.ACTIONS.create,
                "custom": LogEntry.ACTIONS.custom,
            }
            # También aceptar valores numéricos directamente
            if accion.isdigit():
                accion_value = int(accion)
                if accion_value in [0, 1, 2, 3]:
                    filtros["action"] = accion_value
            elif accion in accion_map:
                filtros["action"] = accion_map[accion]

        bitacoras = LogEntry.objects.select_related("actor", "content_type").filter(
            **filtros
        )

        if tipo_acceso:
            if tipo_acceso == "login":
                bitacoras = bitacoras.filter(
                    Q(changes__icontains="login")
                    | Q(changes__icontains="inicio de sesión")
                    | Q(changes__icontains="autenticación")
                )
            elif tipo_acceso == "logout":
                bitacoras = bitacoras.filter(
                    Q(changes__icontains="logout")
                    | Q(changes__icontains="cierre de sesión")
                    | Q(changes__icontains="desconexión")
                )
            elif tipo_acceso == "acceso_fallido":
                bitacoras = bitacoras.filter(
                    Q(changes__icontains="Failed login")
                    | Q(changes__icontains="intento fallido")
                    | Q(changes__icontains="autenticación fallida")
                )

        paginator = CustomPagination()
        paginated_bitacoras = paginator.paginate_queryset(bitacoras, request)
        serializer = LogEntrySerializer(paginated_bitacoras, many=True)
        return paginator.get_paginated_response(serializer.data)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["audit.view_logentry"], methods=["GET"])
        ],
    )
    def detalle(self, request):
        log_id = request.query_params.get("id")
        if not log_id or not str(log_id).isdigit():
            return Response(
                {"message": "Parámetro id requerido."},
                status=400,
            )
        entry = (
            LogEntry.objects.select_related("actor", "content_type")
            .filter(pk=int(log_id))
            .first()
        )
        if not entry:
            return Response({"message": "Registro no encontrado."}, status=404)
        return Response(LogEntrySerializer(entry).data)

    @action(
        detail=False,
        methods=["get"],
        url_path="usuarios-filtro",
        permission_classes=[
            get_dynamic_permissions(["audit.view_logentry"], methods=["GET"])
        ],
    )
    def usuarios_filtro(self, request):
        """
        Usuarios de la empresa del usuario autenticado (incluye eliminados).
        """
        from ewoa.users.services.global_empresa_access_service import (
            es_cuenta_equipo_oceanic,
            usuario_puede_ver_cuentas_equipo_oceanic,
        )

        User = get_user_model()
        empresa_id = getattr(request.user, "empresa_id", None)
        if not empresa_id:
            return Response([])

        qs = User.all_objects.filter(empresa_id=empresa_id).order_by("username")
        puede_ver_equipo = usuario_puede_ver_cuentas_equipo_oceanic(request.user)

        rows = []
        for user in qs.only(
            "id",
            "username",
            "name",
            "is_active",
            "is_deleted",
            "email",
            "acceso_todas_empresas",
        ):
            if not puede_ver_equipo and es_cuenta_equipo_oceanic(user):
                continue
            username = (
                getattr(user, "username_sin_prefijo", user.username) or user.username
            )
            nombre = (getattr(user, "name", None) or username).strip()
            eliminado = bool(getattr(user, "is_deleted", False)) or not user.is_active
            etiqueta = f"{nombre} (@{username})"
            if eliminado:
                etiqueta = f"{etiqueta} — Eliminado"
            rows.append(
                {
                    "id": user.id,
                    "username": username,
                    "label": etiqueta,
                    "eliminado": eliminado,
                }
            )
        return Response(rows)

    @action(
        detail=False,
        methods=["get"],
        url_path="tablas-filtro",
        permission_classes=[
            get_dynamic_permissions(["audit.view_logentry"], methods=["GET"])
        ],
    )
    def tablas_filtro(self, request):
        from ewoa.audit.log_entry_presentacion import etiqueta_tabla_filtro

        nombres = (
            LogEntry.objects.exclude(tabla="")
            .values_list("tabla", flat=True)
            .distinct()
            .order_by("tabla")
        )
        rows = []
        vistos = set()
        for nombre in nombres:
            if not nombre or nombre in vistos:
                continue
            vistos.add(nombre)
            rows.append(
                {
                    "value": nombre,
                    "label": etiqueta_tabla_filtro(nombre),
                }
            )
        rows.sort(key=lambda item: item["label"].lower())
        return Response(rows)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["audit.view_logentry"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        """Exportar bitácoras a Excel o PDF.

        Aplica los mismos filtros que el método buscar.
        """
        # Aplicar los mismos filtros que el método buscar
        object_id = request.query_params.get("object_id")
        fecha_inicial = request.query_params.get("fecha_inicial")
        fecha_final = request.query_params.get("fecha_final")
        usuario = request.query_params.get("usuario")
        tabla = request.query_params.get("tabla")
        codigo = request.query_params.get("codigo")
        tipo_acceso = request.query_params.get("tipo_acceso")
        accion = request.query_params.get("accion")

        # Construir queryset con los filtros aplicados
        queryset = LogEntry.objects.select_related("actor", "content_type").all()

        # Aplicar filtros de fecha
        if fecha_inicial:
            fecha_inicial_dt = datetime.strptime(fecha_inicial, "%Y-%m-%d").replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            queryset = queryset.filter(timestamp__gte=fecha_inicial_dt)
        if fecha_final:
            fecha_final_dt = datetime.strptime(fecha_final, "%Y-%m-%d").replace(
                hour=23, minute=59, second=59, microsecond=999999
            )
            queryset = queryset.filter(timestamp__lte=fecha_final_dt)

        # Aplicar otros filtros
        if object_id:
            queryset = queryset.filter(object_id=object_id)
        if usuario:
            queryset = queryset.filter(actor__username__icontains=usuario)
        if tabla:
            queryset = queryset.filter(tabla=tabla)
        if codigo:
            queryset = queryset.filter(human_identification__icontains=codigo)
        if accion:
            # Mapear nombres en español a valores numéricos de ACTIONS
            accion_map = {
                "Eliminar": LogEntry.ACTIONS.delete,
                "Actualizar": LogEntry.ACTIONS.update,
                "Crear": LogEntry.ACTIONS.create,
                "Personalizado": LogEntry.ACTIONS.custom,
                "delete": LogEntry.ACTIONS.delete,
                "update": LogEntry.ACTIONS.update,
                "create": LogEntry.ACTIONS.create,
                "custom": LogEntry.ACTIONS.custom,
            }
            if accion.isdigit():
                accion_value = int(accion)
                if accion_value in [0, 1, 2, 3]:
                    queryset = queryset.filter(action=accion_value)
            elif accion in accion_map:
                queryset = queryset.filter(action=accion_map[accion])

        if tipo_acceso:
            if tipo_acceso == "login":
                queryset = queryset.filter(
                    Q(changes__icontains="login")
                    | Q(changes__icontains="inicio de sesión")
                    | Q(changes__icontains="autenticación")
                )
            elif tipo_acceso == "logout":
                queryset = queryset.filter(
                    Q(changes__icontains="logout")
                    | Q(changes__icontains="cierre de sesión")
                    | Q(changes__icontains="desconexión")
                )
            elif tipo_acceso == "acceso_fallido":
                queryset = queryset.filter(
                    Q(changes__icontains="Failed login")
                    | Q(changes__icontains="intento fallido")
                    | Q(changes__icontains="autenticación fallida")
                )

        # Obtener columnas del modelo
        from django.http import FileResponse

        from ewoa.core.utils.exporter_excel_pdf import (
            ExcelGenerator,
            ExportarFormato,
            ReportLabGenerator,
            _filtrar_columnas_seleccionadas,
            _obtener_nombre_modelo_para_header,
        )

        todas_las_columnas = LogEntry.obtener_columnas_exportar()

        # Obtener columnas seleccionadas del query parameter
        columnas_param = request.query_params.get("columnas", None)
        columnas_seleccionadas = None
        if columnas_param:
            columnas_seleccionadas = [col.strip() for col in columnas_param.split(",")]

        # Filtrar columnas
        columnas_a_exportar = _filtrar_columnas_seleccionadas(
            todas_las_columnas, columnas_seleccionadas
        )

        # Obtener formato de exportación
        tipo_export = request.query_params.get("formato", "excel").lower()
        if tipo_export == "pdf":
            formato = ExportarFormato.PDF
        elif tipo_export == "excel":
            formato = ExportarFormato.EXCEL
        else:
            from rest_framework import status
            from rest_framework.response import Response

            return Response(
                {"message": "Tipo de exportación no válido. Use 'excel' o 'pdf'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Generar archivo
        nombre_header = _obtener_nombre_modelo_para_header(LogEntry)
        queryset = queryset.order_by("-timestamp")

        # Para PDF, limitar la cantidad de registros para evitar errores de layout
        # Excel puede manejar más registros sin problemas
        if formato == ExportarFormato.PDF:
            total_registros = queryset.count()
            limite_pdf = 1000  # Límite razonable para PDF
            if total_registros > limite_pdf:
                from rest_framework import status
                from rest_framework.response import Response

                return Response(
                    {
                        "message": f"Demasiados registros para exportar a PDF ({total_registros} registros). "
                        f"El límite es {limite_pdf} registros. "
                        "Por favor, use filtros más específicos o exporte a Excel.",
                        "total_registros": total_registros,
                        "limite_pdf": limite_pdf,
                        "sugerencia": "Use filtros de fecha más específicos o exporte a Excel para ver todos los registros.",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            queryset = queryset[:limite_pdf]

        if formato == ExportarFormato.EXCEL:
            excel = ExcelGenerator(file_name=f"reporte_bitacora.xlsx")
            return excel.generar(
                header=nombre_header,
                columnas=columnas_a_exportar,
                data_source=queryset,
                mostrar_fecha_hora_generacion=True,
                request=request,
                nombre_hoja=nombre_header[:31],
            )
        else:  # PDF
            pdf = ReportLabGenerator(file_name=f"reporte_bitacora.pdf")
            pdf_file = pdf.generar(
                columnas=columnas_a_exportar,
                data_source=queryset,
                header=nombre_header,
                mostrar_fecha_hora_generacion=True,
                request=request,
            )
            return FileResponse(open(pdf_file, "rb"), content_type="application/pdf")
