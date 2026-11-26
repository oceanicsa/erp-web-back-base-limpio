"""
Alta y edición de conexiones fase 2 (pull entrada / envío salida).
"""

from __future__ import annotations

import uuid
from typing import Any

from django.db import transaction
from django.utils.dateparse import parse_time

from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.integraciones.models.cliente import IntegracionCliente
from ewoa.integraciones.models.conexion import (
    AlcanceEnvioConexion,
    EstadoIntegracionConexion,
    FrecuenciaProgramacionConexion,
    IntegracionConexion,
    MetodoIntegracionConexion,
    ModoIntegracionConexion,
)
from ewoa.integraciones.models.conexion_campo import IntegracionConexionCampo
from ewoa.integraciones.models.conexion_destino import IntegracionConexionDestino
from ewoa.integraciones.registry.entidades import ENTIDADES_ENTRADA, ENTIDADES_SALIDA
from ewoa.integraciones.services.conexion_admin_service import (
    IntegracionConexionAdminService,
)
from ewoa.integraciones.services.conexion_programacion_catalog_sync import (
    reindex_programacion_conexiones_catalogo,
)
from ewoa.integraciones.services.conexion_programacion_service import (
    validar_programacion,
)
from ewoa.integraciones.services.tenant_ejecucion import alias_bd_empresa
from ewoa.woocommerce.utils.credentials_crypto import encrypt_credentials


def _validar_modo_metodo(modo: str, metodo: str) -> None:
    if (
        modo == ModoIntegracionConexion.ENTRADA
        and metodo != MetodoIntegracionConexion.PULL
    ):
        raise IntegracionNegocioError(
            "Entrada fase 2 solo admite metodo pull",
            code="INTEGRACION_CONEXION",
        )
    if (
        modo == ModoIntegracionConexion.SALIDA
        and metodo != MetodoIntegracionConexion.API
    ):
        raise IntegracionNegocioError(
            "Salida envío a destino usa metodo api",
            code="INTEGRACION_CONEXION",
        )


def _validar_entidad(modo: str, entidad: str) -> None:
    if modo == ModoIntegracionConexion.ENTRADA and entidad not in ENTIDADES_ENTRADA:
        raise IntegracionNegocioError(
            f"Entidad no válida para entrada: {entidad}",
            code="INTEGRACION_CONEXION",
        )
    if modo == ModoIntegracionConexion.SALIDA and entidad not in ENTIDADES_SALIDA:
        raise IntegracionNegocioError(
            f"Entidad no válida para salida: {entidad}",
            code="INTEGRACION_CONEXION",
        )


def _validar_credencial(empresa_id: int, client_id: str | None) -> None:
    if not client_id:
        return
    ok = (
        IntegracionCliente.objects.using("default")
        .filter(
            empresa_id=empresa_id,
            client_id=client_id,
            activo=True,
        )
        .exists()
    )
    if not ok:
        raise IntegracionNegocioError(
            "credencial_client_id no existe para esta empresa",
            code="INTEGRACION_CONEXION",
        )


def _parse_hora_programacion(raw: Any) -> Any:
    if raw is None or raw == "":
        return None
    if hasattr(raw, "hour"):
        return raw
    parsed = parse_time(str(raw).strip())
    if parsed is None:
        raise IntegracionNegocioError(
            "programacion_hora inválida (use HH:MM o HH:MM:SS)",
            code="INTEGRACION_CONEXION",
        )
    if parsed.minute != 0 or parsed.second != 0:
        raise IntegracionNegocioError(
            "programacion_hora debe ser en punto (HH:00:00)",
            code="INTEGRACION_CONEXION",
        )
    return parsed


