"""
Servicio para obtener datos de PlanSuscripcion, módulos y características desde la base
de datos del admin (solo lectura, sin modelos en ERP).
"""

import logging
from typing import Optional

from django.db import connections

from ewoa.core.services.admin_db_service import AdminDbService
from ewoa.core.services.empresa_renovacion_mora import resumen_mora_empresa_desde_admin

logger = logging.getLogger(__name__)

# Cache por alias de conexión: si ttp_pais tiene columna uuid (BD admin puede ir por detrás de migraciones).
_ttp_pais_uuid_column_cache: dict[str, bool] = {}


def _ttp_pais_has_uuid_column(cursor, conn_name: str) -> bool:
    if conn_name in _ttp_pais_uuid_column_cache:
        return _ttp_pais_uuid_column_cache[conn_name]
    try:
        cursor.execute(
            """
            SELECT EXISTS (
                SELECT 1
                FROM information_schema.columns c
                WHERE c.table_schema = current_schema()
                  AND c.table_name = 'ttp_pais'
                  AND c.column_name = 'uuid'
            )
            """
        )
        row = cursor.fetchone()
        has = bool(row and row[0])
    except Exception:
        has = False
    _ttp_pais_uuid_column_cache[conn_name] = has
    return has


def _sql_select_pais_uuid_fragment(cursor, conn_name: str) -> str:
    """
    Fragmento SELECT: uuid del país o NULL si la tabla aún no tiene la columna.
    """
    if _ttp_pais_has_uuid_column(cursor, conn_name):
        return "pais.uuid AS pais_uuid"
    vendor = getattr(cursor.connection, "vendor", "")
    if vendor == "postgresql":
        return "NULL::uuid AS pais_uuid"
    return "NULL AS pais_uuid"


# Mapeo modulo id -> display (debe coincidir con ModuloPlanChoices del admin)
MODULO_DISPLAY = {
    1: "Facturación",
    2: "CxC",
    3: "CxP",
    4: "POS",
    5: "Contabilidad",
    6: "Nómina",
}


def _get_admin_connection_name() -> Optional[str]:
    """
    Devuelve el alias de conexión a la BD del admin (admin_db o default).
    """
    try:
        AdminDbService._ensure_admin_connection()
        return AdminDbService.ADMIN_DB_NAME
    except ValueError:
        # ADMIN_DATABASE_URL no configurado; usar default (puede ser la BD admin)
        return "default"


# Clave de configuración en admin para días de retención antes de eliminar cuenta inactiva
CONFIG_PLAN_SUSCRIPCION_DIAS_RETENCION = "plan_suscripcion_dias_retencion"
DEFAULT_DIAS_RETENCION = 45

# Certificado digital: valor_texto con días exactos para aviso (ej. "1,3,5,30")
CONFIG_CERTIFICADO_DIGITAL_DIAS_AVISO = "certificado_digital_dias_aviso_expiracion"
DEFAULT_CERTIFICADO_DIAS_AVISO_LIST = (1, 2, 3, 4, 5)
CONFIG_CERTIFICADO_DIGITAL_COBRO_HABILITADO = (
    "certificado_digital_cobro_comercial_habilitado"
)
CONFIG_IMPRESION_DIRECTA_COBRO_HABILITADO = (
    "impresion_directa_cobro_comercial_habilitado"
)

# Usuarios adicionales (add-on suscripción en admin)
ESTADO_USUARIOS_ADICIONALES_ACTIVO = 1

# Bodegas / POS adicionales (add-on suscripción en admin)
ESTADO_BODEGAS_ADICIONALES_ACTIVO = 1
DEFAULT_CANTIDAD_BODEGAS_PLAN = 1
BODEGAS_PLAN_BASE = DEFAULT_CANTIDAD_BODEGAS_PLAN

# Estados de EmpresaRenovacionPlan (debe coincidir con EstadoRenovacionChoices del admin)
ESTADO_RENOVACION_ACTIVO = 1
ESTADO_RENOVACION_EXPIRADO = 2
ESTADO_RENOVACION_INACTIVO = 3
ESTADO_RENOVACION_CANCELADO = 9

