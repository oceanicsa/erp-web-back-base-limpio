"""Orquestación de preguntas al agente de soporte."""

from __future__ import annotations

import json
import logging
from typing import Any

from django.contrib.auth.models import AbstractUser
from django.utils import timezone

from ewoa.core.services.admin_api_soporte_ia_client import (
    get_soporte_ia_config,
    registrar_soporte_ia_pregunta,
)
from ewoa.soporte_ia.errors.errores_soporte_ia import SoporteIaConfigError
from ewoa.soporte_ia.models.conversacion import (
    SoporteIaConversacion,
    SoporteIaMensaje,
    SoporteIaRolMensaje,
)
from ewoa.soporte_ia.services.cupo_service import SoporteIaCupoService
from ewoa.soporte_ia.services.help_corpus_service import (
    listar_articulos,
    recuperar_top_k,
)
from ewoa.soporte_ia.services.intent_usuario_service import preparar_mensaje_usuario
from ewoa.soporte_ia.services.openrouter_client import completar_json
from ewoa.soporte_ia.services.rutas_catalogo import (
    asegurar_accion_navegacion,
    cargar_catalogo,
    filtrar_acciones_validas,
    resolver_route_key_desde_fuentes,
)

logger = logging.getLogger(__name__)


def _lineas_faqs(art: dict[str, Any]) -> list[str]:
    faqs = art.get("faqs")
    if not isinstance(faqs, list):
        return []
    lineas: list[str] = ["### Preguntas frecuentes"]
    for item in faqs[:8]:
        if not isinstance(item, dict):
            continue
        q = item.get("q")
        a = item.get("a")
        if q:
            lineas.append(f"- **{q}**")
        if a:
            lineas.append(f"  {a}")
    return lineas if len(lineas) > 1 else []


def _formatear_articulo(art: dict[str, Any]) -> str:
    mod = art.get("help_modules") or {}
    module_slug = mod.get("slug") if isinstance(mod, dict) else ""
    lineas = [
        f"## {art.get('title')}",
        f"module={module_slug} slug={art.get('slug')}",
        art.get("summary") or "",
        art.get("what_it_does") or "",
        art.get("how_to_get_there") or "",
        art.get("how_to_use") or "",
    ]
    lineas.extend(_lineas_faqs(art))
    return "\n".join(str(x) for x in lineas if x)