class IntegracionConexionConfigService:
    @classmethod
    def crear(cls, *, empresa_id: int, datos: dict[str, Any]) -> dict[str, Any]:
        modo = str(datos.get("modo") or ModoIntegracionConexion.ENTRADA)
        metodo = str(datos.get("metodo") or MetodoIntegracionConexion.PULL)
        entidad = str(datos.get("entidad") or "").strip()
        nombre = str(datos.get("nombre") or "Conexión").strip()[:120]
        if not entidad:
            raise IntegracionNegocioError("Falta entidad", code="INTEGRACION_CONEXION")
        _validar_modo_metodo(modo, metodo)
        _validar_entidad(modo, entidad)
        client_id = datos.get("credencial_client_id")
        if client_id:
            client_id = str(client_id).strip()
        _validar_credencial(empresa_id, client_id)
        db_alias = alias_bd_empresa(empresa_id)
        with transaction.atomic(using=db_alias):
            conexion = IntegracionConexion.objects.using(db_alias).create(
                modo=modo,
                metodo=metodo,
                entidad=entidad,
                nombre=nombre,
                estado=EstadoIntegracionConexion.BORRADOR,
                credencial_client_id=client_id or "",
                esquema_version=str(datos.get("esquema_version") or "v1")[:32],
                filtros_alcance=datos.get("filtros_alcance") or {},
            )
            cls._guardar_destino(db_alias, conexion, datos.get("destino"))
            cls._guardar_campos(db_alias, conexion, datos.get("campos"))
            cls._aplicar_programacion(conexion, datos)
            conexion.save(using=db_alias)
            reindex_programacion_conexiones_catalogo(empresa_id)
        return IntegracionConexionAdminService.obtener_conexion(
            empresa_id=empresa_id,
            conexion_id=conexion.id,
        )

    @classmethod
    def actualizar(
        cls,
        *,
        empresa_id: int,
        conexion_id: uuid.UUID,
        datos: dict[str, Any],
    ) -> dict[str, Any]:
        db_alias, conexion = IntegracionConexionAdminService.conexion_en_tenant(
            empresa_id,
            conexion_id,
        )
        if datos.get("credencial_client_id") is not None:
            cid = str(datos["credencial_client_id"]).strip()
            _validar_credencial(empresa_id, cid or None)
            conexion.credencial_client_id = cid
        for attr in (
            "nombre",
            "estado",
            "esquema_version",
            "filtros_alcance",
            "activo",
        ):
            if attr in datos:
                setattr(conexion, attr, datos[attr])
        with transaction.atomic(using=db_alias):
            conexion.save(using=db_alias)
            if "destino" in datos:
                cls._guardar_destino(db_alias, conexion, datos.get("destino"))
            if "campos" in datos:
                cls._guardar_campos(db_alias, conexion, datos.get("campos"))
            if cls._tiene_programacion_en_datos(datos):
                cls._aplicar_programacion(conexion, datos)
                conexion.save(using=db_alias)
                reindex_programacion_conexiones_catalogo(empresa_id)
        return IntegracionConexionAdminService.obtener_conexion(
            empresa_id=empresa_id,
            conexion_id=conexion.id,
        )

    @staticmethod
    def _guardar_destino(
        db_alias: str,
        conexion: IntegracionConexion,
        destino_raw: Any,
    ) -> None:
        if destino_raw is None:
            return
        if not isinstance(destino_raw, dict):
            raise IntegracionNegocioError(
                "destino debe ser un objeto",
                code="INTEGRACION_CONEXION",
            )
        creds_plain = destino_raw.get("credenciales")
        secreto = destino_raw.get("secreto_firma")
        destino, _ = IntegracionConexionDestino.objects.using(db_alias).get_or_create(
            conexion=conexion,
        )
        for key in (
            "url_base",
            "endpoint",
            "metodo_http",
            "tipo_auth",
            "paginacion",
            "ruta_datos",
            "filtro_incremental",
            "headers_extra",
            "formato_cuerpo",
            "plantilla_cuerpo",
        ):
            if key in destino_raw:
                setattr(destino, key, destino_raw[key])
        if creds_plain is not None:
            destino.credenciales_cifradas = encrypt_credentials(creds_plain)
        if secreto is not None:
            destino.secreto_firma_cifrado = encrypt_credentials({"secret": secreto})
        destino.save(using=db_alias)

    @staticmethod
    def _tiene_programacion_en_datos(datos: dict[str, Any]) -> bool:
        return any(
            key in datos
            for key in (
                "programacion_habilitada",
                "programacion_hora",
                "programacion_cada_dias",
                "programacion_frecuencia",
                "programacion_dias_semana",
                "programacion_zona_horaria",
                "envio_alcance",
            )
        )

    @staticmethod
    def _aplicar_programacion(
        conexion: IntegracionConexion,
        datos: dict[str, Any],
    ) -> None:
        if "programacion_habilitada" in datos:
            conexion.programacion_habilitada = bool(datos["programacion_habilitada"])
        if "programacion_hora" in datos:
            conexion.programacion_hora = _parse_hora_programacion(
                datos["programacion_hora"],
            )
        if "programacion_cada_dias" in datos:
            conexion.programacion_cada_dias = int(datos["programacion_cada_dias"])
        if "programacion_frecuencia" in datos:
            freq = str(datos["programacion_frecuencia"] or "").strip()
            validas = {c.value for c in FrecuenciaProgramacionConexion}
            if freq not in validas:
                raise IntegracionNegocioError(
                    "programacion_frecuencia inválida",
                    code="INTEGRACION_CONEXION",
                )
            conexion.programacion_frecuencia = freq
        if "programacion_dias_semana" in datos:
            raw = datos["programacion_dias_semana"]
            if not isinstance(raw, list):
                raise IntegracionNegocioError(
                    "programacion_dias_semana debe ser una lista",
                    code="INTEGRACION_CONEXION",
                )
            conexion.programacion_dias_semana = [int(d) for d in raw]
        if "programacion_zona_horaria" in datos:
            zona = str(datos["programacion_zona_horaria"] or "").strip()
            if len(zona) > 64:
                raise IntegracionNegocioError(
                    "programacion_zona_horaria demasiado larga",
                    code="INTEGRACION_CONEXION",
                )
            conexion.programacion_zona_horaria = zona or "America/Bogota"
        if "envio_alcance" in datos:
            alcance = str(datos["envio_alcance"] or "").strip()
            validas = {c.value for c in AlcanceEnvioConexion}
            if alcance not in validas:
                raise IntegracionNegocioError(
                    "envio_alcance inválido",
                    code="INTEGRACION_CONEXION",
                )
            conexion.envio_alcance = alcance
        validar_programacion(
            habilitada=conexion.programacion_habilitada,
            hora=conexion.programacion_hora,
            cada_dias=conexion.programacion_cada_dias,
            frecuencia=conexion.programacion_frecuencia,
            dias_semana=conexion.programacion_dias_semana,
        )

    @staticmethod
    def _guardar_campos(
        db_alias: str,
        conexion: IntegracionConexion,
        campos_raw: Any,
    ) -> None:
        if campos_raw is None:
            return
        if not isinstance(campos_raw, list):
            raise IntegracionNegocioError(
                "campos debe ser una lista",
                code="INTEGRACION_CONEXION",
            )
        IntegracionConexionCampo.objects.using(db_alias).filter(
            conexion=conexion,
        ).delete()
        for row in campos_raw:
            if not isinstance(row, dict):
                continue
            IntegracionConexionCampo.objects.using(db_alias).create(
                conexion=conexion,
                campo_oceanic=str(row.get("campo_oceanic") or "")[:80],
                obligatorio=bool(row.get("obligatorio")),
                habilitado=bool(row.get("habilitado", True)),
                tipo_origen=str(row.get("tipo_origen") or "campo")[:16],
                origen=str(row.get("origen") or "")[:300],
                equivalencias=row.get("equivalencias") or {},
            )
