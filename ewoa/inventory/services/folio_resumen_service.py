"""
Servicio para consultar vista_resumen_folios y asignar IncFolio a documentos/eventos.
Expone un saldo global: sum(folios_adquiridos) - sum(folios_usados) (no negativo).
Para asignación, elige el IncFolio más antiguo con capacidad por fila solo si el
saldo global es positivo.
"""

import logging
from dataclasses import dataclass
from typing import List, Optional

from django.db import connections

from ewoa.core.models.folios import IncFolio

logger = logging.getLogger(__name__)

CONFIG_FOLIOS_PORCENTAJE_NOTIFICACION = "folios_porcentaje_notificacion"
DEFAULT_PORCENTAJE_NOTIFICACION = 10

# Mensaje cuando se acaba de usar el último folio disponible (tras enviar documento/evento)
MENSAJE_SIN_FOLIOS_TRAS_ENVIO = (
    "El documento se envió correctamente. No quedan folios disponibles para próximos envíos; "
    "adquiera un paquete de folios para continuar."
)
# Mensaje cuando no hay folios en contexto general (login, etc.) sin haber enviado nada
MENSAJE_SIN_FOLIOS_GENERAL = "No quedan folios disponibles para próximos envíos; adquiera un paquete de folios para continuar."
MENSAJE_FOLIOS_BAJOS = (
    "Quedan {cantidad} de folios de documentos electrónicos, "
    "por favor adquiera un paquete para evitar inconveniente en el envío por agotamiento"
)


@dataclass
class ResumenFolioRow:
    """Una fila de la vista vista_resumen_folios (por inc_folio_id)."""

    inc_folio_id: int
    folios_adquiridos: int
    folios_usados: int

    @property
    def disponibles(self) -> int:
        return max(0, self.folios_adquiridos - self.folios_usados)


@dataclass
class TotalesFolios:
    """Totales de folios para avisos (disponibles y adquiridos)."""

    folios_disponibles: int
    folios_adquiridos_totales: int


def _totales_globales_desde_rows(rows: List[ResumenFolioRow]) -> TotalesFolios:
    """Saldo único: total adquirido menos total usado (vista completa), mínimo 0."""
    adquiridos = sum(r.folios_adquiridos for r in rows)
    usados = sum(r.folios_usados for r in rows)
    disponibles = max(0, adquiridos - usados)
    return TotalesFolios(
        folios_disponibles=disponibles,
        folios_adquiridos_totales=adquiridos,
    )


def _get_using_db(using_db: Optional[str]) -> str:
    """Devuelve el alias de BD a usar (default si no se indica)."""
    return using_db or "default"


def obtener_resumen_folios_ordenado(
    using_db: Optional[str] = None,
) -> List[ResumenFolioRow]:
    """
    Lee la vista vista_resumen_folios y devuelve filas ordenadas por inc_folio_id ASC
    (más antiguo primero).
    """
    db = _get_using_db(using_db)
    if db not in connections:
        return []
    from ewoa.users.utils import company_db_table_exists

    if not company_db_table_exists(db, "vista_resumen_folios"):
        return []
    rows: List[ResumenFolioRow] = []
    try:
        with connections[db].cursor() as cursor:
            cursor.execute(
                """
                SELECT inc_folio_id, folios_adquiridos, folios_usados
                FROM vista_resumen_folios
                ORDER BY inc_folio_id ASC
                """
            )
            for row in cursor.fetchall():
                rows.append(
                    ResumenFolioRow(
                        inc_folio_id=row[0],
                        folios_adquiridos=row[1] or 0,
                        folios_usados=row[2] or 0,
                    )
                )
    except Exception as e:
        from ewoa.users.utils import reset_company_db_connection

        reset_company_db_connection(db)
        logger.warning("Error al leer vista_resumen_folios (db=%s): %s", db, e)
    return rows


def obtener_proximo_inc_folio_disponible(
    using_db: Optional[str] = None,
) -> Optional[IncFolio]:
    """
    Devuelve el IncFolio con capacidad por fila más antiguo (menor id), solo si
    el saldo global de folios es positivo.
    """
    rows = obtener_resumen_folios_ordenado(using_db)
    if _totales_globales_desde_rows(rows).folios_disponibles <= 0:
        return None
    db = _get_using_db(using_db)
    for r in rows:
        if r.disponibles > 0:
            try:
                return IncFolio.objects.using(db).get(pk=r.inc_folio_id)
            except IncFolio.DoesNotExist:
                continue
    return None


def obtener_totales_folios(using_db: Optional[str] = None) -> TotalesFolios:
    """Totales globales: adquiridos y disponibles = max(0, adquiridos - usados)."""
    rows = obtener_resumen_folios_ordenado(using_db)
    return _totales_globales_desde_rows(rows)


def _obtener_porcentaje_notificacion(using_db: Optional[str]) -> int:
    """Lee folios_porcentaje_notificacion de ConfiguracionGeneral en la BD indicada."""
    from ewoa.core.models.configuracion_general import ConfiguracionGeneral

    try:
        db = _get_using_db(using_db)
        config = (
            ConfiguracionGeneral.objects.using(db)
            .filter(configuracion=CONFIG_FOLIOS_PORCENTAJE_NOTIFICACION)
            .first()
        )
        if config and config.valor_numero is not None:
            return int(config.valor_numero)
        else:
            return DEFAULT_PORCENTAJE_NOTIFICACION
    except Exception:
        pass
    return DEFAULT_PORCENTAJE_NOTIFICACION


def obtener_porcentaje_notificacion_folios(using_db: Optional[str]) -> int:
    """Valor configurado de porcentaje bajo el cual se muestra aviso de folios (p. ej. 10 = 10%)."""
    return _obtener_porcentaje_notificacion(using_db)


def obtener_avisos_folios(
    using_db: Optional[str],
    porcentaje_umbral: Optional[int] = None,
    just_used_last_folio: bool = False,
) -> List[str]:
    """
    Genera los mensajes de aviso según disponibilidad y umbral de porcentaje.
    - Sin folios disponibles: mensaje para adquirir paquete. Si just_used_last_folio
      es True (acaba de enviar y usó el último), incluye "El documento se envió correctamente...".
    - Folios por debajo del porcentaje configurado: mensaje con cantidad restante.
    """
    avisos: List[str] = []
    totales = obtener_totales_folios(using_db)

    if totales.folios_adquiridos_totales == 0:
        return avisos

    if totales.folios_disponibles <= 0:
        msg = (
            MENSAJE_SIN_FOLIOS_TRAS_ENVIO
            if just_used_last_folio
            else MENSAJE_SIN_FOLIOS_GENERAL
        )
        avisos.append(msg)
        return avisos

    if porcentaje_umbral is None:
        porcentaje_umbral = _obtener_porcentaje_notificacion(using_db)

    if totales.folios_adquiridos_totales > 0:
        pct = (totales.folios_disponibles * 100) // totales.folios_adquiridos_totales
        if pct <= porcentaje_umbral:
            avisos.append(
                MENSAJE_FOLIOS_BAJOS.format(cantidad=totales.folios_disponibles)
            )
    return avisos