class SoporteIaChatService:
    @classmethod
    def obtener_o_crear_sesion(cls, user: AbstractUser) -> SoporteIaConversacion:
        sesion = (
            SoporteIaConversacion.objects.filter(usuario=user)
            .order_by("-updated_at")
            .first()
        )
        if sesion:
            return sesion
        return SoporteIaConversacion.objects.create(usuario=user)

    @classmethod
    def crear_nueva_sesion(cls, user: AbstractUser) -> SoporteIaConversacion:
        return SoporteIaConversacion.objects.create(usuario=user)

    @classmethod
    def listar_mensajes(cls, conversacion: SoporteIaConversacion) -> list[dict]:
        return [
            {
                "id": m.pk,
                "rol": m.rol,
                "contenido": m.contenido,
                "metadata": m.metadata,
                "created_at": m.created_at.isoformat(),
            }
            for m in conversacion.mensajes.order_by("created_at", "id")
        ]

    @classmethod
    def listar_historial(
        cls,
        user: AbstractUser,
        limite: int = 10,
    ) -> list[dict[str, Any]]:
        sesiones = SoporteIaConversacion.objects.filter(usuario=user).order_by(
            "-updated_at", "-id"
        )[:limite]
        items: list[dict[str, Any]] = []
        for sesion in sesiones:
            primero = (
                sesion.mensajes.filter(rol=SoporteIaRolMensaje.USER)
                .order_by("created_at", "id")
                .first()
            )
            preview = ""
            if primero:
                preview = primero.contenido.strip()
                if len(preview) > 120:
                    preview = f"{preview[:117]}..."
            items.append(
                {
                    "sesion_id": sesion.pk,
                    "preview": preview,
                    "updated_at": sesion.updated_at.isoformat(),
                }
            )
        return items

    @classmethod
    def procesar_mensaje(  # pylint: disable=too-many-locals
        cls,
        user: AbstractUser,
        conversacion: SoporteIaConversacion,
        mensaje: str,
    ) -> dict[str, Any]:
        texto = mensaje.strip()
        if not texto:
            raise ValueError("mensaje vacío")
        texto_busqueda, nota_intencion = preparar_mensaje_usuario(texto)

        SoporteIaCupoService.assert_puede_preguntar(user)
        cfg = get_soporte_ia_config()
        if not cfg:
            raise SoporteIaConfigError()

        empresa_id = int(user.empresa_id)
        reservado = False
        tokens_entrada = 0
        tokens_salida = 0

        try:
            SoporteIaCupoService.reservar(user)
            reservado = True

            articulos = listar_articulos(
                str(cfg.get("help_api_base_url") or ""),
                int(cfg.get("corpus_cache_segundos") or 900),
            )
            top_k = int(cfg.get("articulos_top_k") or 6)
            base_help = str(cfg.get("help_api_base_url") or "")
            relevantes = recuperar_top_k(
                texto_busqueda or texto,
                articulos,
                top_k,
                help_api_base_url=base_help,
            )

            fuentes = cfg.get("fuentes_complementarias") or []
            bloques = [_formatear_articulo(a) for a in relevantes]
            for f in fuentes:
                if isinstance(f, dict):
                    bloques.append(
                        f"### {f.get('titulo')}\n{f.get('contenido', '')}"
                    )

            catalogo = cargar_catalogo()
            route_keys = ", ".join(sorted(catalogo.keys()))

            prompt_sys = (cfg.get("prompt") or {}).get("contenido") or ""
            user_payload = {
                "pregunta_original": texto,
                "pregunta": texto_busqueda or texto,
                "nota_intencion": nota_intencion,
                "documentacion": "\n\n".join(bloques),
                "route_keys_validos": route_keys,
            }
            user_prompt = json.dumps(user_payload, ensure_ascii=False)

            parsed, tokens = completar_json(
                cfg,
                system_prompt=prompt_sys,
                user_prompt=user_prompt,
            )
            tokens_entrada = tokens["entrada"]
            tokens_salida = tokens["salida"]

            mensaje_txt = str(parsed.get("message") or "").strip()
            if not mensaje_txt:
                raise ValueError("Respuesta vacía del modelo.")

            sources = (
                parsed.get("sources")
                if isinstance(parsed.get("sources"), list)
                else []
            )
            route_key = resolver_route_key_desde_fuentes(
                relevantes,
                sources,
                pregunta=texto_busqueda or texto,
            )
            acciones_raw = parsed.get("actions")
            if not isinstance(acciones_raw, list):
                acciones_raw = []
            if route_key:
                acciones_raw = [
                    item
                    for item in acciones_raw
                    if isinstance(item, dict)
                    and str(item.get("route_key") or "").strip() == route_key
                ]
            acciones_raw = asegurar_accion_navegacion(
                acciones_raw,
                route_key,
            )
            acciones = filtrar_acciones_validas(acciones_raw)

            SoporteIaMensaje.objects.create(
                conversacion=conversacion,
                rol=SoporteIaRolMensaje.USER,
                contenido=texto,
            )
            meta = {"acciones": acciones, "fuentes": sources}
            msg_asistente = SoporteIaMensaje.objects.create(
                conversacion=conversacion,
                rol=SoporteIaRolMensaje.ASSISTANT,
                contenido=mensaje_txt,
                metadata=meta,
            )
            conversacion.updated_at = timezone.now()
            conversacion.save(update_fields=["updated_at"])

            registrar_soporte_ia_pregunta(
                empresa_id,
                iteraciones=1,
                tokens_entrada=tokens_entrada,
                tokens_salida=tokens_salida,
                auditoria={
                    "pregunta": texto[:4000],
                    "exito": True,
                    "counts_for_quota": True,
                    "tokens_entrada": tokens_entrada,
                    "tokens_salida": tokens_salida,
                    "respuesta_resumen": mensaje_txt[:500],
                },
            )
            reservado = False

            cupo = SoporteIaCupoService.estado(user)
            return {
                "mensaje": {
                    "id": msg_asistente.pk,
                    "rol": msg_asistente.rol,
                    "contenido": mensaje_txt,
                    "metadata": meta,
                    "created_at": msg_asistente.created_at.isoformat(),
                },
                "cupo": {
                    "activo": cupo.activo,
                    "limite_mensual": cupo.limite_mensual,
                    "consumo_mes": cupo.consumo_mes,
                    "restante": cupo.restante,
                    "agotado": cupo.agotado,
                },
            }
        except Exception:
            if reservado:
                SoporteIaCupoService.revertir(user)
            raise