ESTADO_RENOVACION_DISPLAY = {
    ESTADO_RENOVACION_ACTIVO: "Activo",
    ESTADO_RENOVACION_EXPIRADO: "Expirado",
    ESTADO_RENOVACION_INACTIVO: "Inactivo",
    ESTADO_RENOVACION_CANCELADO: "Cancelado",
}

_suscriptorempresa_plan_onboarding_resuelto_column_cache: dict[str, bool] = {}


def _suscriptorempresa_has_plan_onboarding_resuelto_column(
    cursor, conn_name: str
) -> bool:
    if conn_name in _suscriptorempresa_plan_onboarding_resuelto_column_cache:
        return _suscriptorempresa_plan_onboarding_resuelto_column_cache[conn_name]
    try:
        cursor.execute(
            """
            SELECT EXISTS (
                SELECT 1
                FROM information_schema.columns c
                WHERE c.table_schema = current_schema()
                  AND c.table_name = 'core_suscriptorempresa'
                  AND c.column_name = 'plan_onboarding_resuelto'
            )
            """
        )
        exists = bool(cursor.fetchone()[0])
    except Exception:
        exists = False
    _suscriptorempresa_plan_onboarding_resuelto_column_cache[conn_name] = exists
    return exists


def _es_plan_gratuito_o_prueba(plan_data: Optional[dict]) -> bool:
    if not plan_data:
        return False
    return bool(plan_data.get("is_trial") or plan_data.get("es_plan_prueba"))


def _calcular_requiere_modal_seleccion_plan(
    *,
    plan_onboarding_resuelto: bool,
    plan_data: Optional[dict],
    estado_renovacion: Optional[int],
) -> bool:
    """
    Modal solo en la primera sesión post-alta: plan de prueba/gratuito activo y el
    usuario aún no cerró el onboarding (plan_onboarding_resuelto).
    """
    if plan_onboarding_resuelto:
        return False
    return (
        plan_data is not None
        and estado_renovacion == ESTADO_RENOVACION_ACTIVO
        and _es_plan_gratuito_o_prueba(plan_data)
    )


