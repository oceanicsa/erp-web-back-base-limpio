"""
Constantes del módulo Consultas DIAN.

Alineado con el microservicio RPA (RPA-erp-main/app.js):
  - /rut        → nit, cedula, password
  - /obligaciones → nit, cedula, password
  - /vencimientos → nit, cedula, password
  - /formularios  → nit, cedula, password, formulario, ano, periodo
  - /recibopago   → nit, cedula, password, ano, periodo, estado
  - /renta        → cedula, password, ano  (sin nit — login propio)

Formularios válidos (app.js L295):
    [110, 350, 300, 310]
    110 → Declaración de renta y complementario (personas jurídicas)
    300 → Declaración del Impuesto sobre las Ventas - IVA
    310 → Declaración del Impuesto Nacional al Consumo
    350 → Declaración de retenciones en la fuente
"""

from __future__ import annotations

# ── Endpoints RPA ────────────────────────────────────────────────────

RPA_PATH_RUT = "/rut"
RPA_PATH_OBLIGACIONES = "/obligaciones"
RPA_PATH_VENCIMIENTOS = "/vencimientos"
RPA_PATH_FORMULARIOS = "/formularios"
RPA_PATH_RECIBOPAGO = "/recibopago"
RPA_PATH_RENTA = "/renta"

# ── Formularios permitidos (validado por RPA) ────────────────────────

FORMULARIOS_PERMITIDOS: frozenset[int] = frozenset({110, 300, 310, 350})

FORMULARIO_LABELS: dict[int, str] = {
    110: "Declaración de Renta y Complementario (110)",
    300: "Declaración del Impuesto sobre las Ventas - IVA (300)",
    310: "Declaración del Impuesto Nacional al Consumo (310)",
    350: "Declaración de Retenciones en la Fuente (350)",
}

# ── Estados válidos para recibos de pago ────────────────────────────

ESTADOS_RECIBO_PAGO: frozenset[str] = frozenset({"pagado", "pendiente", "PGDO", "NOPA"})
ESTADOS_RECIBO_PAGO_DISPLAY: list[str] = ["pagado", "pendiente"]

# ── Tipo de respuesta por endpoint ───────────────────────────────────

TIPO_RESPUESTA_PDF = "pdf"
TIPO_RESPUESTA_JSON = "json"

# Los endpoints /obligaciones y /vencimientos devuelven JSON, no PDF
ENDPOINTS_RESPUESTA_JSON: frozenset[str] = frozenset(
    {RPA_PATH_OBLIGACIONES, RPA_PATH_VENCIMIENTOS}
)

# ── Mapa front formKey → endpoint + código formulario ───────────────
# Reflejo de consultasDianForms.ts para referencia y validaciones

FORM_KEY_MAP: dict[str, dict] = {
    "dian-rut": {
        "rpa_path": RPA_PATH_RUT,
        "login_tipo": "tercero",
        "tipo_respuesta": TIPO_RESPUESTA_PDF,
    },
    "dian-renta-juridica": {
        "rpa_path": RPA_PATH_FORMULARIOS,
        "formulario": 110,
        "login_tipo": "tercero",
        "tipo_respuesta": TIPO_RESPUESTA_PDF,
    },
    "dian-renta-natural": {
        "rpa_path": RPA_PATH_RENTA,
        "login_tipo": "propio",
        "tipo_respuesta": TIPO_RESPUESTA_PDF,
    },
    "dian-iva": {
        "rpa_path": RPA_PATH_FORMULARIOS,
        "formulario": 300,
        "login_tipo": "tercero",
        "tipo_respuesta": TIPO_RESPUESTA_PDF,
    },
    "dian-impuesto-consumo": {
        "rpa_path": RPA_PATH_FORMULARIOS,
        "formulario": 310,
        "login_tipo": "tercero",
        "tipo_respuesta": TIPO_RESPUESTA_PDF,
    },
    "dian-retenciones-fuente": {
        "rpa_path": RPA_PATH_FORMULARIOS,
        "formulario": 350,
        "login_tipo": "tercero",
        "tipo_respuesta": TIPO_RESPUESTA_PDF,
    },
    "dian-recibos-pago": {
        "rpa_path": RPA_PATH_RECIBOPAGO,
        "login_tipo": "tercero",
        "tipo_respuesta": TIPO_RESPUESTA_PDF,
    },
    "dian-obligaciones": {
        "rpa_path": RPA_PATH_OBLIGACIONES,
        "login_tipo": "tercero",
        "tipo_respuesta": TIPO_RESPUESTA_JSON,
    },
    "dian-vencimientos": {
        "rpa_path": RPA_PATH_VENCIMIENTOS,
        "login_tipo": "tercero",
        "tipo_respuesta": TIPO_RESPUESTA_JSON,
    },
}
