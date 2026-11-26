"""
Envío (salida): publica registros del ERP hacia API externa (POST).
"""

from __future__ import annotations

import json
import time
import uuid
from typing import Any

from django.utils import timezone

from ewoa.contabilidad.services.erp_pyme_firma_util import generar_firma_oc
from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.integraciones.models.conexion import (
    IntegracionConexion,
    MetodoIntegracionConexion,
    ModoIntegracionConexion,
)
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
from ewoa.integraciones.services.conexion_plantilla_util import (
    renderizar_plantilla_cuerpo,
)
from ewoa.integraciones.services.conexion_pull_service import (
    bind_tenant_context_for_empresa_id,
)
from ewoa.integraciones.services.conexion_respuesta_util import (
    empaquetar_respuesta_http,
    recortar_datos_origen,
)
from ewoa.integraciones.services.conexion_salida_carga_service import (
    cargar_registros_para_envio,
)
from ewoa.integraciones.services.integracion_http_externo_util import (
    auth_requests_tuple,
    cabeceras_destino_completas,
    construir_url,
    http_request_json,
)
from ewoa.integraciones.services.tenant_ejecucion import alias_bd_empresa
from ewoa.woocommerce.utils.credentials_crypto import decrypt_credentials

_LOTE_SIZE = 100