def get_plan_suscripcion_from_admin(empresa_id: int) -> Optional[dict]:
    """Obtiene desde la BD del admin la información de la empresa y su plan.

    Primero se obtiene la renovación más reciente de EmpresaRenovacionPlan por
    suscriptor_empresa (ORDER BY id DESC LIMIT 1). De esa fila se toman plan_id,
    fecha_expiracion y estado. Con plan_id se serializa el plan (PlanSuscripcion)
    como ya se hace. El estado de EmpresaRenovacionPlan se envía en
    estado_renovacion/estado_renovacion_display a nivel empresa y dentro de
    plan_suscripcion como estado/estado_display.

    Returns:
        Dict con id, nit, razon_social, es_empresa_principal, estado_renovacion,
        estado_renovacion_display, plan_suscripcion. plan_suscripcion incluye los
        datos del plan y estado/estado_display. None si la empresa no existe.
    """
    conn_name = _get_admin_connection_name()
    if not conn_name:
        return None

    try:
        with connections[conn_name].cursor() as cursor:
            pais_uuid_col = _sql_select_pais_uuid_fragment(cursor, conn_name)
            onboarding_col = (
                "empresa.plan_onboarding_resuelto"
                if _suscriptorempresa_has_plan_onboarding_resuelto_column(
                    cursor, conn_name
                )
                else "FALSE"
            )
            cursor.execute(
                f"""
                SELECT
                    empresa.id,
                    empresa.nit,
                    empresa.razon_social,
                    empresa.es_empresa_principal,
                    {pais_uuid_col},
                    {onboarding_col}
                FROM core_suscriptorempresa AS empresa
                LEFT JOIN ttp_ciudad AS ciudad ON ciudad.id = empresa.ciudad_id
                LEFT JOIN ttp_region AS zona ON zona.id = ciudad.zona_id
                LEFT JOIN ttp_pais AS pais ON pais.id = zona.pais_id
                WHERE empresa.id = %s
                """,
                [empresa_id],
            )
            row = cursor.fetchone()
            if not row:
                return None
            (
                empresa_id_val,
                nit,
                razon_social,
                es_empresa_principal,
                pais_uuid,
                plan_onboarding_resuelto,
            ) = row
            plan_id, fecha_expiracion, estado = _get_renovacion_mas_reciente(
                cursor, empresa_id
            )
            plan_data = _fetch_plan_completo(cursor, plan_id) if plan_id else None
            usuarios_addon = _get_usuarios_adicionales_empresa(cursor, empresa_id)
            bodegas_addon = _get_bodegas_adicionales_empresa(cursor, empresa_id)
            if plan_data:
                if fecha_expiracion is not None:
                    plan_data["fecha_expiracion"] = (
                        fecha_expiracion.isoformat()
                        if hasattr(fecha_expiracion, "isoformat")
                        else str(fecha_expiracion)
                    )
                plan_data["estado"] = estado
                plan_data["estado_display"] = ESTADO_RENOVACION_DISPLAY.get(
                    estado, str(estado)
                )
                _aplicar_usuarios_adicionales_a_plan(plan_data, usuarios_addon)
                _aplicar_bodegas_adicionales_a_plan(plan_data, bodegas_addon)
            estado_display = (
                ESTADO_RENOVACION_DISPLAY.get(estado, str(estado))
                if estado is not None
                else None
            )
            dias_retencion = _get_plan_suscripcion_dias_retencion(cursor)
            cobro_certificado_habilitado = _get_certificado_digital_cobro_habilitado(
                cursor
            )
            cobro_impresion_directa_habilitado = (
                _get_impresion_directa_cobro_habilitado(cursor)
            )
            certificado_digital = _get_certificado_digital_alerta(cursor, empresa_id)
            if certificado_digital and not certificado_digital.get("activo"):
                from ewoa.core.services.certificado_digital_service import (
                    CertificadoDigitalService,
                )

                if CertificadoDigitalService.sincronizar_catalogo_desde_tenant_si_ausente(
                    empresa_id
                ):
                    certificado_digital = _get_certificado_digital_alerta(
                        cursor, empresa_id
                    )
            if certificado_digital and not cobro_certificado_habilitado:
                certificado_digital = _strip_certificado_alerta_si_cobro_off(
                    certificado_digital,
                    cobro_comercial_habilitado=False,
                )
            plan_onboarding_resuelto_bool = bool(plan_onboarding_resuelto)
            requiere_modal = _calcular_requiere_modal_seleccion_plan(
                plan_onboarding_resuelto=plan_onboarding_resuelto_bool,
                plan_data=plan_data,
                estado_renovacion=estado,
            )
            mora = resumen_mora_empresa_desde_admin(
                cursor,
                empresa_id_val,
                estado_renovacion=estado,
                fecha_expiracion=fecha_expiracion,
                es_plan_prueba=_es_plan_gratuito_o_prueba(plan_data),
            )
            return {
                "id": empresa_id_val,
                "nit": nit,
                "razon_social": razon_social,
                "es_empresa_principal": bool(es_empresa_principal),
                "pais_uuid": str(pais_uuid) if pais_uuid else None,
                "estado_renovacion": estado,
                "estado_renovacion_display": estado_display,
                "en_mora": mora.en_mora,
                "dias_en_mora": mora.dias_en_mora,
                "mostrar_aviso_mora": mora.mostrar_aviso_mora,
                "plan_suscripcion": plan_data,
                "plan_suscripcion_dias_retencion": dias_retencion,
                "certificado_digital": certificado_digital,
                "certificado_digital_cobro_comercial_habilitado": cobro_certificado_habilitado,
                "impresion_directa_cobro_comercial_habilitado": cobro_impresion_directa_habilitado,
                "usuarios_adicionales": usuarios_addon,
                "bodegas_adicionales": bodegas_addon,
                "plan_onboarding_resuelto": plan_onboarding_resuelto_bool,
                "requiere_modal_seleccion_plan": requiere_modal,
            }
    except Exception as e:
        logger.warning(
            "No se pudo obtener plan de suscripción desde admin para empresa %s: %s",
            empresa_id,
            e,
        )
        return None


def _get_plan_suscripcion_dias_retencion(cursor) -> int:
    """Lee plan_suscripcion_dias_retencion desde core_configuraciongeneral del admin.

    Devuelve DEFAULT_DIAS_RETENCION si no existe o hay error.
    """
    try:
        cursor.execute(
            """
            SELECT valor_numero FROM core_configuraciongeneral
            WHERE configuracion = %s
            """,
            [CONFIG_PLAN_SUSCRIPCION_DIAS_RETENCION],
        )
        row = cursor.fetchone()
        if row is not None and row[0] is not None:
            return int(row[0])
    except Exception as e:
        logger.debug(
            "No se pudo leer plan_suscripcion_dias_retencion desde admin: %s",
            e,
        )
    return DEFAULT_DIAS_RETENCION


