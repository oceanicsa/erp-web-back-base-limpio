"""
Comandos ESC/POS para apertura de cajón monedero (cash drawer kick).

PRODUCCIÓN (apertura de día POS, POST /api/pos/control-diario/abrir-monedero/):
    Usa `build_escpos_cash_drawer_kick_bytes()` — pulso ESC p según `monedero_pin` en BD.

PRUEBA EN ASISTENTE (paso 5, configuración de impresoras):
    Está en el front, no aquí: `erp-web-front/src/utils/escposCashDrawer.ts`
    Flag `MONEDERO_WIZARD_USE_TICKET_TEST`: mientras sea True imprime ticket de prueba;
    ponlo en False para enviar el mismo pulso que este módulo.
"""

from __future__ import annotations

MONEDERO_PINS = (0, 1)


def normalize_monedero_pin(pin: int | None) -> int:
    """Solo 0 o 1; cualquier otro valor cae en pin 2 (predeterminado)."""
    return 1 if pin == 1 else 0


def monedero_pin_label(pin: int) -> str:
    return (
        "Pin 5 (alternativo)"
        if normalize_monedero_pin(pin) == 1
        else "Pin 2 (predeterminado)"
    )


def build_escpos_cash_drawer_kick_bytes(*, pin: int = 0) -> bytes:
    """
    Pulso estándar ESC p: pin 0 = conector pin 2, pin 1 = pin 5.
    t1/t2 en unidades de 2 ms (0x19 ≈ 50 ms, 0xFA ≈ 500 ms).

    No usar para el botón de prueba del wizard si el front tiene
    MONEDERO_WIZARD_USE_TICKET_TEST = True (ver escposCashDrawer.ts).
    """
    m = normalize_monedero_pin(pin)
    return bytes([0x1B, 0x70, m, 0x19, 0xFA])
