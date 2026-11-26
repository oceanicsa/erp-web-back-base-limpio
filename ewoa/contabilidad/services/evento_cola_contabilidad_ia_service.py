"""
Resultado de negocio (IA / parametrización) para eventos de cola contabilidad.
"""

# pylint: disable=too-many-arguments,too-many-locals

from __future__ import annotations

from typing import Any

from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    ORIGEN_CXC,
    ORIGEN_CXP,
    ORIGEN_INVENTORY,
    ORIGEN_POS,
    TIPO_RECIBO_POS_EGRESO,
    TIPO_RECIBO_POS_INGRESO,
)
from ewoa.contabilidad.models.contabilidad_ia_auditoria import ContabilidadIaAuditoria
from ewoa.contabilidad.models.contabilidad_ia_por_revisar import (
    ContabilidadIaPorRevisar,
)
from ewoa.contabilidad.models.contabilidad_metodo_ia import ContabilidadMetodoIa
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.services.contabilidad_ia_mensaje_por_revisar import (
    es_fallo_sin_propuesta_automatica,
    resumen_corto_para_lista,
)
from ewoa.core.models.evento_cola import EventoCola
from ewoa.cxc.models.recibo import ReciboCaja
from ewoa.cxp.models.egreso_pago import EgresoPago
from ewoa.inventory.models.documentos import (
    Documento,
    EstadoInterfazContabilidadChoices,
)
from ewoa.pos.models.recibos_ingreso_egreso import PosReciboEgreso, PosReciboIngreso

_ORIGEN_AUDITORIA = {
    ORIGEN_INVENTORY: "inventario",
    ORIGEN_CXC: "cxc",
    ORIGEN_CXP: "cxp",
    ORIGEN_POS: "pos",
}

_VACIO: dict[str, Any] = {
    "codigo": "no_aplica",
    "etiqueta": "—",
    "resumen": "",
    "detalle": {},
}