def _get_certificado_digital_dias_aviso_set(cursor) -> set:
    """Lee certificado_digital_dias_aviso_expiracion (valor_texto) desde
    core_configuraciongeneral.

    valor_texto debe ser una lista de días separados por coma, ej. "1,3,5,30". Solo se
    muestra alerta cuando los días hasta vencimiento coinciden con uno de estos valores.
    Devuelve un set de enteros; si no hay valor válido,
    DEFAULT_CERTIFICADO_DIAS_AVISO_LIST.
    """
    try:
        cursor.execute(
            """
            SELECT valor_texto FROM core_configuraciongeneral
            WHERE configuracion = %s
            """,
            [CONFIG_CERTIFICADO_DIGITAL_DIAS_AVISO],
        )
        row = cursor.fetchone()
        if row is not None and row[0]:
            texto = (row[0] or "").strip()
            if texto:
                dias = set()
                for parte in texto.replace(" ", "").split(","):
                    parte = parte.strip()
                    if parte.isdigit():
                        dias.add(int(parte))
                if dias:
                    return dias
    except Exception as e:
        logger.debug(
            "No se pudo leer certificado_digital_dias_aviso_expiracion: %s",
            e,
        )
    return set(DEFAULT_CERTIFICADO_DIAS_AVISO_LIST)


def _get_certificado_digital_cobro_habilitado(cursor) -> bool:
    """Lee certificado_digital_cobro_comercial_habilitado (1=on, 0=off).

    Default True.
    """
    try:
        cursor.execute(
            """
            SELECT valor_numero FROM core_configuraciongeneral
            WHERE configuracion = %s
            """,
            [CONFIG_CERTIFICADO_DIGITAL_COBRO_HABILITADO],
        )
        row = cursor.fetchone()
        if row is None or row[0] is None:
            return True
        return int(row[0]) != 0
    except Exception as e:
        logger.debug(
            "No se pudo leer certificado_digital_cobro_comercial_habilitado: %s",
            e,
        )
        return True


def _get_impresion_directa_cobro_habilitado(cursor) -> bool:
    """Lee impresion_directa_cobro_comercial_habilitado (1=on, 0=gratis).

    Default True.
    """
    try:
        cursor.execute(
            """
            SELECT valor_numero FROM core_configuraciongeneral
            WHERE configuracion = %s
            """,
            [CONFIG_IMPRESION_DIRECTA_COBRO_HABILITADO],
        )
        row = cursor.fetchone()
        if row is None or row[0] is None:
            return True
        return int(row[0]) != 0
    except Exception as e:
        logger.debug(
            "No se pudo leer impresion_directa_cobro_comercial_habilitado: %s",
            e,
        )
        return True


def _strip_certificado_alerta_si_cobro_off(
    payload: dict, cobro_comercial_habilitado: bool
) -> dict:
    if cobro_comercial_habilitado:
        return payload
    if not payload:
        return payload
    return {**payload, "alerta": None}


