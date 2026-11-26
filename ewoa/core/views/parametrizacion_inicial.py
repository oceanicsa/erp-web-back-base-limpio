"""API del wizard de parametrización inicial (tenant ERP)."""

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.services.parametrizacion_inicial_service import (
    ParametrizacionInicialService,
    _CONFIG_UNSET,
)
from ewoa.inventory.services.forma_pago_services import FormaPagoService


class ParametrizacionDatosGeneralesView(APIView):
    """
    Paso 1 — Datos generales de la empresa (SuscriptorEmpresa en admin).

    GET  → razon_social, nit, email
    PATCH → actualiza solo campos enviados
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        data = ParametrizacionInicialService.obtener_datos_generales(request.user)
        return Response({"data": data}, status=status.HTTP_200_OK)

    def patch(self, request):
        data = ParametrizacionInicialService.actualizar_datos_generales(
            request.user, request.data or {}
        )
        return Response(
            {"message": "Datos de empresa actualizados.", "data": data},
            status=status.HTTP_200_OK,
        )


class ParametrizacionResponsableIvaView(APIView):
    """
    Paso 2 — Responsabilidad de IVA.

    GET  → estado actual (régimen + configs tenant)
    PATCH → { "responsable_iva": true|false, "tarifa_iva_id": <opcional> }
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        data = ParametrizacionInicialService.obtener_responsable_iva(
            request.user, request
        )
        return Response({"data": data}, status=status.HTTP_200_OK)

    def patch(self, request):
        body = request.data or {}
        if "responsable_iva" not in body:
            return Response(
                {
                    "message": "Falta el campo responsable_iva.",
                    "errors": [
                        {
                            "code": "PARAM_001",
                            "message": "responsable_iva es obligatorio.",
                            "field": "responsable_iva",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        responsable = body.get("responsable_iva")
        if not isinstance(responsable, bool):
            return Response(
                {
                    "message": "responsable_iva debe ser booleano.",
                    "errors": [
                        {
                            "code": "PARAM_002",
                            "message": "Use true o false.",
                            "field": "responsable_iva",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        tarifa_id = body.get("tarifa_iva_id")
        if tarifa_id is not None:
            try:
                tarifa_id = int(tarifa_id)
            except (TypeError, ValueError):
                return Response(
                    {
                        "message": "tarifa_iva_id inválido.",
                        "errors": [
                            {
                                "code": "PARAM_003",
                                "message": "Debe ser un entero.",
                                "field": "tarifa_iva_id",
                            }
                        ],
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        data = ParametrizacionInicialService.actualizar_responsable_iva(
            request.user,
            request,
            responsable_iva=responsable,
            tarifa_iva_id=tarifa_id,
        )
        return Response(
            {"message": "Responsabilidad de IVA configurada.", "data": data},
            status=status.HTTP_200_OK,
        )


class ParametrizacionResponsableIncView(APIView):
    """
    Paso 3 — Impuesto Nacional al Consumo (INC).

    GET  → estado actual (responsable + tarifa INC por defecto)
    PATCH → { "responsable_inc": true|false, "tarifa_inc_id": <obligatorio si true> }
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        data = ParametrizacionInicialService.obtener_responsable_inc(
            request.user, request
        )
        return Response({"data": data}, status=status.HTTP_200_OK)

    def patch(self, request):
        body = request.data or {}
        if "responsable_inc" not in body:
            return Response(
                {
                    "message": "Falta el campo responsable_inc.",
                    "errors": [
                        {
                            "code": "PARAM_004",
                            "message": "responsable_inc es obligatorio.",
                            "field": "responsable_inc",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        responsable = body.get("responsable_inc")
        if not isinstance(responsable, bool):
            return Response(
                {
                    "message": "responsable_inc debe ser booleano.",
                    "errors": [
                        {
                            "code": "PARAM_005",
                            "message": "Use true o false.",
                            "field": "responsable_inc",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        tarifa_id = body.get("tarifa_inc_id")
        if tarifa_id is not None:
            try:
                tarifa_id = int(tarifa_id)
            except (TypeError, ValueError):
                return Response(
                    {
                        "message": "tarifa_inc_id inválido.",
                        "errors": [
                            {
                                "code": "PARAM_006",
                                "message": "Debe ser un entero.",
                                "field": "tarifa_inc_id",
                            }
                        ],
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        data = ParametrizacionInicialService.actualizar_responsable_inc(
            request.user,
            request,
            responsable_inc=responsable,
            tarifa_inc_id=tarifa_id,
        )
        return Response(
            {"message": "Responsabilidad de INC configurada.", "data": data},
            status=status.HTTP_200_OK,
        )


class ParametrizacionFacturacionElectronicaView(APIView):
    """
    Paso 4 — Facturación electrónica.

    GET  → estado actual (config + tipos FV/FC/NC)
    PATCH → { "maneja_facturacion_electronica": true|false }
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        data = ParametrizacionInicialService.obtener_facturacion_electronica(
            request.user, request
        )
        return Response({"data": data}, status=status.HTTP_200_OK)

    def patch(self, request):
        body = request.data or {}
        if "maneja_facturacion_electronica" not in body:
            return Response(
                {
                    "message": "Falta el campo maneja_facturacion_electronica.",
                    "errors": [
                        {
                            "code": "PARAM_007",
                            "message": "maneja_facturacion_electronica es obligatorio.",
                            "field": "maneja_facturacion_electronica",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        maneja = body.get("maneja_facturacion_electronica")
        if not isinstance(maneja, bool):
            return Response(
                {
                    "message": "maneja_facturacion_electronica debe ser booleano.",
                    "errors": [
                        {
                            "code": "PARAM_008",
                            "message": "Use true o false.",
                            "field": "maneja_facturacion_electronica",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = ParametrizacionInicialService.actualizar_facturacion_electronica(
            request.user,
            request,
            maneja_facturacion_electronica=maneja,
        )
        return Response(
            {"message": "Facturación electrónica configurada.", "data": data},
            status=status.HTTP_200_OK,
        )


class ParametrizacionManejoInventarioView(APIView):
    """
    Paso 5 — Manejo de inventario / existencias.

    GET  → existencias + tipo de contabilización por defecto
    PATCH → maneja_existencias, clasificacion_tipo_inventario o
            tipo_inventario_default_id (al menos un campo)
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        data = ParametrizacionInicialService.obtener_manejo_inventario(
            request.user, request
        )
        return Response({"data": data}, status=status.HTTP_200_OK)

    def patch(self, request):
        body = request.data or {}
        campos_tipo = (
            "maneja_existencias",
            "clasificacion_tipo_inventario",
            "tipo_inventario_default_id",
        )
        if not any(k in body for k in campos_tipo):
            return Response(
                {
                    "message": "Debe enviar al menos un campo de inventario.",
                    "errors": [
                        {
                            "code": "PARAM_009",
                            "message": "Campo de inventario requerido.",
                            "field": None,
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        maneja = None
        if "maneja_existencias" in body:
            maneja = body.get("maneja_existencias")
            if not isinstance(maneja, bool):
                return Response(
                    {
                        "message": "maneja_existencias debe ser booleano.",
                        "errors": [
                            {
                                "code": "PARAM_010",
                                "message": "Use true o false.",
                                "field": "maneja_existencias",
                            }
                        ],
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        clasificacion = None
        if "clasificacion_tipo_inventario" in body:
            raw = body.get("clasificacion_tipo_inventario")
            try:
                clasificacion = int(raw)
            except (TypeError, ValueError):
                return Response(
                    {
                        "message": "clasificacion_tipo_inventario debe ser 1 o 2.",
                        "errors": [
                            {
                                "code": "PARAM_017",
                                "message": "Use 1 (Mercancía) o 2 (Servicio).",
                                "field": "clasificacion_tipo_inventario",
                            }
                        ],
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if clasificacion not in (1, 2):
                return Response(
                    {
                        "message": "clasificacion_tipo_inventario debe ser 1 o 2.",
                        "errors": [
                            {
                                "code": "PARAM_017",
                                "message": "Use 1 (Mercancía) o 2 (Servicio).",
                                "field": "clasificacion_tipo_inventario",
                            }
                        ],
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        tipo_id_kw = _CONFIG_UNSET
        if "tipo_inventario_default_id" in body:
            raw_tipo = body.get("tipo_inventario_default_id")
            if raw_tipo in (None, ""):
                tipo_id_kw = None
            else:
                try:
                    tipo_id_kw = int(raw_tipo)
                except (TypeError, ValueError):
                    return Response(
                        {
                            "message": "tipo_inventario_default_id no es válido.",
                            "errors": [
                                {
                                    "code": "PARAM_018",
                                    "message": "Use un identificador numérico.",
                                    "field": "tipo_inventario_default_id",
                                }
                            ],
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )

        data = ParametrizacionInicialService.actualizar_manejo_inventario(
            request.user,
            request,
            maneja_existencias=maneja,
            clasificacion_tipo_inventario=clasificacion,
            tipo_inventario_default_id=tipo_id_kw,
        )
        return Response(
            {"message": "Manejo de inventario configurado.", "data": data},
            status=status.HTTP_200_OK,
        )


class ParametrizacionManejoPropinaView(APIView):
    """
    Paso — ¿Manejas propina?

    GET  → estado de empresa_maneja_propina + tipos FV afectados
    PATCH → { "maneja_propina": true|false }
            Actualiza la config y cab_req_propina en tipos Factura Venta
            (Sí → 2 opcional, No → 0).
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        data = ParametrizacionInicialService.obtener_manejo_propina(
            request.user, request
        )
        return Response({"data": data}, status=status.HTTP_200_OK)

    def patch(self, request):
        body = request.data or {}
        if "maneja_propina" not in body:
            return Response(
                {
                    "message": "Falta el campo maneja_propina.",
                    "errors": [
                        {
                            "code": "PARAM_011",
                            "message": "maneja_propina es obligatorio.",
                            "field": "maneja_propina",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        maneja = body.get("maneja_propina")
        if not isinstance(maneja, bool):
            return Response(
                {
                    "message": "maneja_propina debe ser booleano.",
                    "errors": [
                        {
                            "code": "PARAM_012",
                            "message": "Use true o false.",
                            "field": "maneja_propina",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = ParametrizacionInicialService.actualizar_manejo_propina(
            request.user,
            request,
            maneja_propina=maneja,
        )
        return Response(
            {"message": "Manejo de propina configurado.", "data": data},
            status=status.HTTP_200_OK,
        )


class ParametrizacionManejoBolsaView(APIView):
    """
    Paso — ¿Manejas bolsa?

    GET  → estado de empresa_maneja_bolsa + tipos FV afectados
    PATCH → { "maneja_bolsa": true|false }
            Actualiza la config y cab_req_inc_bolsa en tipos Factura Venta
            (Sí → 2 opcional, No → 0).
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        data = ParametrizacionInicialService.obtener_manejo_bolsa(request.user, request)
        return Response({"data": data}, status=status.HTTP_200_OK)

    def patch(self, request):
        body = request.data or {}
        if "maneja_bolsa" not in body:
            return Response(
                {
                    "message": "Falta el campo maneja_bolsa.",
                    "errors": [
                        {
                            "code": "PARAM_013",
                            "message": "maneja_bolsa es obligatorio.",
                            "field": "maneja_bolsa",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        maneja = body.get("maneja_bolsa")
        if not isinstance(maneja, bool):
            return Response(
                {
                    "message": "maneja_bolsa debe ser booleano.",
                    "errors": [
                        {
                            "code": "PARAM_014",
                            "message": "Use true o false.",
                            "field": "maneja_bolsa",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = ParametrizacionInicialService.actualizar_manejo_bolsa(
            request.user,
            request,
            maneja_bolsa=maneja,
        )
        return Response(
            {"message": "Manejo de bolsa configurado.", "data": data},
            status=status.HTTP_200_OK,
        )


class ParametrizacionManejoDomicilioView(APIView):
    """
    Paso — ¿Manejas domicilio?

    GET  → estado de empresa_maneja_domicilio + tipos FV afectados
    PATCH → { "maneja_domicilio": true|false }
            Actualiza la config y cab_req_domicilio en tipos Factura Venta
            (Sí → 2 opcional, No → 0).
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        data = ParametrizacionInicialService.obtener_manejo_domicilio(
            request.user, request
        )
        return Response({"data": data}, status=status.HTTP_200_OK)

    def patch(self, request):
        body = request.data or {}
        if "maneja_domicilio" not in body:
            return Response(
                {
                    "message": "Falta el campo maneja_domicilio.",
                    "errors": [
                        {
                            "code": "PARAM_015",
                            "message": "maneja_domicilio es obligatorio.",
                            "field": "maneja_domicilio",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        maneja = body.get("maneja_domicilio")
        if not isinstance(maneja, bool):
            return Response(
                {
                    "message": "maneja_domicilio debe ser booleano.",
                    "errors": [
                        {
                            "code": "PARAM_016",
                            "message": "Use true o false.",
                            "field": "maneja_domicilio",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = ParametrizacionInicialService.actualizar_manejo_domicilio(
            request.user,
            request,
            maneja_domicilio=maneja,
        )
        return Response(
            {"message": "Manejo de domicilio configurado.", "data": data},
            status=status.HTTP_200_OK,
        )


class ParametrizacionProcesoDiarioView(APIView):
    """
    Proceso diario (caja) y modo retail/restaurante.

    GET  → flags actuales
    PATCH → { "maneja_caja_diaria": bool, "negocio_restaurante": bool opcional }
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        data = ParametrizacionInicialService.obtener_proceso_diario(
            request.user, request
        )
        return Response({"data": data}, status=status.HTTP_200_OK)

    def patch(self, request):
        from ewoa.pos.errors.errores_proceso_diario_config import (
            ProcesoDiarioConfigConflictError,
            ProcesoDiarioConfigPermissionError,
        )

        body = request.data or {}
        if "maneja_caja_diaria" not in body:
            return Response(
                {
                    "message": "Falta el campo maneja_caja_diaria.",
                    "errors": [
                        {
                            "code": "PARAM_020",
                            "message": "maneja_caja_diaria es obligatorio.",
                            "field": "maneja_caja_diaria",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        maneja = body.get("maneja_caja_diaria")
        if not isinstance(maneja, bool):
            return Response(
                {
                    "message": "maneja_caja_diaria debe ser booleano.",
                    "errors": [
                        {
                            "code": "PARAM_021",
                            "message": "Use true o false.",
                            "field": "maneja_caja_diaria",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        negocio = body.get("negocio_restaurante")
        if negocio is not None and not isinstance(negocio, bool):
            return Response(
                {
                    "message": "negocio_restaurante debe ser booleano.",
                    "errors": [
                        {
                            "code": "PARAM_022",
                            "message": "Use true o false.",
                            "field": "negocio_restaurante",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            data = ParametrizacionInicialService.actualizar_proceso_diario(
                request.user,
                request,
                maneja_caja_diaria=maneja,
                negocio_restaurante=negocio,
            )
        except ProcesoDiarioConfigPermissionError as exc:
            return Response(exc.detail, status=exc.status_code)
        except ProcesoDiarioConfigConflictError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(
            {"message": "Proceso diario configurado.", "data": data},
            status=status.HTTP_200_OK,
        )


class ParametrizacionTarifasProductoPorDefectoView(APIView):
    """
    Valores por defecto para Adicionar Producto (IVA, INC, maneja existencias).

    GET → tarifas preseteadas + maneja_existencias_default.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        data = ParametrizacionInicialService.obtener_tarifas_producto_por_defecto(
            request.user, request
        )
        return Response({"data": data}, status=status.HTTP_200_OK)


class ParametrizacionPlazoCreditoView(APIView):
    """Plazo de crédito que usan el wizard y el agente. Una sola regla."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        del request
        plazo = FormaPagoService.plazo_credito_parametrizacion()
        return Response({"data": plazo}, status=status.HTTP_200_OK)
