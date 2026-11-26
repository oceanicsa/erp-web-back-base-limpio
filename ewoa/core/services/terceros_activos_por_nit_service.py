"""
Consulta terceros activos con teléfono en la BD tenant de una empresa (por NIT).
Usado por endpoints internos servicio-a-servicio.
"""

from __future__ import annotations

import logging
from typing import Any

from django.db.models import Exists, OuterRef, Prefetch
from django.db.utils import OperationalError, ProgrammingError

from ewoa.common.models.tercero import Tercero, TerceroEmail, TerceroTelefono
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.company_db_resolver import CompanyDbResolver
from ewoa.woocommerce.services.tenant_context import resolve_empresa_by_nit

logger = logging.getLogger(__name__)


class EmpresaPorNitNoEncontradaError(LookupError):
    """No existe SuscriptorEmpresa activa con ese NIT en default."""


class EmpresaBdNoDisponibleError(RuntimeError):
    """La BD tenant de la empresa no está lista o no se pudo resolver."""


def _str_or_none(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _nombre_tercero(tercero: Tercero) -> str:
    try:
        nombre = (tercero.nombre_persona_o_empresa or "").strip()
        if nombre:
            return nombre
    except Exception:
        pass
    return (tercero.descripcion or tercero.identificacion or "").strip()


def _razon_social_y_comercial(tercero: Tercero) -> tuple[str | None, str | None]:
    return _str_or_none(tercero.descripcion), _str_or_none(tercero.contacto)


def _emails_tercero(tercero: Tercero) -> tuple[str | None, str | None]:
    email: str | None = None
    email_fe: str | None = None
    for row in tercero.emails_tercero.all():
        correo = _str_or_none(row.email)
        if not correo:
            continue
        if email_fe is None and row.envio_factura_electronica:
            email_fe = correo
        if email is None and row.envio_informes:
            email = correo
    if email is None:
        first = tercero.emails_tercero.first()
        email = _str_or_none(getattr(first, "email", None))
    if email_fe is None:
        for row in tercero.emails_tercero.all():
            if row.envio_factura_electronica:
                email_fe = _str_or_none(row.email)
                break
    return email, email_fe


def _telefonos_clasificados(tercero: Tercero) -> dict[str, str | None]:
    telefono_1: str | None = None
    telefono_2: str | None = None
    telefono_3: str | None = None
    numero_movil: str | None = None
    usados: set[str] = set()

    def _asignar(numero: str, etiqueta: str, es_whatsapp: bool) -> None:
        nonlocal telefono_1, telefono_2, telefono_3, numero_movil
        if not numero or numero in usados:
            return
        tag = (etiqueta or "").strip().lower()
        if numero_movil is None and (
            es_whatsapp or "movil" in tag or "móvil" in tag or tag == "celular"
        ):
            numero_movil = numero
            usados.add(numero)
            return
        if telefono_3 is None and "fax" in tag:
            telefono_3 = numero
            usados.add(numero)
            return
        if telefono_1 is None and (
            "principal" in tag or tag in ("", "telefono", "teléfono")
        ):
            telefono_1 = numero
            usados.add(numero)
            return

    for tel in tercero.telefonos_tercero.all():
        numero = (tel.telefono or "").strip()
        if not numero:
            continue
        _asignar(numero, tel.etiqueta or "", bool(tel.es_whatsapp))

    restantes = [
        (tel.telefono or "").strip()
        for tel in tercero.telefonos_tercero.all()
        if (tel.telefono or "").strip() and (tel.telefono or "").strip() not in usados
    ]
    for numero in restantes:
        if telefono_1 is None:
            telefono_1 = numero
            usados.add(numero)
        elif telefono_2 is None:
            telefono_2 = numero
            usados.add(numero)
        elif telefono_3 is None:
            telefono_3 = numero
            usados.add(numero)
        elif numero_movil is None:
            numero_movil = numero
            usados.add(numero)

    return {
        "telefono_1": telefono_1,
        "telefono_2": telefono_2,
        "telefono_3": telefono_3,
        "numero_movil": numero_movil,
    }


def _cupo_credito(tercero: Tercero) -> float | None:
    for dato in tercero.datos_tercero.all():
        clave = (dato.dato or "").strip().lower()
        if clave not in ("cupo_credito", "cupo de credito", "cupo"):
            continue
        if dato.valor_numerico is not None:
            return float(dato.valor_numerico)
        if dato.valor_texto:
            try:
                return float(str(dato.valor_texto).replace(",", "."))
            except (TypeError, ValueError):
                return None
    return None


def _ubicacion(tercero: Tercero) -> dict[str, str | None]:
    ciudad = getattr(tercero, "ciudad", None)
    if not ciudad:
        return {
            "ciudad_cod": None,
            "ciudad_desc": None,
            "departamento_cod": None,
            "departamento_desc": None,
            "pais_cod": None,
            "pais_desc": None,
        }

    region = getattr(ciudad, "region", None)
    pais = getattr(region, "pais", None) if region else None

    pais_cod = None
    if pais:
        pais_cod = _str_or_none(pais.codigo_dane) or _str_or_none(pais.codigo_iso)

    departamento_cod = None
    if region and region.faclatam_id:
        departamento_cod = str(region.faclatam_id)

    return {
        "ciudad_cod": _str_or_none(ciudad.codigo_dane),
        "ciudad_desc": _str_or_none(ciudad.descripcion),
        "departamento_cod": departamento_cod,
        "departamento_desc": _str_or_none(getattr(region, "descripcion", None)),
        "pais_cod": pais_cod,
        "pais_desc": _str_or_none(getattr(pais, "descripcion", None)),
    }


def _forma_pago(tercero: Tercero) -> tuple[str | None, str | None]:
    forma = getattr(tercero, "forma_de_pago_predeterminada", None)
    if not forma:
        return None, None
    codigo = _str_or_none(forma.codigo_externo) or (str(forma.id) if forma.id else None)
    return codigo, _str_or_none(forma.descripcion)


def _vendedor(tercero: Tercero) -> tuple[str | None, str | None]:
    vendedor = getattr(tercero, "vendedor", None)
    if not vendedor:
        return None, None
    codigo = _str_or_none(vendedor.codigo_externo) or (
        str(vendedor.id) if vendedor.id else None
    )
    return codigo, _str_or_none(vendedor.nombre)


def _actividad_economica(tercero: Tercero) -> tuple[str | None, str | None]:
    actividad = getattr(tercero, "actividad_economica", None)
    if not actividad:
        return None, None
    return _str_or_none(actividad.codigo), _str_or_none(actividad.descripcion)


def _serializar_tercero(tercero: Tercero) -> dict[str, Any]:
    email, email_fe = _emails_tercero(tercero)
    razon_social, nombre_comercial = _razon_social_y_comercial(tercero)
    tel_clasificados = _telefonos_clasificados(tercero)
    ubicacion = _ubicacion(tercero)
    forma_pago_cod, forma_pago_desc = _forma_pago(tercero)
    vendedor_cod, vendedor_desc = _vendedor(tercero)
    actividad_cod, actividad_desc = _actividad_economica(tercero)
    tipo_id = getattr(tercero, "tipo_identificacion", None)

    payload: dict[str, Any] = {
        "id": tercero.id,
        "nit": tercero.identificacion,
        "digito_verificacion": _str_or_none(tercero.digito_verificacion),
        "tipo_identificacion_tributaria": _str_or_none(
            getattr(tipo_id, "codigo_dian", None)
        ),
        "nombre_1": _str_or_none(tercero.nombre_1),
        "nombre_2": _str_or_none(tercero.nombre_2),
        "apellido_1": _str_or_none(tercero.apellido_1),
        "apellido_2": _str_or_none(tercero.apellido_2),
        "razon_social": razon_social,
        "nombre_comercial": nombre_comercial,
        "es_cliente": bool(tercero.es_cliente),
        "es_proveedor": bool(tercero.es_proveedor),
        "direccion": _str_or_none(tercero.direccion),
        "email": email,
        "email_fe": email_fe,
        "telefono_1": tel_clasificados["telefono_1"],
        "telefono_2": tel_clasificados["telefono_2"],
        "telefono_3": tel_clasificados["telefono_3"],
        "numero_movil": tel_clasificados["numero_movil"],
        "ciudad_cod": ubicacion["ciudad_cod"],
        "ciudad_desc": ubicacion["ciudad_desc"],
        "departamento_cod": ubicacion["departamento_cod"],
        "departamento_desc": ubicacion["departamento_desc"],
        "pais_cod": ubicacion["pais_cod"],
        "pais_desc": ubicacion["pais_desc"],
        "actividad_economica_cod": actividad_cod,
        "actividad_economica_desc": actividad_desc,
        "cupo_credito": _cupo_credito(tercero),
        "forma_pago_cod": forma_pago_cod,
        "forma_pago_desc": forma_pago_desc,
        "vendedor_cod": vendedor_cod,
        "vendedor_desc": vendedor_desc,
        "nombre": _nombre_tercero(tercero),
    }
    return payload


def listar_terceros_activos_con_telefono_por_nit(nit: str) -> dict[str, Any]:
    """
    Resuelve empresa por NIT en default y devuelve terceros activos con al menos
    un teléfono no vacío en la BD tenant (sin paginación).
    """
    nit_clean = (nit or "").strip()
    if not nit_clean:
        raise ValueError("nit es requerido")

    empresa = resolve_empresa_by_nit(nit_clean)
    if not empresa:
        raise EmpresaPorNitNoEncontradaError(
            f"No hay empresa activa con NIT {nit_clean!r}"
        )

    try:
        db_alias = CompanyDbResolver.resolve_company_db(empresa.id)
    except Exception as exc:
        logger.warning(
            "terceros-activos: no se pudo resolver BD empresa_id=%s nit=%r: %s",
            empresa.id,
            nit_clean,
            exc,
        )
        raise EmpresaBdNoDisponibleError(str(exc)) from exc

    telefonos_qs = (
        TerceroTelefono.objects.using(db_alias).exclude(telefono="").order_by("id")
    )
    emails_qs = TerceroEmail.objects.using(db_alias).order_by("id")

    try:
        terceros_qs = (
            Tercero.objects.using(db_alias)
            .filter(activo=True)
            .filter(
                Exists(
                    TerceroTelefono.objects.using(db_alias)
                    .filter(tercero_id=OuterRef("pk"))
                    .exclude(telefono="")
                )
            )
            .select_related(
                "tipo_identificacion",
                "ciudad",
                "ciudad__region",
                "ciudad__region__pais",
                "actividad_economica",
                "forma_de_pago_predeterminada",
                "vendedor",
            )
            .prefetch_related(
                Prefetch("telefonos_tercero", queryset=telefonos_qs),
                Prefetch("emails_tercero", queryset=emails_qs),
                "datos_tercero",
            )
            .order_by("id")
        )
        terceros_payload: list[dict[str, Any]] = []
        for tercero in terceros_qs:
            item = _serializar_tercero(tercero)
            if item:
                terceros_payload.append(item)
    except (OperationalError, ProgrammingError) as exc:
        logger.warning(
            "terceros-activos: BD no lista empresa_id=%s db=%s: %s",
            empresa.id,
            db_alias,
            exc,
        )
        raise EmpresaBdNoDisponibleError(
            "La BD de la empresa aún no está lista o falta el esquema de terceros."
        ) from exc

    razon_social = ""
    if isinstance(empresa, SuscriptorEmpresa):
        razon_social = (getattr(empresa, "razon_social", None) or "").strip()

    return {
        "nit": (empresa.nit or nit_clean).strip(),
        "razon_social": razon_social,
        "total": len(terceros_payload),
        "terceros": terceros_payload,
    }