def _get_certificado_digital_alerta(cursor, empresa_id: int) -> Optional[dict]:
    """Certificado activo en sesión.

    Banner si faltan exactamente N días (certificado_digital_dias_aviso_expiracion) para
    vigencia_hasta (pronto_a_vencer) o si ya venció (expirado). Sin alerta si falta cert
    o inactivo.
    """
    from datetime import date

    try:
        dias_aviso = _get_certificado_digital_dias_aviso_set(cursor)
        cursor.execute(
            """
            SELECT activo, vigencia_desde, vigencia_hasta
            FROM empresa_certificado_digital
            WHERE suscriptor_empresa_id = %s
            ORDER BY activo DESC, vigencia_hasta DESC NULLS LAST, created_at DESC
            LIMIT 1
            """,
            [empresa_id],
        )
        row = cursor.fetchone()
        if not row:
            return {
                "activo": False,
                "vigencia_hasta": None,
                "alerta": None,
            }
        activo, vigencia_desde, vigencia_hasta = row
        vigencia_hasta_iso = (
            vigencia_hasta.isoformat()
            if vigencia_hasta and hasattr(vigencia_hasta, "isoformat")
            else None
        )
        vigencia_desde_iso = (
            vigencia_desde.isoformat()
            if vigencia_desde and hasattr(vigencia_desde, "isoformat")
            else None
        )
        if not activo:
            return {
                "activo": False,
                "vigencia_desde": vigencia_desde_iso,
                "vigencia_hasta": vigencia_hasta_iso,
                "alerta": None,
            }
        hoy = date.today()
        if not vigencia_hasta:
            return {
                "activo": True,
                "vigencia_desde": vigencia_desde_iso,
                "vigencia_hasta": None,
                "alerta": None,
            }
        dias_hasta_vencimiento = (vigencia_hasta - hoy).days
        if dias_hasta_vencimiento < 0:
            return {
                "activo": True,
                "vigencia_desde": vigencia_desde_iso,
                "vigencia_hasta": vigencia_hasta_iso,
                "alerta": {
                    "tipo": "expirado",
                    "titulo": "Certificado digital",
                    "mensaje": (
                        "Su certificado digital está vencido. "
                        "Contacte a soporte para renovarlo."
                    ),
                    "dias": dias_hasta_vencimiento,
                    "necesita_nueva_solicitud": True,
                },
            }
        # Calcular si ya pasó 1 año desde vigencia_desde (necesita renovación anual)
        necesita_renovacion_anual = False
        if vigencia_desde:
            from datetime import timedelta

            inicio_segundo_anno = vigencia_desde + timedelta(days=365)
            necesita_renovacion_anual = hoy >= inicio_segundo_anno
        if dias_hasta_vencimiento in dias_aviso:
            return {
                "activo": True,
                "vigencia_desde": vigencia_desde_iso,
                "vigencia_hasta": vigencia_hasta_iso,
                "necesita_renovacion_anual": necesita_renovacion_anual,
                "alerta": {
                    "tipo": "pronto_a_vencer",
                    "titulo": "Certificado digital",
                    "mensaje": (
                        "Tu certificado digital vence pronto. "
                        "Contacta a soporte para renovarlo."
                    ),
                    "dias": dias_hasta_vencimiento,
                },
            }
        return {
            "activo": True,
            "vigencia_desde": vigencia_desde_iso,
            "vigencia_hasta": vigencia_hasta_iso,
            "necesita_renovacion_anual": necesita_renovacion_anual,
            "alerta": None,
        }
    except Exception as e:
        logger.debug(
            "No se pudo obtener certificado digital para empresa %s: %s",
            empresa_id,
            e,
        )
        return None


def _get_usuarios_adicionales_empresa(cursor, empresa_id: int) -> dict:
    """
    Lee add-on de usuarios adicionales desde admin.
    """
    vacio = {
        "cantidad_contratada": 0,
        "precio_unitario_vigente": 0,
        "fecha_proxima_renovacion": None,
        "estado": None,
        "estado_display": None,
    }
    try:
        cursor.execute(
            """
            SELECT cantidad_contratada, precio_unitario_vigente,
                   fecha_proxima_renovacion, estado
            FROM core_empresausuariosadicionales
            WHERE suscriptor_empresa_id = %s
            """,
            [empresa_id],
        )
        row = cursor.fetchone()
        if not row:
            return vacio
        cantidad, precio, fecha_renov, estado = row
        if estado != ESTADO_USUARIOS_ADICIONALES_ACTIVO:
            return vacio
        return {
            "cantidad_contratada": int(cantidad or 0),
            "precio_unitario_vigente": int(precio or 0),
            "fecha_proxima_renovacion": (
                fecha_renov.isoformat()
                if fecha_renov and hasattr(fecha_renov, "isoformat")
                else (str(fecha_renov) if fecha_renov else None)
            ),
            "estado": estado,
            "estado_display": "Activo",
        }
    except Exception as e:
        logger.debug(
            "Usuarios adicionales no disponibles en admin para empresa %s: %s",
            empresa_id,
            e,
        )
        return vacio


