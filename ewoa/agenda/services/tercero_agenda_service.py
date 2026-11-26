from __future__ import annotations

import re
from typing import Any, Dict, Optional

from django.contrib.auth.models import AbstractUser
from django.db import connection, transaction
from django.db.models import Q
from django.db.utils import ProgrammingError

from ewoa.agenda.constants import CitaEstadoChoices
from ewoa.agenda.models import Cita
from ewoa.common.models.tercero import Tercero, TerceroTelefono, TipoDeIdentificacion


def _normalizar_documento(valor: str) -> str:
    return re.sub(r"\D", "", (valor or "").strip())


_CLIENTE_FORM_KEYS = (
    "tipo_identificacion_id",
    "tipo_identificacion",
    "documento_identidad",
    "numero_documento",
    "identificacion",
    "nombre",
    "apellido",
    "primer_nombre",
    "primerNombre",
    "segundo_nombre",
    "correo",
    "email",
    "celular",
    "telefono",
    "ciudad_id",
    "ciudad",
    "direccion",
    "telefono_fijo",
    "fecha_nacimiento",
    "observacion_pedido",
    "razon_social",
    "nombre_completo",
)


class AgendaTerceroService:
    @classmethod
    def _solo_datos_cliente(cls, data: Dict[str, Any]) -> Dict[str, Any]:
        return {k: data[k] for k in _CLIENTE_FORM_KEYS if k in data}

    @classmethod
    def _normalizar_payload_cliente(cls, data: Dict[str, Any]) -> Dict[str, Any]:
        out = dict(data)
        doc = (
            out.get("documento_identidad")
            or out.get("numero_documento")
            or out.get("identificacion")
            or ""
        )
        doc = str(doc).strip()
        if doc:
            doc_norm = _normalizar_documento(doc) or doc
            out["numero_documento"] = doc_norm
            out["identificacion"] = doc_norm
            out["documento_identidad"] = doc_norm
        if not out.get("correo") and out.get("email"):
            out["correo"] = out["email"]
        nombre = str(out.get("nombre") or "").strip()
        primer = str(out.get("primer_nombre") or out.get("primerNombre") or "").strip()
        apellido = str(out.get("apellido") or "").strip()
        if nombre and not primer:
            out["primer_nombre"] = nombre.split()[0][:60]
        elif primer and not nombre:
            out["nombre"] = f"{primer} {apellido}".strip()
        return out

    @classmethod
    def _nombre_completo_desde_formulario(cls, data: Dict[str, Any]) -> str:
        nombre = str(data.get("nombre") or "").strip()
        if nombre:
            return nombre[:250]
        partes = []
        for key in ("primer_nombre", "primerNombre", "apellido"):
            val = str(data.get(key) or "").strip()
            if val:
                partes.append(val)
        return " ".join(partes)[:250]

    @classmethod
    def _aplicar_nombre_tercero(cls, tercero: Tercero, data: Dict[str, Any]) -> None:
        nombre = cls._nombre_completo_desde_formulario(data)
        if not nombre:
            return
        actual = (tercero.descripcion or "").strip()
        if actual == nombre:
            return
        if not actual or actual == tercero.identificacion:
            tercero.descripcion = nombre
            tercero.save(update_fields=["descripcion"])
            return
        partes = nombre.split()
        if partes and partes[0] not in actual:
            tercero.descripcion = nombre
            tercero.save(update_fields=["descripcion"])

    @classmethod
    def actor_para_crear(cls, user: Optional[AbstractUser]) -> AbstractUser:
        """Usuario auditoría tercero (QR).

        Llamar fuera de atomic tenant.
        """
        return cls._actor_crear_tercero(user)

    @classmethod
    def _actor_crear_tercero(cls, user: Optional[AbstractUser]) -> AbstractUser:
        from ewoa.core.middleware import get_current_empresa
        from ewoa.pos_qr.services.qr_actor import get_qr_service_user

        if user is not None and getattr(user, "is_authenticated", False):
            return user
        empresa = get_current_empresa()
        if not empresa:
            raise ValueError("Sin empresa en contexto")
        return get_qr_service_user(empresa_id=empresa.id)

    @classmethod
    def _marcar_whatsapp_celular(cls, tercero: Tercero, celular: str) -> None:
        limpio = (celular or "").strip()
        if not limpio:
            return
        row = TerceroTelefono.objects.filter(tercero=tercero, telefono=limpio).first()
        if row:
            if not row.es_whatsapp:
                row.es_whatsapp = True
                row.save(update_fields=["es_whatsapp"])
            return
        TerceroTelefono.objects.create(
            tercero=tercero,
            telefono=limpio,
            es_whatsapp=True,
            etiqueta="Principal",
        )

    @classmethod
    def resolver_desde_formulario(
        cls,
        data: Dict[str, Any],
        *,
        user: Optional[AbstractUser] = None,
        actor: Optional[AbstractUser] = None,
    ) -> Tercero:
        """
        Mismo esquema que checkout tienda virtual: usa o crea tercero.
        """
        # pylint: disable=protected-access
        from ewoa.facturacion_qr.services.facturacion_qr_tercero_service import (
            FacturacionQrTerceroService,
        )

        payload = cls._normalizar_payload_cliente(cls._solo_datos_cliente(data))
        FacturacionQrTerceroService._validar_campos_opcionales(payload)
        if actor is None:
            actor = cls._actor_crear_tercero(user)
        tercero = FacturacionQrTerceroService.resolve_or_create(
            actor, payload, solo_documento=True
        )
        doc_esperado = _normalizar_documento(
            str(
                payload.get("documento_identidad")
                or payload.get("numero_documento")
                or ""
            )
        )
        if doc_esperado:
            doc_tercero = _normalizar_documento(tercero.identificacion or "")
            if doc_tercero != doc_esperado:
                raise ValueError(
                    "El cliente creado no coincide con el documento indicado."
                )
        cls._aplicar_nombre_tercero(tercero, payload)
        cls._sincronizar_tercero_existente(tercero, payload)
        celular = str(payload.get("celular") or payload.get("telefono") or "").strip()
        cls._marcar_whatsapp_celular(tercero, celular)
        return tercero

    @classmethod
    def _celular_principal(cls, tercero: Tercero) -> Optional[str]:
        cel = (
            TerceroTelefono.objects.filter(tercero=tercero, es_whatsapp=True)
            .order_by("id")
            .values_list("telefono", flat=True)
            .first()
        )
        if cel:
            return str(cel)
        cel = (
            TerceroTelefono.objects.filter(tercero=tercero)
            .order_by("id")
            .values_list("telefono", flat=True)
            .first()
        )
        return str(cel) if cel else None

    @classmethod
    def _filtro_citas_por_documento(cls, documento: str):
        raw = (documento or "").strip()
        limpio = _normalizar_documento(raw)
        if not limpio and not raw:
            return Cita.objects.none()
        cond = Q()
        if limpio:
            cond |= Q(documento_identidad=limpio)
        if raw and raw != limpio:
            cond |= Q(documento_identidad=raw)
        return Cita.objects.filter(cond)

    @classmethod
    def _tercero_desde_citas(cls, documento: str) -> Optional[Tercero]:
        cita = (
            cls._filtro_citas_por_documento(documento)
            .exclude(tercero_id__isnull=True)
            .select_related("tercero")
            .order_by("-inicio")
            .first()
        )
        if cita and cita.tercero_id:
            return cita.tercero
        return None

    @classmethod
    def _tercero_por_digitos_identificacion(cls, limpio: str) -> Optional[Tercero]:
        if not limpio:
            return None
        if connection.vendor == "postgresql":
            return Tercero.objects.extra(
                where=["regexp_replace(identificacion, '[^0-9]', '', 'g') = %s"],
                params=[limpio],
            ).first()
        inicio = max(limpio[:-10], "") if len(limpio) > 10 else limpio
        filtro = Q(identificacion__icontains=limpio)
        if inicio and inicio != limpio:
            filtro |= Q(identificacion__icontains=inicio)
        candidatos = Tercero.objects.filter(filtro)[:200]
        for tercero in candidatos:
            if _normalizar_documento(tercero.identificacion or "") == limpio:
                return tercero
        return None

    @classmethod
    def buscar_por_documento(cls, documento: str) -> Optional[Tercero]:
        raw = (documento or "").strip()
        limpio = _normalizar_documento(raw)
        if not limpio:
            return None
        tercero = Tercero.objects.filter(identificacion=limpio).first()
        if tercero:
            return tercero
        if raw and raw != limpio:
            tercero = Tercero.objects.filter(identificacion=raw).first()
            if tercero:
                return tercero
        tercero = Tercero.objects.filter(identificacion__iexact=limpio).first()
        if tercero:
            return tercero
        tercero = cls._tercero_por_digitos_identificacion(limpio)
        if tercero:
            return tercero
        return cls._tercero_desde_citas(documento)

    @classmethod
    def _sincronizar_tercero_existente(
        cls, tercero: Tercero, data: Dict[str, Any]
    ) -> None:
        update_fields: list[str] = []
        ciudad_id = data.get("ciudad_id") or data.get("ciudad")
        if ciudad_id:
            cid = int(ciudad_id)
            if tercero.ciudad_id != cid:
                tercero.ciudad_id = cid
                update_fields.append("ciudad")
        tipo_id = data.get("tipo_identificacion_id") or data.get("tipo_identificacion")
        if tipo_id:
            tid = int(tipo_id)
            if tercero.tipo_identificacion_id != tid:
                tercero.tipo_identificacion_id = tid
                update_fields.append("tipo_identificacion")
        if update_fields:
            tercero.save(update_fields=update_fields)

    @classmethod
    @transaction.atomic
    def obtener_o_crear_ligero(cls, *, documento: str, celular: str) -> Tercero:
        limpio = _normalizar_documento(documento)
        existente = cls.buscar_por_documento(limpio)
        if existente:
            return existente
        tipo = TipoDeIdentificacion.objects.order_by("id").first()
        if not tipo:
            raise ValueError("Sin tipos de identificación en catálogo")
        tercero = Tercero.objects.create(
            identificacion=limpio[:20],
            tipo_identificacion=tipo,
            es_cliente=True,
        )
        if celular:
            TerceroTelefono.objects.create(
                tercero=tercero,
                telefono=celular.strip(),
                es_whatsapp=True,
            )
        return tercero

    @classmethod
    def _ciudad_resumen(cls, tercero: Tercero) -> tuple[Optional[int], Optional[str]]:
        if not tercero.ciudad_id:
            return None, None
        ciudad = (
            getattr(tercero, "ciudad", None) if hasattr(tercero, "ciudad_id") else None
        )
        if ciudad is None:
            from ewoa.common.models.pais import Ciudad

            ciudad = (
                Ciudad.objects.select_related("region")
                .filter(pk=tercero.ciudad_id)
                .first()
            )
        elif not getattr(getattr(ciudad, "region", None), "descripcion", None):
            from ewoa.common.models.pais import Ciudad

            ciudad = (
                Ciudad.objects.select_related("region")
                .filter(pk=tercero.ciudad_id)
                .first()
            )
        if not ciudad:
            return tercero.ciudad_id, None
        region = ""
        if ciudad.region_id and ciudad.region:
            region = str(ciudad.region.descripcion)
        desc = str(ciudad.descripcion)
        if region:
            desc = f"{desc}, {region}"
        return tercero.ciudad_id, desc

    @classmethod
    def _conteo_visitas_documento(cls, documento: str) -> tuple[int, int]:
        try:
            base = cls._filtro_citas_por_documento(documento)
            visitas = base.filter(
                estado__in=(
                    CitaEstadoChoices.PAGADA,
                    CitaEstadoChoices.ATENDIDA,
                    CitaEstadoChoices.EN_ATENCION,
                ),
            ).count()
            inasistencias = base.filter(
                estado=CitaEstadoChoices.NO_ASISTIO,
            ).count()
            return visitas, inasistencias
        except ProgrammingError:
            return 0, 0

    @classmethod
    def _conteo_visitas(cls, tercero_id: int) -> tuple[int, int]:
        try:
            visitas = Cita.objects.filter(
                tercero_id=tercero_id,
                estado__in=(
                    CitaEstadoChoices.PAGADA,
                    CitaEstadoChoices.ATENDIDA,
                    CitaEstadoChoices.EN_ATENCION,
                ),
            ).count()
            inasistencias = Cita.objects.filter(
                tercero_id=tercero_id,
                estado=CitaEstadoChoices.NO_ASISTIO,
            ).count()
            return visitas, inasistencias
        except ProgrammingError:
            return 0, 0

    @classmethod
    def _resumen_desde_tercero(cls, tercero: Tercero) -> Dict[str, Any]:
        correo = (
            tercero.emails_tercero.order_by("-envio_factura_electronica", "id")
            .values_list("email", flat=True)
            .first()
        )
        visitas, inasistencias = cls._conteo_visitas(tercero.id)
        ciudad_id, ciudad_desc = cls._ciudad_resumen(tercero)
        return {
            "encontrado": True,
            "tercero_id": tercero.id,
            "nombre": tercero.descripcion,
            "correo": correo,
            "celular": cls._celular_principal(tercero),
            "ciudad_id": ciudad_id,
            "ciudad_descripcion": ciudad_desc,
            "tipo_identificacion_id": tercero.tipo_identificacion_id,
            "visitas": visitas,
            "inasistencias": inasistencias,
        }

    @classmethod
    def resumen_cliente(
        cls, tercero: Optional[Tercero], documento: str
    ) -> Dict[str, Any]:
        if not tercero:
            tercero = cls._tercero_desde_citas(documento)
        if tercero:
            return cls._resumen_desde_tercero(tercero)

        ultima = cls._filtro_citas_por_documento(documento).order_by("-inicio").first()
        if ultima:
            visitas, inasistencias = cls._conteo_visitas_documento(documento)
            tercero_cita = ultima.tercero if ultima.tercero_id else None
            correo = None
            nombre = None
            ciudad_id = None
            ciudad_desc = None
            tipo_id = None
            if tercero_cita:
                nombre = tercero_cita.descripcion
                tipo_id = tercero_cita.tipo_identificacion_id
                correo = (
                    tercero_cita.emails_tercero.order_by(
                        "-envio_factura_electronica", "id"
                    )
                    .values_list("email", flat=True)
                    .first()
                )
                ciudad_id, ciudad_desc = cls._ciudad_resumen(tercero_cita)
            celular = (ultima.celular or "").strip() or None
            if tercero_cita:
                celular = celular or cls._celular_principal(tercero_cita)
            return {
                "encontrado": True,
                "tercero_id": ultima.tercero_id,
                "nombre": nombre,
                "correo": correo,
                "celular": celular,
                "ciudad_id": ciudad_id,
                "ciudad_descripcion": ciudad_desc,
                "tipo_identificacion_id": tipo_id,
                "visitas": visitas,
                "inasistencias": inasistencias,
            }

        return {
            "encontrado": False,
            "tercero_id": None,
            "nombre": None,
            "correo": None,
            "celular": None,
            "ciudad_id": None,
            "ciudad_descripcion": None,
            "tipo_identificacion_id": None,
            "visitas": 0,
            "inasistencias": 0,
        }
