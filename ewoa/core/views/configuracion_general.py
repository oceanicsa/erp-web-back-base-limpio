from typing import Any

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import DataError, IntegrityError, connections, transaction
from django.utils.translation import gettext as _
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from ewoa.audit.utils import create_log_manual
from ewoa.core.errors.errores_configuracion_general import (
    ConfiguracionGeneralIntegerOutOfRangeError,
    ConfiguracionGeneralValidationError,
)
from ewoa.core.errors.errores_parametrizacion_inicial import (
    ParametrizacionTarifaIvaRegimenError,
)
from ewoa.core.models.configuracion_general import (
    CONFIG_NOTA_FACTURACION,
    CONFIG_NOTA_FACTURACION_ENCABEZADO,
    CONFIG_NOTA_FACTURACION_PIE,
    ConfiguracionGeneral,
)
from ewoa.core.serializers.configuracion_general import (
    ConfiguracionGeneralSerializer,
    DenominacionesEfectivoSerializer,
)
from ewoa.core.utils.s3_logo_empresa import (
    delete_logo_empresa_from_s3,
    get_logo_empresa_presigned_url,
    is_s3_logo_empresa_key,
    upload_logo_empresa_file_to_s3,
)
from ewoa.utils.permissions import get_dynamic_permissions

# Tamaño máximo del archivo de logo (multipart); evita cargas excesivas.
LOGO_EMPRESA_MAX_BYTES = 8 * 1024 * 1024

_MSG_VERIFIQUE_DATOS = (
    "Verifique los datos proporcionados y corrija los errores indicados"
)

_SQL_RESYNC_CONFIG_PK = """
SELECT setval(
    pg_get_serial_sequence('configuracion', 'id'),
    COALESCE((SELECT MAX(id) FROM configuracion), 1),
    true
)
"""


def resincronizar_secuencia_configuracion_general(using: str | None = None) -> None:
    """Sincroniza la secuencia PK de `configuracion` con el id máximo actual.

    Debe ejecutarse en la BD de la empresa (no en default/admin).
    """
    db_alias = using
    if not db_alias:
        from ewoa.core.middleware import get_current_db_name

        db_alias = get_current_db_name()
    if not db_alias or db_alias == "default":
        return

    with connections[db_alias].cursor() as cursor:
        cursor.execute(_SQL_RESYNC_CONFIG_PK)


def _company_db_alias_for_request(request) -> str | None:
    """
    Alias de la BD tenant (empresa_N) para operaciones de configuración.
    """
    from ewoa.core.middleware import get_current_db_name, get_current_empresa
    from ewoa.core.models.suscriptor import SuscriptorEmpresa
    from ewoa.core.routers import ensure_company_database

    empresa = get_current_empresa()
    if not empresa and getattr(request.user, "is_authenticated", False):
        eid = getattr(request.user, "empresa_id", None)
        if eid:
            empresa = SuscriptorEmpresa.objects.using("default").filter(pk=eid).first()
    if empresa:
        return ensure_company_database(empresa) or get_current_db_name()
    return get_current_db_name()


def formatear_nombre_configuracion(nombre_tecnico: str) -> str:
    """Convierte un nombre técnico de configuración a un nombre más amigable para el
    usuario.

    Ejemplos:
    - password_longitud_minima -> "Longitud mínima de contraseña"
    - consecutivo_codigo_materia_prima -> "Consecutivo código materia prima"
    """
    # Diccionario de traducciones conocidas
    traducciones = {
        "password_longitud_minima": "Longitud mínima de contraseña",
        "password_longitud_maxima": "Longitud máxima de contraseña",
        "consecutivo_codigo_materia_prima": "Consecutivo código materia prima",
        "ean_pais": "EAN País",
        "ean_empresa": "EAN Empresa",
        "consecutivo_ean": "Consecutivo EAN",
        "bd_host_suscriptores": "Host base de datos suscriptores",
        "bd_port_suscriptores": "Puerto base de datos suscriptores",
        "logo_empresa": "Logo de la empresa",
        "nota_facturacion": "Nota del usuario en factura",
        "nota_facturacion_encabezado": "Notas de impresión en factura encabezado",
        "nota_facturacion_pie": "Notas de impresión en factura pie",
        "printnode_api_key": "API Key de PrintNode",
    }

    # Si existe traducción, usarla
    if nombre_tecnico in traducciones:
        return traducciones[nombre_tecnico]

    # Si no, convertir snake_case a título legible
    # Reemplazar guiones bajos con espacios y capitalizar cada palabra
    nombre_formateado = nombre_tecnico.replace("_", " ").title()
    return nombre_formateado


