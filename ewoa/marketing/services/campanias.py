"""
Las tres campañas del módulo.

Cada función selecciona los clientes candidatos y despacha el correo.
Los cupones solo se emiten desde programas de visitas, no desde campañas.
Todas devuelven un resumen contable para el log del cron y para la API.
"""

from __future__ import annotations

import calendar
import logging
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Iterable, List, Optional

from django.db.models import Q
from django.utils import timezone

from ewoa.common.models.tercero import Tercero, TerceroEmail
from ewoa.marketing.models.base import TipoCampaniaChoices
from ewoa.marketing.models.configuracion import ConfiguracionMarketing
from ewoa.marketing.models.envio import EnvioMarketing
from ewoa.marketing.models.regla import ReglaCampania
from ewoa.marketing.services.comportamiento_compra_service import (
    terceros_inactivos_por_compras,
)
from ewoa.marketing.services.envio_marketing_service import enviar_correo_campania
from ewoa.marketing.services.marketing_cupo_service import CupoMarketing

logger = logging.getLogger(__name__)


@dataclass
class ResumenCampania:
    regla_id: int
    regla_nombre: str
    tipo: str
    candidatos: int = 0
    enviados: int = 0
    omitidos: int = 0
    errores: int = 0
    motivos: List[str] = field(default_factory=list)

    def como_dict(self) -> dict:
        return {
            "regla_id": self.regla_id,
            "regla_nombre": self.regla_nombre,
            "tipo": self.tipo,
            "candidatos": self.candidatos,
            "enviados": self.enviados,
            "omitidos": self.omitidos,
            "errores": self.errores,
            "motivos": self.motivos[:20],
        }


def obtener_email_marketing(tercero: Tercero) -> str:
    """Primer correo del cliente."""
    email = (
        TerceroEmail.objects.filter(tercero=tercero)
        .order_by("id")
        .values_list("email", flat=True)
        .first()
    )
    return (email or "").strip()


def emails_marketing_por_terceros(tercero_ids: Iterable[int]) -> dict[int, str]:
    """Primer correo por cliente, en una sola consulta."""
    ids = [int(tid) for tid in tercero_ids if tid]
    if not ids:
        return {}
    filas = (
        TerceroEmail.objects.filter(tercero_id__in=ids)
        .order_by("id")
        .values_list("tercero_id", "email")
    )
    resultado: dict[int, str] = {}
    for tercero_id, email in filas:
        if tercero_id in resultado:
            continue
        limpio = (email or "").strip()
        if limpio:
            resultado[tercero_id] = limpio
    return resultado


def _terceros_clientes_activos(tercero_ids: Iterable[int]) -> dict[int, Tercero]:
    ids = [int(tid) for tid in tercero_ids if tid]
    if not ids:
        return {}
    return Tercero.objects.filter(pk__in=ids, activo=True, es_cliente=True).in_bulk()


def _cupo_agotado(cupo: CupoMarketing, enviados_en_ejecucion: int) -> bool:
    if cupo.permitir_excedente:
        return False
    if cupo.limite is not None:
        if cupo.consumo + enviados_en_ejecucion >= cupo.limite:
            return True
    if cupo.tope_diario is not None:
        if cupo.consumo_dia + enviados_en_ejecucion >= cupo.tope_diario:
            return True
    return False


def _es_envio_excedente(cupo: CupoMarketing, enviados_en_ejecucion: int) -> bool:
    if not cupo.permitir_excedente or cupo.limite is None:
        return False
    return cupo.consumo + enviados_en_ejecucion >= cupo.limite


def _tope_diario_configuracion(config: ConfiguracionMarketing) -> Optional[int]:
    return None


def _enviados_recientes(
    regla: ReglaCampania, tercero_ids: Iterable[int], hoy: date
) -> set[int]:
    """Clientes que ya recibieron esta campaña dentro de la frecuencia mínima."""
    ids = [int(tid) for tid in tercero_ids if tid]
    if not ids:
        return set()
    desde = hoy - timedelta(days=regla.frecuencia_maxima_dias)
    return set(
        EnvioMarketing.objects.filter(
            regla=regla,
            tercero_id__in=ids,
            exito=True,
            created_at__date__gte=desde,
        ).values_list("tercero_id", flat=True)
    )


def _enviado_recientemente(regla: ReglaCampania, tercero_id: int, hoy: date) -> bool:
    """True si ya se le envió esta campaña dentro de la frecuencia mínima."""
    return tercero_id in _enviados_recientes(regla, [tercero_id], hoy)