def _aplicar_usuarios_adicionales_a_plan(plan_data: dict, usuarios_addon: dict) -> None:
    base = int(plan_data.get("cantidad_usuarios") or 0)
    adicionales = int(usuarios_addon.get("cantidad_contratada") or 0)
    plan_data["cantidad_usuarios_adicionales"] = adicionales
    if base == 0:
        plan_data["cantidad_usuarios_total"] = 0
    else:
        plan_data["cantidad_usuarios_total"] = base + adicionales
    plan_data["usuarios_adicionales_fecha_renovacion"] = usuarios_addon.get(
        "fecha_proxima_renovacion"
    )
    plan_data["usuarios_adicionales_precio_unitario"] = usuarios_addon.get(
        "precio_unitario_vigente"
    )


def _get_bodegas_adicionales_empresa(cursor, empresa_id: int) -> dict:
    """
    Lee add-on de bodegas adicionales desde admin.
    """
    vacio = {
        "cantidad_contratada": 0,
        "precio_unitario_vigente": 0,
        "fecha_proxima_renovacion": None,
        "estado": None,
        "estado_display": None,
    }
    try:
        cursor.execute(
            """
            SELECT cantidad_contratada, precio_unitario_vigente,
                   fecha_proxima_renovacion, estado
            FROM core_empresabodegasadicionales
            WHERE suscriptor_empresa_id = %s
            """,
            [empresa_id],
        )
        row = cursor.fetchone()
        if not row:
            return vacio
        cantidad, precio, fecha_renov, estado = row
        if estado != ESTADO_BODEGAS_ADICIONALES_ACTIVO:
            return vacio
        return {
            "cantidad_contratada": int(cantidad or 0),
            "precio_unitario_vigente": int(precio or 0),
            "fecha_proxima_renovacion": (
                fecha_renov.isoformat()
                if fecha_renov and hasattr(fecha_renov, "isoformat")
                else (str(fecha_renov) if fecha_renov else None)
            ),
            "estado": estado,
            "estado_display": "Activo",
        }
    except Exception as e:
        logger.debug(
            "Bodegas adicionales no disponibles en admin para empresa %s: %s",
            empresa_id,
            e,
        )
        return vacio


def _aplicar_bodegas_adicionales_a_plan(plan_data: dict, bodegas_addon: dict) -> None:
    base = int(plan_data.get("cantidad_bodegas") or DEFAULT_CANTIDAD_BODEGAS_PLAN)
    adicionales = int(bodegas_addon.get("cantidad_contratada") or 0)
    plan_data["cantidad_bodegas_adicionales"] = adicionales
    plan_data["cantidad_bodegas_total"] = base + adicionales
    plan_data["bodegas_adicionales_fecha_renovacion"] = bodegas_addon.get(
        "fecha_proxima_renovacion"
    )
    plan_data["bodegas_adicionales_precio_unitario"] = bodegas_addon.get(
        "precio_unitario_vigente"
    )


def _get_renovacion_mas_reciente(cursor, empresa_id: int):
    """Devuelve (plan_id, fecha_expiracion, estado) de la renovación vigente.

    Prioriza la renovación ACTIVA más reciente por id. Si no hay activa, usa la última
    fila por id (comportamiento histórico para mensajes de estado).
    """
    cursor.execute(
        """
        SELECT plan_id, fecha_expiracion, estado
        FROM core_empresarenovacionplan
        WHERE suscriptor_empresa_id = %s AND estado = %s
        ORDER BY id DESC
        LIMIT 1
        """,
        [empresa_id, ESTADO_RENOVACION_ACTIVO],
    )
    row = cursor.fetchone()
    if row:
        return (row[0], row[1], row[2])
    cursor.execute(
        """
        SELECT plan_id, fecha_expiracion, estado
        FROM core_empresarenovacionplan
        WHERE suscriptor_empresa_id = %s
        ORDER BY id DESC
        LIMIT 1
        """,
        [empresa_id],
    )
    row = cursor.fetchone()
    return (row[0], row[1], row[2]) if row else (None, None, None)


_plansuscripcion_cantidad_bodegas_column_cache: dict[str, bool] = {}