class EventoColaContabilidadIaService:
    @classmethod
    def vacio(cls) -> dict[str, Any]:
        return dict(_VACIO)

    @classmethod
    def resolver_mapa(cls, eventos: list[EventoCola]) -> dict[int, dict[str, Any]]:
        if not eventos:
            return {}
        metodo = ContabilidadMetodoIa.obtener_o_crear().metodo
        refs_inv = cls._refs_por_origen(eventos, ORIGEN_INVENTORY)
        refs_cxc = cls._refs_por_origen(eventos, ORIGEN_CXC)
        refs_cxp = cls._refs_por_origen(eventos, ORIGEN_CXP)
        refs_pos_ing, refs_pos_egr = cls._refs_pos_por_tipo_recibo(eventos)
        refs_pos_union = sorted(set(refs_pos_ing) | set(refs_pos_egr))

        docs = Documento.objects.in_bulk(refs_inv) if refs_inv else {}
        recibos = ReciboCaja.objects.in_bulk(refs_cxc) if refs_cxc else {}
        egresos = EgresoPago.objects.in_bulk(refs_cxp) if refs_cxp else {}
        pos_ingresos = (
            PosReciboIngreso.objects.in_bulk(refs_pos_ing) if refs_pos_ing else {}
        )
        pos_egresos = (
            PosReciboEgreso.objects.in_bulk(refs_pos_egr) if refs_pos_egr else {}
        )

        cts_inv = cls._map_ct_inventario(refs_inv)
        cts_cxc = cls._map_ct_recibo_cxc(refs_cxc)
        cts_cxp = cls._map_ct_egreso_cxp(refs_cxp)
        cts_pos_ing = cls._map_ct_pos_recibo_ingreso(refs_pos_ing)
        cts_pos_egr = cls._map_ct_pos_recibo_egreso(refs_pos_egr)

        audits = cls._map_ultima_auditoria(refs_inv, "inventario")
        audits.update(cls._map_ultima_auditoria(refs_cxc, "cxc"))
        audits.update(cls._map_ultima_auditoria(refs_cxp, "cxp"))
        audits.update(cls._map_ultima_auditoria(refs_pos_union, "pos"))

        colas = cls._map_cola_abierta(refs_inv, "inventario")
        colas.update(cls._map_cola_abierta(refs_cxc, "cxc"))
        colas.update(cls._map_cola_abierta(refs_cxp, "cxp"))
        colas.update(cls._map_cola_abierta(refs_pos_union, "pos"))

        out: dict[int, dict[str, Any]] = {}
        for ev in eventos:
            out[ev.pk] = cls._resolver_uno(
                ev,
                metodo=metodo,
                docs=docs,
                recibos=recibos,
                egresos=egresos,
                pos_ingresos=pos_ingresos,
                pos_egresos=pos_egresos,
                cts_inv=cts_inv,
                cts_cxc=cts_cxc,
                cts_cxp=cts_cxp,
                cts_pos_ing=cts_pos_ing,
                cts_pos_egr=cts_pos_egr,
                audits=audits,
                colas=colas,
            )
        return out

    @staticmethod
    def _refs_por_origen(eventos: list[EventoCola], origen: str) -> list[int]:
        ids: list[int] = []
        for ev in eventos:
            if ev.event_type != EVENT_CONTABILIZAR_DOCUMENTO:
                continue
            if ev.origen != origen or not ev.referencia_id:
                continue
            ids.append(int(ev.referencia_id))
        return ids

    @classmethod
    def _refs_pos_por_tipo_recibo(
        cls, eventos: list[EventoCola]
    ) -> tuple[list[int], list[int]]:
        ingreso_ids: list[int] = []
        egreso_ids: list[int] = []
        sin_tipo: list[int] = []
        for ev in eventos:
            if ev.event_type != EVENT_CONTABILIZAR_DOCUMENTO:
                continue
            if ev.origen != ORIGEN_POS or not ev.referencia_id:
                continue
            ref_int = int(ev.referencia_id)
            tipo = cls._tipo_recibo_pos_desde_evento(ev)
            if tipo == TIPO_RECIBO_POS_INGRESO:
                ingreso_ids.append(ref_int)
            elif tipo == TIPO_RECIBO_POS_EGRESO:
                egreso_ids.append(ref_int)
            else:
                sin_tipo.append(ref_int)
        if sin_tipo:
            ingreso_ids.extend(sin_tipo)
            egreso_ids.extend(sin_tipo)
        return ingreso_ids, egreso_ids

    @staticmethod
    def _tipo_recibo_pos_desde_evento(evento: EventoCola) -> str | None:
        payload = evento.payload if isinstance(evento.payload, dict) else {}
        raw = payload.get("tipo_recibo_pos")
        if raw in (TIPO_RECIBO_POS_INGRESO, TIPO_RECIBO_POS_EGRESO):
            return str(raw)
        return None

    @staticmethod
    def _map_ct_por_campo_origen(
        ids: list[int],
        campo_fk: str,
    ) -> dict[int, DocumentoCt]:
        if not ids:
            return {}
        filas = DocumentoCt.objects.filter(
            **{f"{campo_fk}__in": ids},
        ).order_by(campo_fk, "-id")
        out: dict[int, DocumentoCt] = {}
        for ct in filas:
            origen_pk = getattr(ct, f"{campo_fk}_id", None)
            if origen_pk is not None and int(origen_pk) not in out:
                out[int(origen_pk)] = ct
        return out

    @classmethod
    def _map_ct_inventario(cls, doc_ids: list[int]) -> dict[int, DocumentoCt]:
        return cls._map_ct_por_campo_origen(doc_ids, "documento_inv_origen")

    @classmethod
    def _map_ct_recibo_cxc(cls, recibo_ids: list[int]) -> dict[int, DocumentoCt]:
        return cls._map_ct_por_campo_origen(recibo_ids, "recibo_origen")

    @classmethod
    def _map_ct_egreso_cxp(cls, egreso_ids: list[int]) -> dict[int, DocumentoCt]:
        return cls._map_ct_por_campo_origen(egreso_ids, "comp_egreso_origen")

    @classmethod
    def _map_ct_pos_recibo_ingreso(
        cls, recibo_ids: list[int]
    ) -> dict[int, DocumentoCt]:
        return cls._map_ct_por_campo_origen(recibo_ids, "pos_recibo_ingreso_origen")

    @classmethod
    def _map_ct_pos_recibo_egreso(cls, recibo_ids: list[int]) -> dict[int, DocumentoCt]:
        return cls._map_ct_por_campo_origen(recibo_ids, "pos_recibo_egreso_origen")

    @staticmethod
    def _map_ultima_auditoria(
        doc_ids: list[int],
        origen_aud: str,
    ) -> dict[int, ContabilidadIaAuditoria]:
        if not doc_ids:
            return {}
        filas = ContabilidadIaAuditoria.objects.filter(
            origen=origen_aud,
            documento_inv_id__in=doc_ids,
        ).order_by("documento_inv_id", "-created_at")
        out: dict[int, ContabilidadIaAuditoria] = {}
        for row in filas:
            if row.documento_inv_id not in out:
                out[int(row.documento_inv_id)] = row
        return out

    @staticmethod
    def _map_cola_abierta(
        doc_ids: list[int],
        origen_cola: str,
    ) -> dict[int, ContabilidadIaPorRevisar]:
        if not doc_ids:
            return {}
        filas = ContabilidadIaPorRevisar.objects.filter(
            origen=origen_cola,
            documento_id__in=doc_ids,
            resuelto=False,
        )
        return {int(f.documento_id): f for f in filas}

    @classmethod
    def _resolver_uno(
        cls,
        evento: EventoCola,
        *,
        metodo: str,
        docs: dict[int, Documento],
        recibos: dict[int, ReciboCaja],
        egresos: dict[int, EgresoPago],
        pos_ingresos: dict[int, PosReciboIngreso],
        pos_egresos: dict[int, PosReciboEgreso],
        cts_inv: dict[int, DocumentoCt],
        cts_cxc: dict[int, DocumentoCt],
        cts_cxp: dict[int, DocumentoCt],
        cts_pos_ing: dict[int, DocumentoCt],
        cts_pos_egr: dict[int, DocumentoCt],
        audits: dict[int, ContabilidadIaAuditoria],
        colas: dict[int, ContabilidadIaPorRevisar],
    ) -> dict[str, Any]:
        if evento.event_type != EVENT_CONTABILIZAR_DOCUMENTO:
            return cls.vacio()
        ref = evento.referencia_id
        if not ref:
            return cls.vacio()
        ref_int = int(ref)
        origen_aud = _ORIGEN_AUDITORIA.get(evento.origen or "")
        if not origen_aud:
            return cls.vacio()

        origen = evento.origen or ""
        doc = docs.get(ref_int) if origen == ORIGEN_INVENTORY else None
        recibo = recibos.get(ref_int) if origen == ORIGEN_CXC else None
        egreso = egresos.get(ref_int) if origen == ORIGEN_CXP else None
        pos_recibo, ct = cls._resolver_pos_recibo_y_ct(
            evento,
            ref_int=ref_int,
            pos_ingresos=pos_ingresos,
            pos_egresos=pos_egresos,
            cts_pos_ing=cts_pos_ing,
            cts_pos_egr=cts_pos_egr,
        )

        estado_val = cls._estado_interfaz_valor(doc, recibo, egreso, pos_recibo)
        estado_interfaz = cls._estado_interfaz_label(estado_val)

        audit = audits.get(ref_int)
        cola = colas.get(ref_int)

        if ct is None:
            if origen == ORIGEN_INVENTORY:
                ct = cts_inv.get(ref_int)
            elif origen == ORIGEN_CXC:
                ct = cts_cxc.get(ref_int)
            elif origen == ORIGEN_CXP:
                ct = cts_cxp.get(ref_int)

        detalle = cls._armar_detalle(
            metodo=metodo,
            estado_interfaz=estado_interfaz,
            audit=audit,
            cola=cola,
            documento_ct_id=ct.pk if ct else None,
        )

        if metodo != "ia":
            codigo, etiqueta = cls._codigo_parametrizacion(ct, estado_val=estado_val)
            resumen = cls._resumen_parametrizacion(codigo, ct, estado_interfaz)
            return {
                "codigo": codigo,
                "etiqueta": etiqueta,
                "resumen": resumen,
                "detalle": detalle,
            }

        codigo, etiqueta, resumen = cls._codigo_ia(
            estado_val=estado_val,
            audit=audit,
            cola=cola,
            ct=ct,
            detalle=detalle,
        )
        return {
            "codigo": codigo,
            "etiqueta": etiqueta,
            "resumen": resumen,
            "detalle": detalle,
        }

    @classmethod
    def _resolver_pos_recibo_y_ct(
        cls,
        evento: EventoCola,
        *,
        ref_int: int,
        pos_ingresos: dict[int, PosReciboIngreso],
        pos_egresos: dict[int, PosReciboEgreso],
        cts_pos_ing: dict[int, DocumentoCt],
        cts_pos_egr: dict[int, DocumentoCt],
    ) -> tuple[PosReciboIngreso | PosReciboEgreso | None, DocumentoCt | None]:
        if evento.origen != ORIGEN_POS:
            return None, None
        tipo = cls._tipo_recibo_pos_desde_evento(evento)
        if tipo == TIPO_RECIBO_POS_INGRESO:
            rec = pos_ingresos.get(ref_int)
            return rec, cts_pos_ing.get(ref_int)
        if tipo == TIPO_RECIBO_POS_EGRESO:
            rec = pos_egresos.get(ref_int)
            return rec, cts_pos_egr.get(ref_int)
        rec_ing = pos_ingresos.get(ref_int)
        if rec_ing is not None:
            return rec_ing, cts_pos_ing.get(ref_int)
        rec_egr = pos_egresos.get(ref_int)
        if rec_egr is not None:
            return rec_egr, cts_pos_egr.get(ref_int)
        return None, None

    @staticmethod
    def _estado_interfaz_valor(
        doc: Documento | None,
        recibo: ReciboCaja | None,
        egreso: EgresoPago | None,
        pos_recibo: PosReciboIngreso | PosReciboEgreso | None = None,
    ) -> int | None:
        fuente = doc or recibo or egreso or pos_recibo
        if fuente is None:
            return None
        return int(fuente.estado_interfaz_contabilidad)

    @staticmethod
    def _estado_interfaz_label(estado_val: int | None) -> str:
        if estado_val is None:
            return ""
        try:
            return str(EstadoInterfazContabilidadChoices(estado_val).label)
        except (ValueError, TypeError):
            return str(estado_val)

    @staticmethod
    def _extraer_json_ia(audit: ContabilidadIaAuditoria | None) -> dict[str, Any]:
        if audit is None:
            return {}
        raw = audit.respuesta_json or {}
        if not isinstance(raw, dict):
            return {}
        return raw

    @classmethod
    def _armar_detalle(
        cls,
        *,
        metodo: str,
        estado_interfaz: str,
        audit: ContabilidadIaAuditoria | None,
        cola: ContabilidadIaPorRevisar | None,
        documento_ct_id: int | None,
    ) -> dict[str, Any]:
        raw = cls._extraer_json_ia(audit)
        conf = raw.get("confianza_global")
        conf_f: float | None = None
        if conf is not None:
            try:
                conf_f = float(conf)
            except (TypeError, ValueError):
                conf_f = None
        pregunta = raw.get("pregunta_al_contador")
        if cola and cola.pregunta_al_contador:
            pregunta = cola.pregunta_al_contador
        return {
            "metodo": metodo,
            "estado_interfaz": estado_interfaz,
            "documento_ct_id": documento_ct_id,
            "modelo": audit.modelo if audit else "",
            "prompt_version": audit.prompt_version if audit else "",
            "tokens_entrada": int(audit.tokens_entrada) if audit else 0,
            "tokens_salida": int(audit.tokens_salida) if audit else 0,
            "iteraciones": int(audit.iteraciones) if audit else 0,
            "exito_auditoria": bool(audit.exito) if audit else None,
            "confianza_global": conf_f,
            "confianza_pct": round(conf_f * 100, 1) if conf_f is not None else None,
            "pregunta_al_contador": pregunta or "",
            "por_revisar_estado": cola.estado if cola else "",
            "nota_cola_completado": (
                "«Completado» significa que el sistema ya procesó el evento. "
                "Abajo verá si quedó contabilizado o si debe revisar el asiento."
            ),
        }

    @staticmethod
    def _esta_interfazado(estado_val: int | None) -> bool:
        return estado_val == EstadoInterfazContabilidadChoices.INTERFAZADO

    @staticmethod
    def _codigo_parametrizacion(
        ct: DocumentoCt | None,
        *,
        estado_val: int | None,
    ) -> tuple[str, str]:
        if ct is not None:
            return "contabilizado_parametrizacion", "Contabilizado (reglas)"
        if EventoColaContabilidadIaService._esta_interfazado(estado_val):
            return "contabilizado_parametrizacion", "Contabilizado (reglas)"
        return "no_contabilizado", "No contabilizado"

    @staticmethod
    def _resumen_parametrizacion(
        codigo: str,
        ct: DocumentoCt | None,
        estado_interfaz: str,
    ) -> str:
        if ct is not None:
            return f"Asiento CT #{ct.pk}"
        if codigo == "no_contabilizado" and estado_interfaz:
            return estado_interfaz
        return ""

    @classmethod
    def _codigo_ia(
        cls,
        *,
        estado_val: int | None,
        audit: ContabilidadIaAuditoria | None,
        cola: ContabilidadIaPorRevisar | None,
        ct: DocumentoCt | None,
        detalle: dict[str, Any],
    ) -> tuple[str, str, str]:
        if audit and audit.exito and ct is not None:
            pct = detalle.get("confianza_pct")
            suf = f" · {pct}%" if pct is not None else ""
            return (
                "contabilizado_ia",
                "Contabilizado con IA",
                f"CT #{ct.pk}{suf}",
            )
        if cola is not None:
            pre = (cola.pregunta_al_contador or "").strip()
            if es_fallo_sin_propuesta_automatica(pre):
                cod = "sin_propuesta_ia"
                etiq = "IA sin asiento automático"
            else:
                cod = "por_revisar"
                etiq = "IA pendiente de revisión"
            res = resumen_corto_para_lista(pre) if pre else str(cola.estado)
            return cod, etiq, res
        if cls._esta_interfazado(estado_val):
            if ct is not None:
                return (
                    "contabilizado_parametrizacion",
                    "Interfazado (reglas)",
                    f"Asiento CT #{ct.pk}",
                )
            return (
                "contabilizado_parametrizacion",
                "Interfazado (sin auditoría IA)",
                "Sin fila en auditoría IA",
            )
        return (
            "no_contabilizado",
            "No contabilizado",
            detalle.get("estado_interfaz") or "Pendiente",
        )