class IntegracionConexionEnvioService:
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
        if conexion.modo != ModoIntegracionConexion.SALIDA:
            raise IntegracionNegocioError("La conexión no es de modo salida")
        if conexion.metodo != MetodoIntegracionConexion.API:
            raise IntegracionNegocioError(
                "Envío a destino requiere metodo api",
                code="INTEGRACION_CONEXION",
            )
        destino = (
            IntegracionConexionDestino.objects.using(db_alias)
            .filter(conexion_id=conexion.id)
            .first()
        )
        if destino is None:
            raise IntegracionNegocioError("Falta configurar destino HTTP")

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
            registros = cargar_registros_para_envio(
                empresa_id=empresa_id,
                entidad=conexion.entidad,
                filtros=conexion.filtros_alcance,
                cursor=conexion.cursor,
                envio_alcance=conexion.envio_alcance,
            )
            cls._enviar_registros(
                conexion=conexion,
                destino=destino,
                ejecucion=ejecucion,
                registros=registros,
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
                "Error inesperado en envío de conexión",
                code="INTEGRACION_ENVIO",
            ) from exc
        return ejecucion

    @classmethod
    def _enviar_registros(  # pylint: disable=too-many-arguments
        cls,
        *,
        conexion: IntegracionConexion,
        destino: IntegracionConexionDestino,
        ejecucion: IntegracionEjecucion,
        registros: list[dict[str, Any]],
        db_alias: str,
    ) -> None:
        # pylint: disable=too-many-locals,too-many-statements
        creds = cls._leer_credenciales(destino)
        url = construir_url(destino.url_base, destino.endpoint)
        auth = auth_requests_tuple(destino.tipo_auth, creds)
        codigo_ej = f"EJ-{ejecucion.id:06d}"
        exitosos = 0
        fallidos = 0
        if not registros:
            ejecucion.total = 0
            ejecucion.exitosos = 0
            ejecucion.fallidos = 0
            ejecucion.fin = timezone.now()
            ejecucion.resultado = ResultadoEjecucionIntegracion.EXITOSA
            ejecucion.alcance = {"url": url, "registros": 0}
            ejecucion.save(using=db_alias)
            return

        chunks = [
            registros[i : i + _LOTE_SIZE] for i in range(0, len(registros), _LOTE_SIZE)
        ]
        total_lotes = len(chunks)
        secuencia = 0
        for num_lote, chunk in enumerate(chunks, start=1):
            cuerpo = cls._cuerpo_lote(
                conexion=conexion,
                destino=destino,
                chunk=chunk,
                num_lote=num_lote,
                total_lotes=total_lotes,
                codigo_ej=codigo_ej,
            )
            body_bytes = json.dumps(cuerpo, ensure_ascii=False).encode("utf-8")
            headers = cabeceras_destino_completas(destino, creds)
            headers.update(
                cls._cabeceras_oceanic(
                    destino=destino,
                    conexion_id=str(conexion.id),
                    codigo_ejecucion=codigo_ej,
                    num_lote=num_lote,
                    body_bytes=body_bytes,
                )
            )
            t0 = time.monotonic()
            status, respuesta = http_request_json(
                method=destino.metodo_http or "POST",
                url=url,
                headers=headers,
                auth=auth,
                json_body=cuerpo,
            )
            dur_ms = int((time.monotonic() - t0) * 1000)
            item = IntegracionEjecucionItem.objects.using(db_alias).create(
                ejecucion=ejecucion,
                secuencia=secuencia,
                referencia=f"lote-{num_lote}",
                duracion_ms=dur_ms,
                datos_origen=recortar_datos_origen(cuerpo) or {},
                respuesta_partner=empaquetar_respuesta_http(
                    status,
                    respuesta,
                    max_bytes=16384,
                ),
            )
            secuencia += 1
            if 200 <= status < 300:
                item.resultado = ResultadoEjecucionItemIntegracion.OK
                item.accion = AccionEjecucionItemIntegracion.ENVIADO
                exitosos += len(chunk)
            else:
                item.resultado = ResultadoEjecucionItemIntegracion.FALLIDO
                item.error_codigo = "INTEGRACION_DESTINO_4XX"
                item.error_detalle = f"HTTP {status}"
                fallidos += len(chunk)
            item.save(using=db_alias)

        ejecucion.total = len(registros)
        ejecucion.exitosos = exitosos
        ejecucion.fallidos = fallidos
        ejecucion.fin = timezone.now()
        ejecucion.alcance = {"url": url, "registros": len(registros)}
        if fallidos and exitosos:
            ejecucion.resultado = ResultadoEjecucionIntegracion.PARCIAL
        elif fallidos:
            ejecucion.resultado = ResultadoEjecucionIntegracion.FALLIDA
        else:
            ejecucion.resultado = ResultadoEjecucionIntegracion.EXITOSA
        ejecucion.save(using=db_alias)
        if exitosos and not fallidos:
            persistir_cursor_incremental(conexion, db_alias)

    @staticmethod
    def _cuerpo_lote(  # pylint: disable=too-many-arguments
        *,
        conexion: IntegracionConexion,
        destino: IntegracionConexionDestino,
        chunk: list[Any],
        num_lote: int,
        total_lotes: int,
        codigo_ej: str,
    ) -> Any:
        schema = conexion.esquema_version or f"{conexion.entidad}.v1"
        formato = (destino.formato_cuerpo or "oceanic").strip().lower()
        if formato in ("plantilla", "custom", "json_plantilla"):
            variables = {
                "entidad": conexion.entidad,
                "schema_version": schema,
                "schemaVersion": schema,
                "lote": num_lote,
                "total_lotes": total_lotes,
                "totalLotes": total_lotes,
                "data": chunk,
                "ejecucion_codigo": codigo_ej,
                "ejecucionCodigo": codigo_ej,
            }
            return renderizar_plantilla_cuerpo(
                destino.plantilla_cuerpo or {},
                variables=variables,
            )
        return {
            "entidad": conexion.entidad,
            "schemaVersion": schema,
            "lote": num_lote,
            "totalLotes": total_lotes,
            "data": chunk,
        }

    @staticmethod
    def _cabeceras_oceanic(
        *,
        destino: IntegracionConexionDestino,
        conexion_id: str,
        codigo_ejecucion: str,
        num_lote: int,
        body_bytes: bytes,
    ) -> dict[str, str]:
        ts = str(int(time.time()))
        headers = {
            "Content-Type": "application/json",
            "X-OC-Conexion": conexion_id,
            "X-OC-Ejecucion": codigo_ejecucion,
            "X-OC-Timestamp": ts,
            "Idempotency-Key": f"{codigo_ejecucion}-lote-{num_lote:04d}",
        }
        if destino.secreto_firma_cifrado:
            secret = decrypt_credentials(destino.secreto_firma_cifrado).get("secret")
            if secret:
                material = f"{ts}.{body_bytes.decode('utf-8')}"
                headers["X-OC-Firma"] = generar_firma_oc(material, str(secret))
        return headers

    @staticmethod
    def _leer_credenciales(destino: IntegracionConexionDestino) -> dict[str, Any]:
        if not destino.credenciales_cifradas:
            return {}
        return decrypt_credentials(destino.credenciales_cifradas)
