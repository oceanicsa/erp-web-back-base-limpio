"""
Validador de secuencia de eventos DIAN (recepción electrónica).

Reglas de negocio:
- Solo Factura de Venta (clase 1) y Factura de Compra (clase 4).
- Compra (adquiriente): Acuse (1) → Recibo Bien (3) → (Aceptación Expresa (4) | Reclamo (2)).
  Reclamo exige tipo_rechazo. No aceptación tácita.
- Venta (emisor): solo Aceptación Tácita (5) si existen Acuse + Recibo Bien y
  los 3 días hábiles DESPUÉS del Recibo ya terminaron (días > 3; DIAN DC24e).
  No envía 1, 2, 3.1 ni 3.2.
"""

from datetime import date, timedelta
from typing import Optional

from ewoa.inventory.constants.evento_documento_electronico_constants import (
    ACEPTACION_EXPRESA,
    ACEPTACION_TACITA,
    ACUSE_RECIBIDO,
    DIAS_HABILES_ACEPTACION_TACITA,
    EVENTOS_PERMITIDOS_COMPRA,
    EVENTOS_PERMITIDOS_VENTA,
    EVENTOS_REQUIEREN_TIPO_RECHAZO,
    MENSAJE_PLAZO_ACEPTACION_TACITA,
    RECIBO_BIEN,
    RECLAMO,
    TIPOS_RECHAZO_VALIDOS,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_evento_documento_electronico import (
    EventoAceptacionConRechazoError,
    EventoAceptacionTacitaConAceptacionExpresaError,
    EventoAceptacionTacitaNoAplicaError,
    EventoAceptacionTacitaPlazoInsuficienteError,
    EventoAceptacionTacitaSinAcuseError,
    EventoNoPermitidoParaTipoDocumentoError,
    EventoRechazoConAceptacionError,
    EventoRechazoSinTipoError,
    EventoSecuenciaError,
    EventoYaEnviadoError,
)
from ewoa.inventory.models.evento_documento_electronico import (
    DocumentoElectronicoEvento,
    TipoEventoDianChoices,
)
from ewoa.inventory.utils.dias_habiles import calcular_dias_habiles


def dias_habiles_desde(fecha_inicio: date, fecha_fin: date) -> int:
    """
    Días hábiles transcurridos DESPUÉS de ``fecha_inicio`` hasta ``fecha_fin``.

    No cuenta el día del evento de referencia (p. ej. Recibo Bien). Así,
    Recibo el viernes y consulta el martes siguiente = 2 días (lun+mar), no 3.
    """
    dia_siguiente = fecha_inicio + timedelta(days=1)
    if dia_siguiente > fecha_fin:
        return 0
    return calcular_dias_habiles(dia_siguiente, fecha_fin)


class EventoSecuenciaValidator:
    """Valida si un evento DIAN puede enviarse según tipo de documento y secuencia."""

    def __init__(self, documento_electronico):
        self.documento_electronico = documento_electronico
        self._eventos_enviados = None

    @property
    def eventos_enviados(self):
        if self._eventos_enviados is None:
            self._eventos_enviados = set(
                DocumentoElectronicoEvento.objects.filter(
                    documento_electronico=self.documento_electronico
                ).values_list("tipo_evento", flat=True)
            )
        return self._eventos_enviados

    def invalidar_cache_eventos(self) -> None:
        """Fuerza releer eventos tras un alta reciente (p. ej. callback encadenado)."""
        self._eventos_enviados = None

    def tiene_evento(self, tipo_evento):
        return tipo_evento in self.eventos_enviados

    def tiene_rechazo(self):
        return RECLAMO in self.eventos_enviados

    def tiene_aceptacion_expresa(self):
        return ACEPTACION_EXPRESA in self.eventos_enviados

    def tiene_aceptacion_tacita(self):
        return ACEPTACION_TACITA in self.eventos_enviados

    def _clase_documento(self) -> Optional[int]:
        doc = self.documento_electronico.documento
        tipo_doc = getattr(doc, "tipo_de_documento", None)
        if tipo_doc is None:
            return None
        return tipo_doc.clase_documento

    def es_factura_venta(self) -> bool:
        """Solo Factura de Venta (clase 1). NC/ND venta no aplican."""
        return self._clase_documento() == TipoDocumentoConstants.CLASE_FACTURA_VENTA

    def es_factura_compra(self) -> bool:
        """Solo Factura de Compra (clase 4). NC/ND compra y doc soporte no aplican."""
        return self._clase_documento() == TipoDocumentoConstants.CLASE_FACTURA_COMPRA

    def es_documento_recepcion_soportado(self) -> bool:
        return self.es_factura_venta() or self.es_factura_compra()

    def obtener_fecha_acuse_recibido(self) -> Optional[date]:
        evento_acuse = (
            DocumentoElectronicoEvento.objects.filter(
                documento_electronico=self.documento_electronico,
                tipo_evento=ACUSE_RECIBIDO,
            )
            .order_by("-fecha_envio")
            .first()
        )
        if evento_acuse and evento_acuse.fecha_envio:
            return evento_acuse.fecha_envio.date()
        return None

    def obtener_fecha_recibo_bien(self) -> Optional[date]:
        evento_recibo_bien = (
            DocumentoElectronicoEvento.objects.filter(
                documento_electronico=self.documento_electronico,
                tipo_evento=RECIBO_BIEN,
            )
            .order_by("-fecha_envio")
            .first()
        )
        if evento_recibo_bien and evento_recibo_bien.fecha_envio:
            return evento_recibo_bien.fecha_envio.date()
        return None

    def filtrar_eventos_pendientes(self, eventos: list) -> list:
        """
        Quita de la lista los tipos que ya están registrados en BD.

        Caso típico: ya se envió Acuse+Recibo y el front vuelve a mandar el combo
        Acuse+Recibo+Expresa → solo queda Expresa (no se reenvía a DIAN lo ya hecho).
        """
        if not eventos:
            return []

        pendientes = []
        vistos_en_payload = set()
        for idx, ev in enumerate(eventos):
            if not isinstance(ev, dict):
                raise EventoSecuenciaError(message=f"Evento en posición {idx} inválido")
            tipo = ev.get("tipo")
            try:
                tipo_int = int(tipo)
            except (TypeError, ValueError):
                raise EventoSecuenciaError(
                    message=f"tipo inválido en posición {idx}"
                ) from None

            if tipo_int in vistos_en_payload:
                continue
            vistos_en_payload.add(tipo_int)

            if self.tiene_evento(tipo_int):
                continue
            pendientes.append(
                {
                    "tipo": tipo_int,
                    "tipo_rechazo": ev.get("tipo_rechazo"),
                }
            )
        return pendientes

    def _item_evento_ui(self, tipo: int) -> dict:
        return {
            "tipo": tipo,
            "label": str(TipoEventoDianChoices(tipo).label),
            "requiere_tipo_rechazo": tipo in EVENTOS_REQUIEREN_TIPO_RECHAZO,
        }

    def _puede_enviar_tipo(self, tipo: int, tipo_rechazo=None) -> bool:
        try:
            self.validar_evento(tipo, tipo_rechazo)
            return True
        except Exception:
            return False

    def obtener_sugerencias_ui(self) -> dict:
        """
        Resumen opcional para que el front arme el modal sin duplicar reglas.

        El front puede ignorarlo y seguir calculando combos con ``eventos`` +
        ``clase_documento``; el back sigue validando en el POST de envío.
        """
        base = {
            "puede_enviar_eventos": False,
            "puede_consultar_eventos": False,
            "rol": None,
            "eventos_enviados": sorted(self.eventos_enviados),
            "eventos_disponibles": [],
            "combos_sugeridos": [],
            "tipos_rechazo_validos": list(TIPOS_RECHAZO_VALIDOS),
            "motivo": None,
        }

        if not self.es_documento_recepcion_soportado():
            base["motivo"] = (
                "Solo Factura de Venta y Factura de Compra permiten "
                "eventos de recepción electrónica."
            )
            return base

        if self.es_factura_venta():
            base["rol"] = "venta"
            base["puede_consultar_eventos"] = True
            if self._puede_enviar_tipo(ACEPTACION_TACITA):
                item = self._item_evento_ui(ACEPTACION_TACITA)
                base["puede_enviar_eventos"] = True
                base["eventos_disponibles"] = [item]
                base["combos_sugeridos"] = [
                    {
                        "id": "aceptacion_tacita",
                        "label": item["label"],
                        "eventos": [{"tipo": ACEPTACION_TACITA}],
                    }
                ]
            else:
                base["motivo"] = (
                    "Aceptación tácita no disponible (faltan Acuse+Recibo, "
                    "aún no terminan de transcurrir los 3 días hábiles después "
                    "del Recibo, o ya hay Expresa/Reclamo)."
                )
            return base

        # Factura de compra
        base["rol"] = "compra"
        disponibles = []
        for tipo in (ACUSE_RECIBIDO, RECIBO_BIEN, ACEPTACION_EXPRESA):
            if self._puede_enviar_tipo(tipo):
                disponibles.append(self._item_evento_ui(tipo))
        # Reclamo: validar con un tipo_rechazo válido de ejemplo
        if self._puede_enviar_tipo(RECLAMO, TIPOS_RECHAZO_VALIDOS[0]):
            disponibles.append(self._item_evento_ui(RECLAMO))

        base["eventos_disponibles"] = disponibles
        base["puede_enviar_eventos"] = bool(disponibles)

        combos = []
        tiene_acuse = self.tiene_evento(ACUSE_RECIBIDO)
        tiene_recibo = self.tiene_evento(RECIBO_BIEN)
        cerrado = self.tiene_aceptacion_expresa() or self.tiene_rechazo()

        if not cerrado:
            if not tiene_acuse and not tiene_recibo:
                combos.extend(
                    [
                        {
                            "id": "acuse_recibo_expresa",
                            "label": "Acuse + Recibo bien + Aceptación expresa",
                            "eventos": [
                                {"tipo": ACUSE_RECIBIDO},
                                {"tipo": RECIBO_BIEN},
                                {"tipo": ACEPTACION_EXPRESA},
                            ],
                        },
                        {
                            "id": "acuse_recibo_reclamo",
                            "label": (
                                "Acuse + Recibo bien + Reclamo "
                                "(requiere tipo_rechazo)"
                            ),
                            "eventos": [
                                {"tipo": ACUSE_RECIBIDO},
                                {"tipo": RECIBO_BIEN},
                                {"tipo": RECLAMO},
                            ],
                            "requiere_tipo_rechazo": True,
                        },
                        {
                            "id": "acuse_recibo",
                            "label": "Acuse + Recibo bien",
                            "eventos": [
                                {"tipo": ACUSE_RECIBIDO},
                                {"tipo": RECIBO_BIEN},
                            ],
                        },
                    ]
                )
            elif tiene_acuse and not tiene_recibo:
                combos.extend(
                    [
                        {
                            "id": "recibo_expresa",
                            "label": "Recibo bien + Aceptación expresa",
                            "eventos": [
                                {"tipo": RECIBO_BIEN},
                                {"tipo": ACEPTACION_EXPRESA},
                            ],
                        },
                        {
                            "id": "recibo_reclamo",
                            "label": "Recibo bien + Reclamo (requiere tipo_rechazo)",
                            "eventos": [
                                {"tipo": RECIBO_BIEN},
                                {"tipo": RECLAMO},
                            ],
                            "requiere_tipo_rechazo": True,
                        },
                        {
                            "id": "recibo",
                            "label": "Recibo bien",
                            "eventos": [{"tipo": RECIBO_BIEN}],
                        },
                    ]
                )
            elif tiene_acuse and tiene_recibo:
                combos.extend(
                    [
                        {
                            "id": "aceptacion_expresa",
                            "label": "Aceptación expresa",
                            "eventos": [{"tipo": ACEPTACION_EXPRESA}],
                        },
                        {
                            "id": "reclamo",
                            "label": "Reclamo (requiere tipo_rechazo)",
                            "eventos": [{"tipo": RECLAMO}],
                            "requiere_tipo_rechazo": True,
                        },
                    ]
                )

        base["combos_sugeridos"] = combos
        if not disponibles:
            base["motivo"] = (
                "No hay eventos pendientes por enviar para esta factura de compra."
            )
        return base

    def validar_evento(self, tipo_evento, tipo_rechazo=None):
        """
        Valida si el evento puede enviarse.
        Raises errores Evento* según regla incumplida.
        """
        if not self.es_documento_recepcion_soportado():
            raise EventoNoPermitidoParaTipoDocumentoError(
                message=(
                    "Solo Factura de Venta y Factura de Compra permiten envío de "
                    "eventos de recepción electrónica (no NC, ND, doc. soporte u otros)."
                )
            )

        if tipo_evento in EVENTOS_REQUIEREN_TIPO_RECHAZO:
            if tipo_rechazo is None:
                raise EventoRechazoSinTipoError()
            if tipo_rechazo not in TIPOS_RECHAZO_VALIDOS:
                raise EventoRechazoSinTipoError(
                    message=f"tipo_rechazo debe ser uno de: {TIPOS_RECHAZO_VALIDOS}"
                )

        if self.tiene_evento(tipo_evento):
            raise EventoYaEnviadoError(
                message=(
                    f"El evento {TipoEventoDianChoices(tipo_evento).label} "
                    "ya fue enviado"
                )
            )

        if self.es_factura_compra():
            self._validar_evento_compra(tipo_evento, tipo_rechazo)
        else:
            self._validar_evento_venta(tipo_evento)

        return True

    def validar_cadena(self, eventos: list) -> bool:
        """
        Valida una combinación de eventos pendientes (ya filtrados).

        Cada ítem se valida como si los anteriores de la lista ya se hubieran
        registrado. Los ya enviados deben haberse quitado con
        ``filtrar_eventos_pendientes`` antes de llamar aquí.
        """
        if not eventos:
            raise EventoSecuenciaError(
                message=(
                    "No hay eventos pendientes por enviar "
                    "(los del combo ya están registrados en DIAN/local)."
                )
            )

        base = set(self.eventos_enviados)
        extras: set = set()

        for idx, ev in enumerate(eventos):
            if not isinstance(ev, dict):
                raise EventoSecuenciaError(message=f"Evento en posición {idx} inválido")
            tipo = ev.get("tipo")
            tipo_rechazo = ev.get("tipo_rechazo")
            try:
                tipo = int(tipo)
            except (TypeError, ValueError):
                raise EventoSecuenciaError(
                    message=f"tipo inválido en posición {idx}"
                ) from None

            original = self._eventos_enviados
            self._eventos_enviados = base | extras
            try:
                self.validar_evento(tipo, tipo_rechazo)
            finally:
                self._eventos_enviados = original

            extras.add(tipo)

        return True

    def _validar_evento_compra(self, tipo_evento, tipo_rechazo=None):
        if tipo_evento == ACEPTACION_TACITA:
            raise EventoAceptacionTacitaNoAplicaError()

        if tipo_evento not in EVENTOS_PERMITIDOS_COMPRA:
            raise EventoNoPermitidoParaTipoDocumentoError(
                message=(
                    "Para facturas de compra solo se permiten: Acuse de Recibo, "
                    "Recibo del bien/servicio, Aceptación expresa y Reclamo. "
                    f"No se permite {TipoEventoDianChoices(tipo_evento).label}."
                )
            )

        if (
            tipo_evento in (ACEPTACION_EXPRESA, ACEPTACION_TACITA)
            and self.tiene_rechazo()
        ):
            raise EventoAceptacionConRechazoError()

        if tipo_evento == RECLAMO and self.tiene_aceptacion_expresa():
            raise EventoRechazoConAceptacionError()

        # Secuencia: Acuse → Recibo Bien → (Expresa | Reclamo)
        if tipo_evento == RECIBO_BIEN:
            if not self.tiene_evento(ACUSE_RECIBIDO):
                raise EventoSecuenciaError(
                    message="Debe enviar Acuse de Recibo antes de Recibo del bien/servicio"
                )
        elif tipo_evento == ACEPTACION_EXPRESA:
            if not self.tiene_evento(RECIBO_BIEN):
                raise EventoSecuenciaError(
                    message=(
                        "Debe enviar Recibo del bien/servicio antes de "
                        "Aceptación expresa"
                    )
                )
        elif tipo_evento == RECLAMO:
            if not self.tiene_evento(ACUSE_RECIBIDO) or not self.tiene_evento(
                RECIBO_BIEN
            ):
                raise EventoSecuenciaError(
                    message=(
                        "Debe enviar Acuse de Recibo y Recibo del bien/servicio "
                        "antes de Reclamo"
                    )
                )

    def _validar_evento_venta(self, tipo_evento):
        if tipo_evento not in EVENTOS_PERMITIDOS_VENTA:
            raise EventoNoPermitidoParaTipoDocumentoError(
                message=(
                    "En Factura de Venta solo se puede emitir Aceptación tácita "
                    "(no Acuse, Recibo, Aceptación expresa ni Reclamo)."
                )
            )

        # Aceptación tácita
        if self.tiene_rechazo():
            raise EventoAceptacionConRechazoError()

        if self.tiene_aceptacion_expresa():
            raise EventoAceptacionTacitaConAceptacionExpresaError()

        if not self.tiene_evento(ACUSE_RECIBIDO):
            raise EventoAceptacionTacitaSinAcuseError()

        if not self.tiene_evento(RECIBO_BIEN):
            raise EventoSecuenciaError(
                message=(
                    "Debe existir el evento Recibo del bien/servicio antes de "
                    "Aceptación tácita"
                )
            )

        from django.utils import timezone

        fecha_recibo = self.obtener_fecha_recibo_bien()
        if not fecha_recibo:
            raise EventoSecuenciaError(
                message=(
                    "Debe existir el evento Recibo del bien/servicio antes de "
                    "Aceptación tácita"
                )
            )

        fecha_hoy = timezone.now().date()
        dias = dias_habiles_desde(fecha_recibo, fecha_hoy)
        # DIAN exige que los 3 días hábiles ya hayan transcurrido por completo
        # (días > 3), no que estemos en el 3.er día.
        if dias <= DIAS_HABILES_ACEPTACION_TACITA:
            raise EventoAceptacionTacitaPlazoInsuficienteError(
                message=(
                    f"{MENSAJE_PLAZO_ACEPTACION_TACITA} "
                    f"Fecha del Recibo: {fecha_recibo}. "
                    f"Días hábiles transcurridos después del Recibo: {dias}."
                )
            )
