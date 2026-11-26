"""
Catálogo maestro de gastos (HU-01) + concepto de retención sugerido.

``concepto_retencion``: texto exacto en ``ttp_concepto_retencion`` (tenant) o
``None`` = sin retención.
"""

from __future__ import annotations

from typing import NamedTuple

ANIO_CONCEPTO_VIGENCIA = 2026

# Códigos del seed anterior (0077) — se desactivan; no se reutilizan (evita mezclar movimientos).
CODIGOS_GASTOS_SEED_ANTERIOR: frozenset[str] = frozenset(
    f"G{i:06d}" for i in range(1, 21)
)

# Catálogo v2 (códigos nuevos).
PREFIJO_CODIGO_GASTO_V2 = "G0001"

CATEGORIAS_GASTO: tuple[tuple[str, str], ...] = (
    ("ADM", "Administrativos"),
    ("OPE", "Operativos"),
    ("VEN", "Ventas"),
    ("FIN", "Financieros"),
    ("PER", "Personal"),
)


class GastoCatalogoSeed(NamedTuple):
    codigo: str
    nombre: str
    categoria_codigo: str
    concepto_retencion: str | None


# Orden de negocio. Conceptos alineados con conceptos_retencion_2026 (admin).
GASTOS_CATALOGO: tuple[GastoCatalogoSeed, ...] = (
    GastoCatalogoSeed(
        "G000101",
        "Acueducto y alcantarillado",
        "ADM",
        None,
    ),
    GastoCatalogoSeed(
        "G000102",
        "Arrendamiento",
        "ADM",
        "Arrendamientos de bienes muebles.",
    ),
    GastoCatalogoSeed(
        "G000103",
        "Aseo y cafetería",
        "ADM",
        "Servicios de aseo y vigilancia (la base será el 100 % del AIU).",
    ),
    GastoCatalogoSeed(
        "G000104",
        "Capacitación y formación",
        "PER",
        "Honorarios y comisiones cuando el beneficiario del pago o abono "
        "es una persona jurídica y asimilada.",
    ),
    GastoCatalogoSeed(
        "G000105",
        "Combustible",
        "OPE",
        "Compra de combustibles derivados del petróleo.",
    ),
    GastoCatalogoSeed(
        "G000107",
        "Elementos de aseo",
        "ADM",
        "Compras en general realizadas a obligados a declarar renta.",
    ),
    GastoCatalogoSeed(
        "G000108",
        "Energía eléctrica",
        "ADM",
        None,
    ),
    GastoCatalogoSeed(
        "G000109",
        "Honorarios profesionales",
        "ADM",
        "Honorarios y comisiones cuando el beneficiario del pago o abono "
        "es una persona jurídica y asimilada.",
    ),
    GastoCatalogoSeed(
        "G000111",
        "Internet y telefonía",
        "ADM",
        None,
    ),
    GastoCatalogoSeed(
        "G000112",
        "Mantenimiento de equipos",
        "OPE",
        "Servicios en general",
    ),
    GastoCatalogoSeed(
        "G000113",
        "Mensajería y transporte de mercancía",
        "OPE",
        "Servicios de transporte nacional de carga.",
    ),
    GastoCatalogoSeed(
        "G000115",
        "Papelería y útiles de oficina",
        "ADM",
        "Compras en general realizadas a obligados a declarar renta.",
    ),
    GastoCatalogoSeed(
        "G000116",
        "Peajes y parqueaderos",
        "OPE",
        None,
    ),
    GastoCatalogoSeed(
        "G000118",
        "Publicidad y mercadeo",
        "VEN",
        "Servicios en general",
    ),
    GastoCatalogoSeed(
        "G000119",
        "Seguros generales",
        "ADM",
        None,
    ),
    GastoCatalogoSeed(
        "G000120",
        "Software y licencias",
        "ADM",
        "Servicios de licenciamiento y derechos de uso de software a "
        "obligados a declarar renta.",
    ),
    GastoCatalogoSeed(
        "G000121",
        "Viáticos y alojamiento",
        "OPE",
        "Servicios de hoteles, restaurantes y hospedajes para obligados "
        "a declarar renta.",
    ),
)

# Cuentas PUC placeholder (FC servicios) para poder crear la regla 1:1 con concepto.
# El usuario puede ajustarlas en Contabilidad → Retención por gasto.
CUENTAS_PUC_RETENCION_GASTO_PLACEHOLDER: dict[str, str] = {
    "cuenta_retefuente_declarante": "23652501",
    "cuenta_retefuente_no_declarante": "23652502",
    "cuenta_reteica_declarante": "236801",
    "cuenta_reteica_no_declarante": "236801",
}
