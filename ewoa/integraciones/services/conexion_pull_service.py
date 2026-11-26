"""
Pull: lee API externa y aplica registros en el tenant (entrada).
"""

from __future__ import annotations

import time
import uuid
from typing import Any

from django.utils import timezone

from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.integraciones.models.conexion import (
    IntegracionConexion,
    MetodoIntegracionConexion,
    ModoIntegracionConexion,
)
from ewoa.integraciones.models.conexion_campo import IntegracionConexionCampo
from ewoa.integraciones.models.conexion_destino import IntegracionConexionDestino
from ewoa.integraciones.models.ejecucion import (
    AccionEjecucionItemIntegracion,
    IntegracionEjecucion,
    IntegracionEjecucionItem,
    ModoEjecucionIntegracion,
    ResultadoEjecucionIntegracion,
    ResultadoEjecucionItemIntegracion,
)
from ewoa.integraciones.services.conexion_ejecucion_alcance_util import (
    alcance_inicial_ejecucion,
    persistir_cursor_incremental,
    validar_estado_conexion_para_ejecucion,
)
from ewoa.integraciones.services.conexion_mapeo_service import (
    IntegracionConexionMapeoService,
)
from ewoa.integraciones.services.conexion_pull_aplicar_service import (
    IntegracionConexionPullAplicarService,
)
from ewoa.integraciones.services.conexion_respuesta_util import (
    empaquetar_respuesta_http,
    recortar_datos_origen,
)
from ewoa.integraciones.services.integracion_http_externo_util import (
    auth_requests_tuple,
    cabeceras_destino_completas,
    construir_url,
    extraer_valor_ruta,
    http_request_json,
)
from ewoa.integraciones.services.tenant_ejecucion import alias_bd_empresa
from ewoa.pos_qr.services.tenant_context import bind_tenant_context_for_empresa
from ewoa.woocommerce.utils.credentials_crypto import decrypt_credentials