def _procesar_candidato(
    regla: ReglaCampania,
    tercero: Tercero,
    periodo_clave: str,
    resumen: ResumenCampania,
    empresa_nombre: str,
    empresa_id: Optional[int],
    config: ConfiguracionMarketing,
    visitas: Optional[int] = None,
    dias_inactividad: Optional[int] = None,
    email: Optional[str] = None,
    es_excedente: bool = False,
) -> bool:
    """Envía el correo. Devuelve True si el correo salió."""
    email = (email or "").strip() or obtener_email_marketing(tercero)
    if not email:
        resumen.omitidos += 1
        return False

    resultado = enviar_correo_campania(
        regla=regla,
        tercero=tercero,
        email=email,
        periodo_clave=periodo_clave,
        cupon=None,
        empresa_nombre=empresa_nombre,
        empresa_id=empresa_id,
        visitas=visitas,
        dias_inactividad=dias_inactividad,
        configuracion=config,
        es_excedente=es_excedente,
    )

    if resultado.enviado:
        resumen.enviados += 1
        return True

    if resultado.motivo == "error_envio":
        resumen.errores += 1
    else:
        resumen.omitidos += 1
        resumen.motivos.append(f"{tercero.id}: {resultado.motivo}")
    return False


def _ejecutar_sobre_candidatos(
    regla: ReglaCampania,
    candidatos: Iterable[tuple[Tercero, str, dict]],
    cupo: CupoMarketing,
    empresa_nombre: str,
    empresa_id: Optional[int],
    config: ConfiguracionMarketing,
    tope_diario_local: Optional[int],
) -> ResumenCampania:
    resumen = ResumenCampania(
        regla_id=regla.id, regla_nombre=regla.nombre, tipo=regla.tipo
    )
    lista = list(candidatos)
    emails = emails_marketing_por_terceros(tercero.id for tercero, _, _ in lista)
    enviados = 0
    for tercero, periodo_clave, extra in lista:
        resumen.candidatos += 1

        if _cupo_agotado(cupo, enviados):
            resumen.omitidos += 1
            resumen.motivos.append("cupo del plan agotado")
            break
        if (
            tope_diario_local is not None
            and cupo.consumo_dia + enviados >= tope_diario_local
        ):
            resumen.omitidos += 1
            resumen.motivos.append("tope diario de la empresa alcanzado")
            break

        if _procesar_candidato(
            regla=regla,
            tercero=tercero,
            periodo_clave=periodo_clave,
            resumen=resumen,
            empresa_nombre=empresa_nombre,
            empresa_id=empresa_id,
            config=config,
            email=emails.get(tercero.id, ""),
            es_excedente=_es_envio_excedente(cupo, enviados),
            **extra,
        ):
            enviados += 1

    return resumen


def es_cumpleanos_hoy(
    fecha_nacimiento: Optional[date], hoy: Optional[date] = None
) -> bool:
    """True si la fecha de nacimiento coincide con el día de referencia."""
    if not fecha_nacimiento:
        return False
    hoy = hoy or timezone.localdate()
    if fecha_nacimiento.month == hoy.month and fecha_nacimiento.day == hoy.day:
        return True
    if hoy.month == 2 and hoy.day == 28 and not calendar.isleap(hoy.year):
        return fecha_nacimiento.month == 2 and fecha_nacimiento.day == 29
    return False


def _filtro_cumpleanos(hoy: date) -> Q:
    """Solo fecha de nacimiento, incluyendo 29-feb en 28-feb de años no bisiestos."""
    filtro = Q(
        fecha_nacimiento__month=hoy.month,
        fecha_nacimiento__day=hoy.day,
    )
    if hoy.month == 2 and hoy.day == 28 and not calendar.isleap(hoy.year):
        filtro |= Q(fecha_nacimiento__month=2, fecha_nacimiento__day=29)
    return filtro


def _candidatos_cumpleanos(regla: ReglaCampania, hoy: date):
    """Clientes que hoy cumplen años."""
    terceros = Tercero.objects.filter(
        _filtro_cumpleanos(hoy),
        activo=True,
        es_cliente=True,
    ).distinct()
    recientes = _enviados_recientes(regla, terceros.values_list("id", flat=True), hoy)

    for tercero in terceros.iterator():
        if tercero.id in recientes:
            continue
        yield tercero, f"cumple-{hoy.year}", {}


