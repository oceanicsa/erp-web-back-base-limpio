"""
Operaciones admin: historial y ejecución manual de conexiones pull/envío.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from django.contrib.auth import get_user_model
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.integraciones.models.conexion import IntegracionConexion
from ewoa.integraciones.models.conexion_campo import IntegracionConexionCampo
from ewoa.integraciones.models.conexion_destino import IntegracionConexionDestino
from ewoa.integraciones.models.ejecucion import (
    IntegracionEjecucion,
    IntegracionEjecucionItem,
    ModoEjecucionIntegracion,
)
from ewoa.integraciones.services.conexion_envio_service import (
    IntegracionConexionEnvioService,
)
from ewoa.integraciones.services.conexion_programacion_service import (
    etiqueta_programacion_conexion,
)
from ewoa.integraciones.services.conexion_pull_service import (
    IntegracionConexionPullService,
)
from ewoa.integraciones.services.tenant_ejecucion import alias_bd_empresa


def _codigo_ejecucion(ejecucion_id: int) -> str:
    return f"EJ-{ejecucion_id:06d}"


def _iniciales_usuario(nombre: str | None) -> str | None:
    if not nombre:
        return None
    partes = [p for p in nombre.split() if p.strip()]
    if len(partes) >= 2:
        return f"{partes[0][0]}{partes[-1][0]}".upper()
    texto = partes[0] if partes else nombre.strip()
    if len(texto) >= 2:
        return texto[:2].upper()
    return texto.upper() if texto else None


def _nombre_usuario_ejecucion(usuario_id: int, db_alias: str) -> str | None:
    User = get_user_model()
    user = (
        User.objects.using(db_alias)
        .filter(pk=usuario_id)
        .only("first_name", "last_name", "username", "email")
        .first()
    )
    if user is None:
        return None
    partes = [user.first_name or "", user.last_name or ""]
    nombre = " ".join(p.strip() for p in partes if p and p.strip())
    if nombre:
        return nombre
    if user.username:
        return str(user.username)
    if user.email:
        return str(user.email)
    return None


def serializar_ejecucion(
    ejecucion: IntegracionEjecucion,
    *,
    db_alias: str | None = None,
) -> dict[str, Any]:
    usuario_nombre = None
    if ejecucion.usuario_id and db_alias:
        usuario_nombre = _nombre_usuario_ejecucion(
            int(ejecucion.usuario_id),
            db_alias,
        )
    usuario_iniciales = _iniciales_usuario(usuario_nombre)
    programacion_resumen = None
    if ejecucion.modo_ejecucion == ModoEjecucionIntegracion.PROGRAMADO:
        alcance = ejecucion.alcance or {}
        crudo = alcance.get("programacion_resumen")
        if isinstance(crudo, str) and crudo.strip():
            programacion_resumen = crudo.strip()
        else:
            try:
                programacion_resumen = etiqueta_programacion_conexion(
                    ejecucion.conexion
                )
            except Exception:  # pylint: disable=broad-except
                programacion_resumen = None
    return {
        "id": ejecucion.id,
        "codigo": _codigo_ejecucion(ejecucion.id),
        "conexion_id": str(ejecucion.conexion_id),
        "modo_ejecucion": ejecucion.modo_ejecucion,
        "usuario_id": ejecucion.usuario_id,
        "usuario_nombre": usuario_nombre,
        "usuario_iniciales": usuario_iniciales,
        "programacion_resumen": programacion_resumen,
        "inicio": ejecucion.inicio.isoformat() if ejecucion.inicio else None,
        "fin": ejecucion.fin.isoformat() if ejecucion.fin else None,
        "resultado": ejecucion.resultado,
        "total": ejecucion.total,
        "exitosos": ejecucion.exitosos,
        "fallidos": ejecucion.fallidos,
        "omitidos": ejecucion.omitidos,
        "error_general": ejecucion.error_general or None,
        "trace_id": ejecucion.trace_id or None,
        "alcance": ejecucion.alcance or {},
        "respuesta_partner": ejecucion.respuesta_partner or {},
    }


def _serializar_destino(
    destino: IntegracionConexionDestino | None,
) -> dict[str, Any] | None:
    if destino is None:
        return None
    return {
        "url_base": destino.url_base,
        "endpoint": destino.endpoint,
        "metodo_http": destino.metodo_http,
        "tipo_auth": destino.tipo_auth,
        "tiene_credenciales": bool(destino.credenciales_cifradas),
        "paginacion": destino.paginacion or {},
        "ruta_datos": destino.ruta_datos or "",
        "filtro_incremental": destino.filtro_incremental or "",
        "headers_extra": destino.headers_extra or [],
        "formato_cuerpo": destino.formato_cuerpo or "oceanic",
        "plantilla_cuerpo": destino.plantilla_cuerpo or {},
        "tiene_secreto_firma": bool(destino.secreto_firma_cifrado),
    }


def _serializar_campo(campo: IntegracionConexionCampo) -> dict[str, Any]:
    return {
        "id": str(campo.id),
        "campo_oceanic": campo.campo_oceanic,
        "obligatorio": campo.obligatorio,
        "habilitado": campo.habilitado,
        "tipo_origen": campo.tipo_origen,
        "origen": campo.origen,
        "equivalencias": campo.equivalencias or {},
    }


def _serializar_programacion(conexion: IntegracionConexion) -> dict[str, Any]:
    hora = conexion.programacion_hora
    ultima = conexion.programacion_ultima_ejecucion
    return {
        "programacion_habilitada": bool(conexion.programacion_habilitada),
        "programacion_hora": hora.isoformat() if hora else None,
        "programacion_cada_dias": int(conexion.programacion_cada_dias or 1),
        "programacion_ultima_ejecucion": ultima.isoformat() if ultima else None,
        "programacion_frecuencia": conexion.programacion_frecuencia or "diario",
        "programacion_dias_semana": conexion.programacion_dias_semana or [],
        "programacion_zona_horaria": conexion.programacion_zona_horaria or "",
        "envio_alcance": conexion.envio_alcance or "cambios",
        "programacion_etiqueta": etiqueta_programacion_conexion(conexion),
    }


def serializar_conexion(
    conexion: IntegracionConexion,
    *,
    destino: IntegracionConexionDestino | None = None,
    campos: list[IntegracionConexionCampo] | None = None,
    detalle: bool = False,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": str(conexion.id),
        "nombre": conexion.nombre,
        "modo": conexion.modo,
        "entidad": conexion.entidad,
        "metodo": conexion.metodo,
        "estado": conexion.estado,
        "activo": conexion.activo,
        "credencial_client_id": conexion.credencial_client_id or None,
        "esquema_version": conexion.esquema_version or "",
        **_serializar_programacion(conexion),
    }
    if detalle:
        data["filtros_alcance"] = conexion.filtros_alcance or {}
        data["cursor"] = conexion.cursor or {}
        data["destino"] = _serializar_destino(destino)
        data["campos"] = [_serializar_campo(c) for c in (campos or [])]
    return data


def serializar_item(item: IntegracionEjecucionItem) -> dict[str, Any]:
    return {
        "id": item.id,
        "secuencia": item.secuencia,
        "referencia": item.referencia,
        "registro_id": item.registro_id,
        "accion": item.accion,
        "resultado": item.resultado,
        "error_codigo": item.error_codigo or None,
        "error_detalle": item.error_detalle or None,
        "duracion_ms": item.duracion_ms,
        "respuesta_partner": item.respuesta_partner or {},
        "datos_origen": item.datos_origen or {},
    }


def _parse_instante(valor: str | None, fin_dia: bool) -> datetime | None:
    if not valor:
        return None
    dt = parse_datetime(valor)
    if dt is not None:
        if timezone.is_naive(dt):
            dt = timezone.make_aware(dt, timezone.get_current_timezone())
        return dt
    d = parse_date(valor)
    if d is None:
        return None
    t = datetime.max.time() if fin_dia else datetime.min.time()
    dt = datetime.combine(d, t)
    return timezone.make_aware(dt, timezone.get_current_timezone())


class IntegracionConexionAdminService:
    @classmethod
    def listar_conexiones(cls, *, empresa_id: int) -> dict[str, Any]:
        db_alias = alias_bd_empresa(empresa_id)
        qs = IntegracionConexion.objects.using(db_alias).order_by("nombre")
        return {
            "data": [serializar_conexion(c) for c in qs],
        }

    @classmethod
    def obtener_conexion(
        cls,
        *,
        empresa_id: int,
        conexion_id: uuid.UUID,
    ) -> dict[str, Any]:
        db_alias, conexion = cls._conexion_en_tenant(empresa_id, conexion_id)
        destino = (
            IntegracionConexionDestino.objects.using(db_alias)
            .filter(conexion_id=conexion.id)
            .first()
        )
        campos = list(
            IntegracionConexionCampo.objects.using(db_alias)
            .filter(conexion_id=conexion.id)
            .order_by("campo_oceanic")
        )
        return serializar_conexion(
            conexion,
            destino=destino,
            campos=campos,
            detalle=True,
        )

    @staticmethod
    def _conexion_en_tenant(
        empresa_id: int,
        conexion_id: uuid.UUID,
    ) -> tuple[str, IntegracionConexion]:
        db_alias = alias_bd_empresa(empresa_id)
        conexion = (
            IntegracionConexion.objects.using(db_alias)
            .filter(pk=conexion_id, activo=True)
            .first()
        )
        if conexion is None:
            raise IntegracionNegocioError(
                "Conexión no encontrada o inactiva",
                code="INTEGRACION_CONEXION",
            )
        return db_alias, conexion

    @classmethod
    def conexion_en_tenant(
        cls,
        empresa_id: int,
        conexion_id: uuid.UUID,
    ) -> tuple[str, IntegracionConexion]:
        return cls._conexion_en_tenant(empresa_id, conexion_id)

    @classmethod
    def listar_ejecuciones(  # pylint: disable=too-many-arguments,too-many-locals
        cls,
        *,
        empresa_id: int,
        conexion_id: uuid.UUID,
        desde: str | None = None,
        hasta: str | None = None,
        resultado: str | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> dict[str, Any]:
        db_alias, conexion = cls._conexion_en_tenant(empresa_id, conexion_id)
        qs = (
            IntegracionEjecucion.objects.using(db_alias)
            .filter(conexion=conexion)
            .select_related("conexion")
            .order_by("-inicio")
        )
        dt_desde = _parse_instante(desde, fin_dia=False)
        dt_hasta = _parse_instante(hasta, fin_dia=True)
        if dt_desde:
            qs = qs.filter(inicio__gte=dt_desde)
        if dt_hasta:
            qs = qs.filter(inicio__lte=dt_hasta)
        if resultado:
            qs = qs.filter(resultado=resultado)
        page = max(1, page)
        page_size = min(max(1, page_size), 100)
        total = qs.count()
        offset = (page - 1) * page_size
        items = list(qs[offset : offset + page_size])
        return {
            "data": [
                serializar_ejecucion(e, db_alias=db_alias) for e in items
            ],
            "page": page,
            "page_size": page_size,
            "total": total,
        }

    @classmethod
    def listar_items_ejecucion(  # pylint: disable=too-many-arguments
        cls,
        *,
        empresa_id: int,
        ejecucion_id: int,
        resultado: str | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> dict[str, Any]:
        db_alias = alias_bd_empresa(empresa_id)
        ejecucion = (
            IntegracionEjecucion.objects.using(db_alias).filter(pk=ejecucion_id).first()
        )
        if ejecucion is None:
            raise IntegracionNegocioError(
                "Ejecución no encontrada",
                code="INTEGRACION_EJECUCION",
            )
        qs = IntegracionEjecucionItem.objects.using(db_alias).filter(
            ejecucion=ejecucion
        )
        if resultado:
            qs = qs.filter(resultado=resultado)
        qs = qs.order_by("secuencia")
        page = max(1, page)
        page_size = min(max(1, page_size), 100)
        total = qs.count()
        offset = (page - 1) * page_size
        items = list(qs[offset : offset + page_size])
        return {
            "ejecucion": serializar_ejecucion(ejecucion, db_alias=db_alias),
            "data": [serializar_item(i) for i in items],
            "page": page,
            "page_size": page_size,
            "total": total,
        }

    @classmethod
    def ejecutar_pull_manual(
        cls,
        *,
        empresa_id: int,
        conexion_id: uuid.UUID,
        usuario_id: int | None,
    ) -> dict[str, Any]:
        ejecucion = IntegracionConexionPullService.ejecutar(
            empresa_id=empresa_id,
            conexion_id=conexion_id,
            usuario_id=usuario_id,
        )
        db_alias = alias_bd_empresa(empresa_id)
        return serializar_ejecucion(ejecucion, db_alias=db_alias)

    @classmethod
    def ejecutar_envio_manual(
        cls,
        *,
        empresa_id: int,
        conexion_id: uuid.UUID,
        usuario_id: int | None,
    ) -> dict[str, Any]:
        ejecucion = IntegracionConexionEnvioService.ejecutar(
            empresa_id=empresa_id,
            conexion_id=conexion_id,
            usuario_id=usuario_id,
        )
        db_alias = alias_bd_empresa(empresa_id)
        return serializar_ejecucion(ejecucion, db_alias=db_alias)