class IntegracionConexionPullService:
    @classmethod
    def ejecutar(
        cls,
        *,
        empresa_id: int,
        conexion_id: uuid.UUID,
        usuario_id: int | None = None,
        modo_ejecucion: str = ModoEjecucionIntegracion.MANUAL,
    ) -> IntegracionEjecucion:
        db_alias = alias_bd_empresa(empresa_id)
        bind_tenant_context_for_empresa_id(empresa_id)
        conexion = (
            IntegracionConexion.objects.using(db_alias)
            .filter(pk=conexion_id, activo=True)
            .first()
        )
        if conexion is None:
            raise IntegracionNegocioError("Conexión no encontrada o inactiva")
        validar_estado_conexion_para_ejecucion(
            conexion,
            modo_ejecucion=modo_ejecucion,
        )
        if conexion.metodo != MetodoIntegracionConexion.PULL:
            raise IntegracionNegocioError("La conexión no es de tipo pull")
        if conexion.modo != ModoIntegracionConexion.ENTRADA:
            raise IntegracionNegocioError(
                "Pull de aplicación solo está soportado en modo entrada"
            )
        destino = (
            IntegracionConexionDestino.objects.using(db_alias)
            .filter(conexion_id=conexion.id)
            .first()
        )
        if destino is None:
            raise IntegracionNegocioError(
                "Falta configurar destino HTTP de la conexión"
            )

        ejecucion = IntegracionEjecucion.objects.using(db_alias).create(
            conexion=conexion,
            modo_ejecucion=modo_ejecucion,
            usuario_id=usuario_id,
            trace_id=str(uuid.uuid4()),
            alcance=alcance_inicial_ejecucion(
                conexion=conexion,
                modo_ejecucion=modo_ejecucion,
            ),
        )
        try:
            cls._ejecutar_pull(
                conexion=conexion,
                destino=destino,
                ejecucion=ejecucion,
                empresa_id=empresa_id,
                db_alias=db_alias,
            )
        except IntegracionNegocioError as exc:
            ejecucion.error_general = str(exc.message)[:4000]
            ejecucion.resultado = ResultadoEjecucionIntegracion.FALLIDA
            ejecucion.fin = timezone.now()
            ejecucion.save(
                using=db_alias,
                update_fields=["error_general", "resultado", "fin"],
            )
            raise
        except Exception as exc:
            ejecucion.error_general = str(exc)[:4000]
            ejecucion.resultado = ResultadoEjecucionIntegracion.FALLIDA
            ejecucion.fin = timezone.now()
            ejecucion.save(
                using=db_alias,
                update_fields=["error_general", "resultado", "fin"],
            )
            raise IntegracionNegocioError(
                "Error inesperado en pull de conexión",
                code="INTEGRACION_PULL",
            ) from exc
        return ejecucion

    @classmethod
    def _ejecutar_pull(  # pylint: disable=too-many-locals,too-many-arguments
        cls,
        *,
        conexion: IntegracionConexion,
        destino: IntegracionConexionDestino,
        ejecucion: IntegracionEjecucion,
        empresa_id: int,
        db_alias: str,
    ) -> None:
        creds = cls._leer_credenciales(destino)
        url = cls._url_con_filtro(destino, conexion.cursor or {})
        headers = cabeceras_destino_completas(destino, creds)
        auth = auth_requests_tuple(destino.tipo_auth, creds)
        inicio = time.monotonic()
        status, cuerpo = http_request_json(
            method=destino.metodo_http,
            url=url,
            headers=headers,
            auth=auth,
        )
        ejecucion.respuesta_partner = empaquetar_respuesta_http(status, cuerpo)
        if status < 200 or status >= 300:
            ejecucion.save(using=db_alias, update_fields=["respuesta_partner"])
            raise IntegracionNegocioError(
                f"Destino respondió HTTP {status}",
                code="INTEGRACION_DESTINO_4XX",
            )
        registros = extraer_valor_ruta(cuerpo, destino.ruta_datos)
        if registros is None:
            registros = cuerpo
        if not isinstance(registros, list):
            raise IntegracionNegocioError(
                "La ruta de datos no devolvió una lista de registros",
                code="INTEGRACION_MAPEO",
            )

        campos = list(
            IntegracionConexionCampo.objects.using(db_alias)
            .filter(conexion_id=conexion.id, habilitado=True)
            .order_by("campo_oceanic")
        )
        exitosos = 0
        fallidos = 0
        for idx, raw in enumerate(registros):
            t0 = time.monotonic()
            item = cls._procesar_un_registro(
                raw=raw,
                campos=campos,
                conexion=conexion,
                empresa_id=empresa_id,
                db_alias=db_alias,
                secuencia=idx,
                ejecucion=ejecucion,
            )
            dur_ms = int((time.monotonic() - t0) * 1000)
            if item.resultado == ResultadoEjecucionItemIntegracion.OK:
                exitosos += 1
            else:
                fallidos += 1
            item.duracion_ms = dur_ms
            item.save(using=db_alias, update_fields=["duracion_ms"])

        ejecucion.total = len(registros)
        ejecucion.exitosos = exitosos
        ejecucion.fallidos = fallidos
        ejecucion.fin = timezone.now()
        ejecucion.alcance = {
            "url": url,
            "duracion_ms": int((time.monotonic() - inicio) * 1000),
        }
        if fallidos and exitosos:
            ejecucion.resultado = ResultadoEjecucionIntegracion.PARCIAL
        elif fallidos:
            ejecucion.resultado = ResultadoEjecucionIntegracion.FALLIDA
        else:
            ejecucion.resultado = ResultadoEjecucionIntegracion.EXITOSA
        ejecucion.save(
            using=db_alias,
            update_fields=[
                "total",
                "exitosos",
                "fallidos",
                "fin",
                "alcance",
                "resultado",
                "respuesta_partner",
            ],
        )
        if ejecucion.resultado == ResultadoEjecucionIntegracion.EXITOSA:
            persistir_cursor_incremental(conexion, db_alias)

    @classmethod
    def _procesar_un_registro(  # pylint: disable=too-many-arguments
        cls,
        *,
        raw: Any,
        campos: list[IntegracionConexionCampo],
        conexion: IntegracionConexion,
        empresa_id: int,
        db_alias: str,
        secuencia: int,
        ejecucion: IntegracionEjecucion,
    ) -> IntegracionEjecucionItem:
        if isinstance(raw, dict):
            ref = str(raw.get("id") or raw.get("codigo") or secuencia)
        else:
            ref = str(secuencia)
        item = IntegracionEjecucionItem.objects.using(db_alias).create(
            ejecucion=ejecucion,
            secuencia=secuencia,
            referencia=ref[:120],
        )
        try:
            if not isinstance(raw, dict):
                raise IntegracionNegocioError(
                    "Registro origen debe ser objeto JSON",
                    code="INTEGRACION_MAPEO",
                )
            payload = IntegracionConexionMapeoService.mapear_registro(raw, campos)
            registro_id = IntegracionConexionPullAplicarService.aplicar(
                entidad=conexion.entidad,
                payload=payload,
                empresa_id=empresa_id,
                db_alias=db_alias,
                client_id=conexion.credencial_client_id,
                llave_idempotencia=f"pull-{ejecucion.id}-{secuencia}",
            )
            item.registro_id = registro_id
            item.accion = AccionEjecucionItemIntegracion.CREADO
            item.resultado = ResultadoEjecucionItemIntegracion.OK
        except IntegracionNegocioError as exc:
            item.resultado = ResultadoEjecucionItemIntegracion.RECHAZADO
            item.error_codigo = exc.code
            item.error_detalle = str(exc.message)[:4000]
            item.datos_origen = recortar_datos_origen(raw) or {}
        except Exception as exc:  # pylint: disable=broad-except
            item.resultado = ResultadoEjecucionItemIntegracion.FALLIDO
            item.error_codigo = "INTEGRACION_PULL"
            item.error_detalle = str(exc)[:4000]
            item.datos_origen = recortar_datos_origen(raw) or {}
        item.save(using=db_alias)
        return item

    @staticmethod
    def _leer_credenciales(destino: IntegracionConexionDestino) -> dict[str, Any]:
        if not destino.credenciales_cifradas:
            return {}
        return decrypt_credentials(destino.credenciales_cifradas)

    @staticmethod
    def _url_con_filtro(
        destino: IntegracionConexionDestino,
        cursor: dict[str, Any],
    ) -> str:
        url = construir_url(destino.url_base, destino.endpoint)
        plantilla = (destino.filtro_incremental or "").strip()
        if not plantilla:
            return url
        ultima = cursor.get("ultima_ejecucion") or cursor.get("updated_since") or ""
        return plantilla.format(
            ultima_ejecucion=ultima,
            updated_since=ultima,
            url=url,
        )


def bind_tenant_context_for_empresa_id(empresa_id: int) -> None:
    from ewoa.core.models.suscriptor import SuscriptorEmpresa

    empresa = SuscriptorEmpresa.objects.filter(pk=empresa_id).first()
    if empresa is None:
        raise IntegracionNegocioError(f"Empresa {empresa_id} no existe")
    bind_tenant_context_for_empresa(empresa)