def _candidatos_fecha_especial(regla: ReglaCampania, hoy: date):
    """Envío manual a todos los clientes activos."""
    terceros = Tercero.objects.filter(activo=True, es_cliente=True)

    recientes = _enviados_recientes(regla, terceros.values_list("id", flat=True), hoy)
    periodo = f"fecha-especial-{hoy.isoformat()}"
    for tercero in terceros.iterator():
        if tercero.id in recientes:
            continue
        yield tercero, periodo, {}


def _candidatos_inactividad(regla: ReglaCampania, hoy: date):
    """Clientes cuya última compra supera los días de inactividad configurados."""
    dias = regla.dias_inactividad or 45
    filas = terceros_inactivos_por_compras(dias, hoy)
    terceros = _terceros_clientes_activos(fila["tercero_id"] for fila in filas)
    recientes = _enviados_recientes(regla, terceros.keys(), hoy)
    for fila in filas:
        tercero = terceros.get(fila["tercero_id"])
        if not tercero or tercero.id in recientes:
            continue
        ultima = fila["ultima"]
        # Un ciclo = mes calendario (doc: inactividad-2026-08).
        periodo = f"inactividad-{hoy.year}-{hoy.month:02d}"
        dias_reales = (hoy - ultima).days if ultima else dias
        yield tercero, periodo, {"dias_inactividad": dias_reales}


GENERADORES = {
    TipoCampaniaChoices.CUMPLEANOS: _candidatos_cumpleanos,
    TipoCampaniaChoices.INACTIVIDAD: _candidatos_inactividad,
    TipoCampaniaChoices.FECHA_ESPECIAL: _candidatos_fecha_especial,
}


def ejecutar_cumpleanos_para_tercero(
    tercero_id: int,
    empresa_id: int,
    empresa_nombre: str = "",
    using_db: Optional[str] = None,
    hoy: Optional[date] = None,
) -> bool:
    """Envía la campaña de cumpleaños a un cliente si cumple hoy. Devuelve True si salió."""
    hoy = hoy or timezone.localdate()
    tercero_qs = Tercero.objects.filter(pk=tercero_id, activo=True, es_cliente=True)
    if using_db:
        tercero_qs = tercero_qs.using(using_db)
    tercero = tercero_qs.first()
    if not tercero or not es_cumpleanos_hoy(tercero.fecha_nacimiento, hoy):
        return False

    regla = (
        ReglaCampania.objects.filter(
            tipo=TipoCampaniaChoices.CUMPLEANOS,
            activa=True,
            plantilla__activa=True,
        )
        .select_related("plantilla")
        .order_by("-updated_at")
        .first()
    )
    if not regla:
        return False

    from ewoa.marketing.services.marketing_cupo_service import obtener_cupo_marketing

    config = ConfiguracionMarketing.obtener()
    cupo = obtener_cupo_marketing(empresa_id, using_db=using_db)
    if not cupo.activo or not cupo.puede_enviar:
        return False

    if tercero.id in _enviados_recientes(regla, [tercero.id], hoy):
        return False

    resumen = ResumenCampania(
        regla_id=regla.id, regla_nombre=regla.nombre, tipo=regla.tipo
    )
    periodo_clave = f"cumple-{hoy.year}"
    email = emails_marketing_por_terceros([tercero.id]).get(tercero.id, "")

    return _procesar_candidato(
        regla=regla,
        tercero=tercero,
        periodo_clave=periodo_clave,
        resumen=resumen,
        empresa_nombre=empresa_nombre,
        empresa_id=empresa_id,
        config=config,
        email=email,
        es_excedente=_es_envio_excedente(cupo, 0),
    )


def ejecutar_regla(
    regla: ReglaCampania,
    cupo: CupoMarketing,
    empresa_nombre: str,
    empresa_id: Optional[int],
    config: ConfiguracionMarketing,
    hoy: Optional[date] = None,
) -> ResumenCampania:
    """Ejecuta una regla concreta respetando cupo, tope diario e interruptores."""
    hoy = hoy or timezone.localdate()
    generador = GENERADORES.get(regla.tipo)
    if generador is None:
        return ResumenCampania(
            regla_id=regla.id,
            regla_nombre=regla.nombre,
            tipo=regla.tipo,
            motivos=["tipo de campaña no soportado"],
        )

    return _ejecutar_sobre_candidatos(
        regla=regla,
        candidatos=generador(regla, hoy),
        cupo=cupo,
        empresa_nombre=empresa_nombre,
        empresa_id=empresa_id,
        config=config,
        tope_diario_local=_tope_diario_configuracion(config),
    )