def _plansuscripcion_has_cantidad_bodegas_column(cursor, conn_name: str) -> bool:
    if conn_name in _plansuscripcion_cantidad_bodegas_column_cache:
        return _plansuscripcion_cantidad_bodegas_column_cache[conn_name]
    try:
        cursor.execute(
            """
            SELECT EXISTS (
                SELECT 1
                FROM information_schema.columns c
                WHERE c.table_schema = current_schema()
                  AND c.table_name = 'core_plansuscripcion'
                  AND c.column_name = 'cantidad_bodegas'
            )
            """
        )
        row = cursor.fetchone()
        has = bool(row and row[0])
    except Exception:
        has = False
    _plansuscripcion_cantidad_bodegas_column_cache[conn_name] = has
    return has


def _fetch_plan_completo(cursor, plan_id: int) -> Optional[dict]:
    """
    Ejecuta en el cursor (admin) las consultas de plan, modulos y caracteristicas.
    """
    conn_name = getattr(getattr(cursor, "connection", None), "alias", "default")
    has_cantidad_bodegas = _plansuscripcion_has_cantidad_bodegas_column(
        cursor, conn_name
    )
    if has_cantidad_bodegas:
        cursor.execute(
            """
            SELECT id, titulo, es_plan_prueba, cantidad_usuarios, cantidad_bodegas,
                   cantidad_folios_iniciales,
                   precio_mes, porcentaje_descuento_anual, activo, created_at, updated_at
            FROM core_plansuscripcion
            WHERE id = %s
            """,
            [plan_id],
        )
    else:
        cursor.execute(
            """
            SELECT id, titulo, es_plan_prueba, cantidad_usuarios, cantidad_folios_iniciales,
                   precio_mes, porcentaje_descuento_anual, activo, created_at, updated_at
            FROM core_plansuscripcion
            WHERE id = %s
            """,
            [plan_id],
        )
    row = cursor.fetchone()
    if not row:
        return None
    if has_cantidad_bodegas:
        (
            id_,
            titulo,
            es_plan_prueba,
            cantidad_usuarios,
            cantidad_bodegas,
            cantidad_folios_iniciales,
            precio_mes,
            porcentaje_descuento_anual,
            activo,
            created_at,
            updated_at,
        ) = row
    else:
        (
            id_,
            titulo,
            es_plan_prueba,
            cantidad_usuarios,
            cantidad_folios_iniciales,
            precio_mes,
            porcentaje_descuento_anual,
            activo,
            created_at,
            updated_at,
        ) = row
        cantidad_bodegas = DEFAULT_CANTIDAD_BODEGAS_PLAN
    cursor.execute(
        """
        SELECT id, plan_id, modulo, updated_at
        FROM core_plansuscripcionmodulo
        WHERE plan_id = %s
        ORDER BY plan_id, modulo
        """,
        [plan_id],
    )
    modulos = [
        {
            "id": r[0],
            "plan_id": r[1],
            "modulo": r[2],
            "modulo_display": MODULO_DISPLAY.get(r[2], str(r[2])),
            "updated_at": r[3].isoformat() if r[3] else None,
        }
        for r in cursor.fetchall()
    ]
    cursor.execute(
        """
        SELECT id, plan_id, caracteristica, texto_ayuda, updated_at
        FROM core_plansuscripcioncaracteristica
        WHERE plan_id = %s
        ORDER BY plan_id, id
        """,
        [plan_id],
    )
    caracteristicas = [
        {
            "id": r[0],
            "plan_id": r[1],
            "caracteristica": r[2],
            "texto_ayuda": r[3],
            "updated_at": r[4].isoformat() if r[4] else None,
        }
        for r in cursor.fetchall()
    ]
    is_trial = bool(es_plan_prueba)
    return {
        "id": id_,
        "titulo": titulo,
        "es_plan_prueba": is_trial,
        "is_trial": is_trial,
        "cantidad_usuarios": cantidad_usuarios or 0,
        "cantidad_bodegas": int(cantidad_bodegas or DEFAULT_CANTIDAD_BODEGAS_PLAN),
        "cantidad_folios_iniciales": cantidad_folios_iniciales or 0,
        "precio_mes": precio_mes or 0,
        "porcentaje_descuento_anual": porcentaje_descuento_anual or 0,
        "activo": bool(activo),
        "created_at": created_at.isoformat() if created_at else None,
        "updated_at": updated_at.isoformat() if updated_at else None,
        "modulos": modulos,
        "caracteristicas": caracteristicas,
    }