def _aplicar_flags_fep_tras_config_proceso_diario(
    configuraciones: list[Any],
    db_alias: str,
) -> None:
    """
    Ajusta FEP en accesos rápidos si cambió proceso diario o modo restaurante.
    """
    from ewoa.inventory.services.tipo_documento_restaurante_flags_service import (
        aplicar_fep_accesos_rapidos_segun_modo_operacion,
    )
    from ewoa.pos.constants import (
        CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
        CONFIG_USA_PROCESO_DIARIO,
    )
    from ewoa.pos.services.proceso_diario_operacion_service import (
        ProcesoDiarioOperacionService,
    )

    tipos_en_lote = {
        str(c.get("configuracion") or "")
        for c in configuraciones
        if isinstance(c, dict)
    }
    afecta_modo = {
        CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
        CONFIG_USA_PROCESO_DIARIO,
    }.intersection(tipos_en_lote)
    if not afecta_modo:
        return
    aplicar_fep_accesos_rapidos_segun_modo_operacion(
        db_alias,
        tipo_operacion=ProcesoDiarioOperacionService.tipo_operacion(
            using_db=db_alias,
        ),
    )


class ConfiguracionGeneralViewSet(
    viewsets.ModelViewSet,
):  # pylint: disable=too-many-ancestors
    """
    Viewset para el modelo ConfiguracionGeneral.
    """

    serializer_class = ConfiguracionGeneralSerializer
    queryset = ConfiguracionGeneral.objects.all()
    pagination_class = None
    parser_classes = (MultiPartParser, FormParser, JSONParser)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(
                ["core.change_configuraciongeneral"], methods=["POST"]
            )
        ],
        url_path="actualizar-configuracion-general",
    )
    # pylint: disable=too-many-locals,too-many-branches
    # pylint: disable=too-many-return-statements,too-many-statements
    def actualizar_configuracion_general(self, request):
        """Método para actualizar o crear configuraciones generales.

        Acepta un array de configuraciones. Para cada configuración:
        - Si existe, la actualiza
        - Si no existe, la crea

        Tipos de configuración:
        - tipo 0: valor_numero (requiere campo 'valor_numero')
        - tipo 1: valor_texto (requiere campo 'valor_texto', opcional si no se envía)
        - tipo 2: valor_booleano (requiere campo 'valor_booleano')
        """
        configuraciones = request.data.get("configuraciones", [])

        if not configuraciones:
            return Response(
                {"error": "No se proporcionaron configuraciones"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        errores = []
        configuraciones_procesadas = []

        db_alias = _company_db_alias_for_request(request)
        if not db_alias:
            return Response(
                {
                    "message": (
                        "No se pudo conectar con la base de datos de la empresa"
                    ),
                    "errors": [
                        {
                            "code": "CONFIG_DB",
                            "message": (
                                "La sesión no tiene una empresa con base de "
                                "datos disponible."
                            ),
                            "solution": (
                                "Cierre sesión e ingrese de nuevo, o contacte "
                                "al administrador."
                            ),
                            "field": None,
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            from ewoa.pos.errors.errores_proceso_diario_config import (
                ProcesoDiarioConfigConflictError,
                ProcesoDiarioConfigPermissionError,
            )
            from ewoa.pos.services.proceso_diario_config_service import (
                ProcesoDiarioConfigService,
            )

            try:
                ProcesoDiarioConfigService.validar_actualizacion_lote(
                    configuraciones,
                    db_alias=db_alias,
                    user=request.user,
                )
            except ProcesoDiarioConfigPermissionError as exc:
                return Response(exc.detail, status=exc.status_code)
            except ProcesoDiarioConfigConflictError as exc:
                return Response(exc.detail, status=exc.status_code)

            with transaction.atomic(using=db_alias):
                for idx, configuracion in enumerate(configuraciones):
                    # Validar que tenga el campo 'configuracion'
                    if "configuracion" not in configuracion:
                        sin_campo_cfg = (
                            "La configuración en la posición "
                            f"{idx + 1} no tiene el campo 'configuracion'"
                        )
                        errores.append(
                            {
                                "configuracion": None,
                                "nombre_amigable": f"Configuración en índice {idx}",
                                "mensaje": sin_campo_cfg,
                            }
                        )
                        continue

                    # Validar que tenga el campo 'tipo'
                    if "tipo" not in configuracion:
                        nombre_temp = formatear_nombre_configuracion(
                            configuracion.get("configuracion", "desconocida")
                        )
                        errores.append(
                            {
                                "configuracion": configuracion.get("configuracion"),
                                "nombre_amigable": nombre_temp,
                                "mensaje": (
                                    f"La configuración '{nombre_temp}' no tiene "
                                    "el campo 'tipo'"
                                ),
                            }
                        )
                        continue

                    tipo = configuracion["tipo"]
                    nombre_config = configuracion["configuracion"]
                    nombre_config_amigable = formatear_nombre_configuracion(
                        nombre_config
                    )

                    # Preparar defaults según el tipo
                    defaults = {}

                    if tipo == 0:
                        # Tipo numérico
                        if "valor_numero" not in configuracion:
                            errores.append(
                                {
                                    "configuracion": nombre_config,
                                    "nombre_amigable": nombre_config_amigable,
                                    "mensaje": (
                                        f"La configuración '{nombre_config_amigable}' "
                                        "requiere un valor numérico"
                                    ),
                                }
                            )
                            continue

                        # Validar y convertir el valor numérico
                        valor_numero = configuracion["valor_numero"]
                        if valor_numero is not None:
                            # Convertir a entero si viene como string
                            try:
                                if isinstance(valor_numero, str):
                                    # Intentar convertir string a int
                                    valor_numero = int(valor_numero)
                                elif not isinstance(valor_numero, (int, float)):
                                    errores.append(
                                        {
                                            "configuracion": nombre_config,
                                            "nombre_amigable": nombre_config_amigable,
                                            "mensaje": (
                                                f"El valor para "
                                                f"'{nombre_config_amigable}' debe ser "
                                                "un número válido"
                                            ),
                                        }
                                    )
                                    continue
                                else:
                                    # Si es float, convertir a int
                                    valor_numero = int(valor_numero)
                            except (ValueError, TypeError):
                                errores.append(
                                    {
                                        "configuracion": nombre_config,
                                        "nombre_amigable": nombre_config_amigable,
                                        "mensaje": (
                                            f"El valor para '{nombre_config_amigable}' "
                                            "debe ser un número válido"
                                        ),
                                    }
                                )
                                continue

                            # Validar rango del valor numérico antes de guardar
                            from ewoa.core.serializers.configuracion_general import (
                                INTEGER_MAX,
                                INTEGER_MIN,
                            )

                            if valor_numero < INTEGER_MIN or valor_numero > INTEGER_MAX:
                                msg_rango = (
                                    f"El número ingresado para "
                                    f"'{nombre_config_amigable}' es demasiado "
                                    "grande. Por favor, ingrese un valor más "
                                    "pequeño (máximo aproximadamente 2 mil "
                                    "millones)"
                                )
                                errores.append(
                                    {
                                        "configuracion": nombre_config,
                                        "nombre_amigable": nombre_config_amigable,
                                        "mensaje": msg_rango,
                                    }
                                )
                                continue

                        defaults = {
                            "valor_numero": valor_numero,
                            "valor_texto": None,
                            "valor_booleano": None,
                        }
                        # Si la empresa cambia la propina de facturación a mano,
                        # marcar origen tenant para que el sync del admin no la pise.
                        if nombre_config in (
                            "factura_propina_porcentaje",
                            "pos_propina_porcentaje",
                        ):
                            defaults["valor_texto"] = "tenant_custom"
                    elif tipo == 1:
                        # Tipo texto
                        # Si no se envía valor_texto, se puede dejar como None o vacío
                        valor_texto = configuracion.get("valor_texto", None)
                        if nombre_config in (
                            CONFIG_NOTA_FACTURACION,
                            CONFIG_NOTA_FACTURACION_ENCABEZADO,
                            CONFIG_NOTA_FACTURACION_PIE,
                        ):
                            valor_texto = (
                                None
                                if valor_texto is None
                                else str(valor_texto).strip() or None
                            )
                            error_nota = ConfiguracionGeneral.validar_nota_facturacion(
                                valor_texto or ""
                            )
                            if error_nota:
                                errores.append(
                                    {
                                        "configuracion": nombre_config,
                                        "nombre_amigable": nombre_config_amigable,
                                        "mensaje": error_nota,
                                    }
                                )
                                continue
                        defaults = {
                            "valor_texto": valor_texto,
                            "valor_numero": None,
                            "valor_booleano": None,
                        }
                    elif tipo == 2:
                        # Tipo booleano
                        if "valor_booleano" not in configuracion:
                            errores.append(
                                {
                                    "configuracion": nombre_config,
                                    "nombre_amigable": nombre_config_amigable,
                                    "mensaje": (
                                        f"La configuración "
                                        f"'{nombre_config_amigable}' requiere un "
                                        "valor booleano"
                                    ),
                                }
                            )
                            continue
                        defaults = {
                            "valor_booleano": configuracion["valor_booleano"],
                            "valor_texto": None,
                            "valor_numero": None,
                        }
                    else:
                        msg_tipo_invalido = (
                            f"El tipo de configuración para "
                            f"'{nombre_config_amigable}' es inválido. Debe ser "
                            "0 (número), 1 (texto) o 2 (booleano)"
                        )
                        errores.append(
                            {
                                "configuracion": nombre_config,
                                "nombre_amigable": nombre_config_amigable,
                                "mensaje": msg_tipo_invalido,
                            }
                        )
                        continue

                    if (
                        nombre_config == "producto_default_tipo_inventario"
                        and defaults.get("valor_numero") is not None
                    ):
                        from ewoa.inventory.models.tipo_inventario import (
                            TipoDeInventario,
                        )

                        tipo_id = int(defaults["valor_numero"])
                        if not TipoDeInventario.objects.filter(
                            pk=tipo_id, activo=True
                        ).exists():
                            errores.append(
                                {
                                    "configuracion": nombre_config,
                                    "nombre_amigable": nombre_config_amigable,
                                    "mensaje": str(
                                        _(
                                            "El tipo de contabilización no existe "
                                            "o está inactivo."
                                        )
                                    ),
                                }
                            )
                            continue

                    if (
                        nombre_config == "producto_default_tarifa_iva"
                        and defaults.get("valor_numero") is not None
                    ):
                        from ewoa.inventory.models.tasa_impuestos import DianTarifaIva
                        from ewoa.inventory.services.tarifa_iva_regimen import (
                            empresa_es_responsable_de_iva,
                            validar_tarifa_iva_para_regimen,
                        )

                        responsable = empresa_es_responsable_de_iva(using=db_alias)
                        tarifa_id = int(defaults["valor_numero"])
                        tarifa_obj = DianTarifaIva.objects.filter(
                            pk=tarifa_id, activo=True
                        ).first()
                        if tarifa_obj is None:
                            errores.append(
                                {
                                    "configuracion": nombre_config,
                                    "nombre_amigable": nombre_config_amigable,
                                    "mensaje": str(_("La tarifa de IVA no existe.")),
                                }
                            )
                            continue
                        try:
                            validar_tarifa_iva_para_regimen(
                                tarifa_obj, responsable_iva=responsable
                            )
                        except ParametrizacionTarifaIvaRegimenError as exc:
                            detail = getattr(exc, "detail", {}) or {}
                            err_list = detail.get("errors") or []
                            mensaje = detail.get("message") or str(exc)
                            if err_list and isinstance(err_list[0], dict):
                                sol = err_list[0].get("solution") or ""
                                if sol:
                                    mensaje = f"{mensaje}. {sol}"
                            errores.append(
                                {
                                    "configuracion": nombre_config,
                                    "nombre_amigable": nombre_config_amigable,
                                    "mensaje": mensaje,
                                }
                            )
                            continue

                    if (
                        nombre_config == "pos_qr_pedidos_habilitados"
                        and defaults.get("valor_booleano") is True
                    ):
                        from ewoa.pos_qr.constants import (
                            CONFIG_POS_QR_PEDIDOS_HABILITADOS,
                        )
                        from ewoa.pos_qr.errors.errores_qr_order import (
                            QrOrderConfigError,
                        )
                        from ewoa.pos_qr.services.qr_settings import (
                            CONFIG_POS_TIPO_DOCUMENTO,
                            esta_activando_config_booleana,
                            validar_activacion_pedidos_qr,
                            valor_numerico_config_en_lote,
                        )

                        activando_pedidos_qr = esta_activando_config_booleana(
                            CONFIG_POS_QR_PEDIDOS_HABILITADOS,
                            True,
                            default_si_ausente=True,
                            db_alias=db_alias,
                        )
                        if activando_pedidos_qr:
                            tipo_doc_en_lote = valor_numerico_config_en_lote(
                                configuraciones, CONFIG_POS_TIPO_DOCUMENTO
                            )
                            try:
                                validar_activacion_pedidos_qr(
                                    tipo_documento_general=tipo_doc_en_lote
                                )
                            except QrOrderConfigError as exc:
                                detail = getattr(exc, "detail", {}) or {}
                                err_list = detail.get("errors") or []
                                solution = (
                                    err_list[0].get("solution", "")
                                    if err_list and isinstance(err_list[0], dict)
                                    else ""
                                )
                                mensaje = detail.get("message") or str(exc)
                                if solution:
                                    mensaje = f"{mensaje}. {solution}"
                                errores.append(
                                    {
                                        "configuracion": nombre_config,
                                        "nombre_amigable": nombre_config_amigable,
                                        "mensaje": mensaje,
                                    }
                                )
                                continue

                    if (
                        nombre_config == "pos_qr_pago_obligatorio"
                        and defaults.get("valor_booleano") is True
                    ):
                        from ewoa.pos_qr.constants import (
                            CONFIG_POS_QR_PAGO_OBLIGATORIO,
                            CONFIG_POS_QR_PEDIDOS_HABILITADOS,
                        )
                        from ewoa.pos_qr.errors.errores_pasarela_wompi import (
                            PasarelaWompiError,
                        )
                        from ewoa.pos_qr.errors.errores_qr_order import (
                            QrOrderConfigError,
                        )
                        from ewoa.pos_qr.services.qr_settings import (
                            CONFIG_POS_TIPO_DOCUMENTO,
                            esta_activando_config_booleana,
                            validar_activacion_pago_obligatorio_qr,
                            valor_booleano_config_en_lote,
                            valor_numerico_config_en_lote,
                        )

                        activando_pago_obligatorio = esta_activando_config_booleana(
                            CONFIG_POS_QR_PAGO_OBLIGATORIO,
                            True,
                            default_si_ausente=False,
                            db_alias=db_alias,
                        )
                        if activando_pago_obligatorio:
                            pedidos_en_lote = valor_booleano_config_en_lote(
                                configuraciones, CONFIG_POS_QR_PEDIDOS_HABILITADOS
                            )
                            tipo_doc_en_lote = valor_numerico_config_en_lote(
                                configuraciones, CONFIG_POS_TIPO_DOCUMENTO
                            )
                            try:
                                validar_activacion_pago_obligatorio_qr(
                                    pedidos_habilitados=pedidos_en_lote,
                                    tipo_documento_general=tipo_doc_en_lote,
                                )
                            except (PasarelaWompiError, QrOrderConfigError) as exc:
                                detail = getattr(exc, "detail", {}) or {}
                                err_list = detail.get("errors") or []
                                solution = (
                                    err_list[0].get("solution", "")
                                    if err_list and isinstance(err_list[0], dict)
                                    else ""
                                )
                                mensaje = detail.get("message") or str(exc)
                                if solution:
                                    mensaje = f"{mensaje}. {solution}"
                                errores.append(
                                    {
                                        "configuracion": nombre_config,
                                        "nombre_amigable": nombre_config_amigable,
                                        "mensaje": mensaje,
                                    }
                                )
                                continue

                    # Actualizar o crear la configuración (savepoint por fila)
                    try:
                        with transaction.atomic(using=db_alias):
                            config_obj, created = ConfiguracionGeneral.objects.using(
                                db_alias
                            ).update_or_create(
                                configuracion=nombre_config,
                                defaults=defaults,
                            )
                    except IntegrityError as exc:
                        # Caso típico en entornos con datos migrados/cargados
                        # manualmente: la secuencia de ID quedó detrás del MAX(id),
                        # causando duplicate key.
                        dup_key = "duplicate key value violates unique constraint"
                        if dup_key not in str(exc):
                            raise
                        resincronizar_secuencia_configuracion_general(using=db_alias)
                        with transaction.atomic(using=db_alias):
                            config_obj, created = ConfiguracionGeneral.objects.using(
                                db_alias
                            ).update_or_create(
                                configuracion=nombre_config,
                                defaults=defaults,
                            )

                    configuraciones_procesadas.append(
                        {
                            "configuracion": nombre_config,
                            "accion": "creada" if created else "actualizada",
                            "id": config_obj.id,
                        }
                    )

                    if nombre_config == "empresa_impuesto_incluido_en_precio":
                        from ewoa.core.services.parametrizacion_inicial_service import (
                            sincronizar_producto_default_tarifa_iva_por_regimen,
                        )

                        responsable = bool(defaults.get("valor_booleano"))
                        sincronizar_producto_default_tarifa_iva_por_regimen(
                            db_alias,
                            responsable_iva=responsable,
                        )

                # Si hay errores, retornarlos en formato estándar
                if errores:
                    # Convertir errores a formato estándar
                    errors_list = []
                    for error_data in errores:
                        # Si el error ya es un diccionario (nuevo formato)
                        if isinstance(error_data, dict):
                            mensaje = error_data.get("mensaje", "Error de validación")

                            # Determinar el campo según el tipo de error
                            field = "valor_numero"
                            if "booleano" in mensaje.lower():
                                field = "valor_booleano"
                            elif (
                                "tipo inválido" in mensaje.lower()
                                or "tipo" in mensaje.lower()
                            ):
                                field = "tipo"
                            elif (
                                "configuracion" in mensaje.lower()
                                and "falta" in mensaje.lower()
                            ):
                                field = "configuracion"

                            errors_list.append(
                                {
                                    "code": "CONFIG_002",
                                    "message": mensaje,
                                    "solution": _MSG_VERIFIQUE_DATOS,
                                    "field": field,
                                }
                            )
                        else:
                            # Si es un string (formato antiguo, mantener compatibilidad)
                            field = "valor_numero"
                            if "tipo 0 requiere" in error_data:
                                field = "valor_numero"
                            elif "tipo 2 requiere" in error_data:
                                field = "valor_booleano"
                            elif "tipo inválido" in error_data:
                                field = "tipo"
                            elif "falta el campo" in error_data:
                                if "configuracion" in error_data:
                                    field = "configuracion"
                                elif "tipo" in error_data:
                                    field = "tipo"

                            errors_list.append(
                                {
                                    "code": "CONFIG_002",
                                    "message": error_data,
                                    "solution": _MSG_VERIFIQUE_DATOS,
                                    "field": field,
                                }
                            )

                    return Response(
                        {
                            "message": "Errores de validación en las configuraciones",
                            "errors": errors_list,
                            "configuraciones_procesadas": configuraciones_procesadas,
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )

            _aplicar_flags_fep_tras_config_proceso_diario(
                configuraciones,
                db_alias,
            )
        except DataError as e:
            # Capturar errores de base de datos, especialmente "integer out of range"
            error_message = str(e)
            if "integer out of range" in error_message.lower():
                # Intentar extraer el nombre de la configuración del error si es posible
                config_name = "desconocida"
                if configuraciones_procesadas:
                    config_name = configuraciones_procesadas[-1].get(
                        "configuracion", "desconocida"
                    )

                error_detail = ConfiguracionGeneralIntegerOutOfRangeError(
                    configuracion=config_name
                )
                return Response(
                    error_detail.detail,
                    status=error_detail.status_code,
                )
            # Otro error de base de datos
            return Response(
                {
                    "message": "Error de base de datos",
                    "errors": [
                        {
                            "code": "CONFIG_003",
                            "message": error_message,
                            "solution": "Verifique los datos proporcionados",
                            "field": None,
                        }
                    ],
                    "configuraciones_procesadas": configuraciones_procesadas,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        except ConfiguracionGeneralIntegerOutOfRangeError as e:
            # Error de rango capturado por el serializer
            return Response(
                e.detail,
                status=e.status_code,
            )
        except ConfiguracionGeneralValidationError as e:
            # Error de validación personalizado
            return Response(
                e.detail,
                status=e.status_code,
            )
        except Exception as e:  # pylint: disable=broad-exception-caught
            # Error genérico
            return Response(
                {
                    "message": "Error al procesar la solicitud",
                    "errors": [
                        {
                            "code": "CONFIG_000",
                            "message": str(e),
                            "solution": "Verifique los datos proporcionados",
                            "field": None,
                        }
                    ],
                    "configuraciones_procesadas": configuraciones_procesadas,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            create_log_manual(
                request,
                "ACTUALIZAR_CONFIGURACION_GENERAL",
                configuraciones=configuraciones,
            )
        except Exception:  # pylint: disable=broad-exception-caught
            pass

        return Response(
            {
                "message": "Configuraciones procesadas exitosamente",
                "total": len(configuraciones_procesadas),
                "configuraciones": configuraciones_procesadas,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(
                ["core.change_configuraciongeneral"], methods=["POST"]
            )
        ],
        url_path="actualizar-imagen-empresa",
    )
    def actualizar_imagen_empresa(self, request):
        """Actualiza el logo de la empresa.

        - Si hay bucket S3 configurado: sube a S3 y guarda la **key** en
          ``valor_texto``.
        - Si no: guarda en ``MEDIA`` y almacena la URL relativa (comportamiento
          anterior).
        """
        imagen = request.FILES.get("imagen")

        if not imagen:
            return Response(
                {"error": "No se envió ninguna imagen"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if getattr(imagen, "size", 0) > LOGO_EMPRESA_MAX_BYTES:
            mb_max = LOGO_EMPRESA_MAX_BYTES // (1024 * 1024)
            return Response(
                {
                    "error": (
                        f"La imagen supera el tamaño máximo permitido ({mb_max} MB)."
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        logo_key_cfg = ConfiguracionGeneral.logo_empresa_s3_key()
        prev = ConfiguracionGeneral.objects.filter(configuracion=logo_key_cfg).first()
        prev_valor = (prev.valor_texto or "").strip() if prev else ""

        nuevo_valor_texto: str
        url_respuesta: str

        if getattr(settings, "AWS_STORAGE_BUCKET_NAME", None):
            if prev_valor and is_s3_logo_empresa_key(prev_valor):
                delete_logo_empresa_from_s3(prev_valor)
            s3_key = upload_logo_empresa_file_to_s3(request.user, imagen)
            if not s3_key:
                return Response(
                    {
                        "error": (
                            "No fue posible subir el logo a S3. Verifique "
                            "credenciales y que el usuario tenga empresa "
                            "asignada."
                        ),
                    },
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR,
                )
            nuevo_valor_texto = s3_key
            url_respuesta = get_logo_empresa_presigned_url(s3_key) or ""
        else:
            # Legacy: almacenamiento local
            nombre_archivo = f"configuracion/logo_empresa.{imagen.name.split('.')[-1]}"
            if default_storage.exists(nombre_archivo):
                default_storage.delete(nombre_archivo)
            ruta_guardada = default_storage.save(
                nombre_archivo, ContentFile(imagen.read())
            )
            nuevo_valor_texto = f"{settings.MEDIA_URL}{ruta_guardada}"
            url_respuesta = nuevo_valor_texto

        ConfiguracionGeneral.objects.update_or_create(
            configuracion=logo_key_cfg,
            defaults={"valor_texto": nuevo_valor_texto},
        )

        return Response(
            {
                "message": "Imagen actualizada correctamente",
                "url": url_respuesta,
                "valor_texto": nuevo_valor_texto,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(
                ["core.change_configuraciongeneral"], methods=["POST"]
            )
        ],
        url_path="eliminar-logo-empresa",
    )
    def eliminar_logo_empresa(self, request):
        """
        Quita el logo: borra objeto S3 si aplica y limpia ``valor_texto``.
        """
        logo_key_cfg = ConfiguracionGeneral.logo_empresa_s3_key()
        prev = ConfiguracionGeneral.objects.filter(configuracion=logo_key_cfg).first()
        if not prev or not (prev.valor_texto or "").strip():
            return Response(
                {"message": "No había logo configurado."},
                status=status.HTTP_200_OK,
            )
        valor = (prev.valor_texto or "").strip()
        if is_s3_logo_empresa_key(valor):
            delete_logo_empresa_from_s3(valor)
        elif valor.startswith("/") or "configuracion/logo_empresa" in valor:
            # Ruta bajo MEDIA (p. ej. /media/configuracion/logo_empresa.png)
            try:
                path_rel = (
                    valor.split("/media/", 1)[-1]
                    if "/media/" in valor
                    else valor.lstrip("/")
                )
                if path_rel and default_storage.exists(path_rel):
                    default_storage.delete(path_rel)
            except Exception:  # pylint: disable=broad-exception-caught
                pass
        prev.valor_texto = None
        prev.save(update_fields=["valor_texto"])
        return Response({"message": "Logo eliminado."}, status=status.HTTP_200_OK)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_configuraciongeneral"], methods=["GET"])
        ],
        url_path="url-logo-empresa",
    )
    def url_logo_empresa(self, request):
        """
        Devuelve una URL usable en ``<img src>`` (prefirmada si el valor es key S3).
        """
        logo_key_cfg = ConfiguracionGeneral.logo_empresa_s3_key()
        row = ConfiguracionGeneral.objects.filter(configuracion=logo_key_cfg).first()
        raw = (row.valor_texto or "").strip() if row else ""
        if not raw:
            return Response({"url": None}, status=status.HTTP_200_OK)
        if is_s3_logo_empresa_key(raw):
            url = get_logo_empresa_presigned_url(raw)
            return Response({"url": url}, status=status.HTTP_200_OK)
        if raw.startswith("http://") or raw.startswith("https://"):
            return Response({"url": raw}, status=status.HTTP_200_OK)
        if raw.startswith("/"):
            return Response(
                {"url": request.build_absolute_uri(raw)},
                status=status.HTTP_200_OK,
            )
        return Response({"url": raw}, status=status.HTTP_200_OK)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_configuraciongeneral"], methods=["GET"])
        ],
        url_path="obtener-configuracion",
    )
    def obtener_configuracion(self, request):
        configuracion_consultar = request.query_params.get("configuracion", None)
        if not configuracion_consultar:
            return Response(status=status.HTTP_400_BAD_REQUEST)
        configuracion = ConfiguracionGeneral.objects.filter(
            configuracion=configuracion_consultar
        ).first()
        if not configuracion:
            return Response(status=status.HTTP_404_NOT_FOUND)
        serializer = ConfiguracionGeneralSerializer(configuracion)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_configuraciongeneral"], methods=["GET"])
        ],
        url_path="denominaciones-efectivo",
    )
    def denominaciones_efectivo(self, request):
        from ewoa.core.models.configuracion_general import DenominacionesEfectivo

        queryset = DenominacionesEfectivo.objects.select_related("pais").all()
        serializer = DenominacionesEfectivoSerializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)
