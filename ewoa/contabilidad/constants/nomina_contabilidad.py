"""
Constantes — contabilización de nómina (motor de reglas).
"""

from __future__ import annotations

from django.utils.translation import gettext_lazy as _

BLOQUE_NOM = "nom"
BLOQUE_PRV = "prv"
BLOQUE_PAR = "par"

BLOQUE_CHOICES = (
    (BLOQUE_NOM, _("Nómina")),
    (BLOQUE_PRV, _("Provisiones")),
    (BLOQUE_PAR, _("Parafiscales")),
)

TIPO_REGLA_DEVENGO = "devengo"
TIPO_REGLA_DEDUCCION = "deduccion"
TIPO_REGLA_GASTO = "gasto"
TIPO_REGLA_PROVISION = "provision"
TIPO_REGLA_POR_PAGAR = "por_pagar"
TIPO_REGLA_CONTRAPARTIDA = "contrapartida"

CODIGO_CONTRAPARTIDA_DIFERENCIA = "__CONTRAPARTIDA_DIFERENCIA__"

TERCERO_EMPLEADO = "empleado"
TERCERO_ENTIDAD = "entidad"
TERCERO_SEGUN_ASIENTO = "segun_asiento"

CODIGOS_PARAFISCALES = frozenset({"SENA", "ICBF", "CCF"})
CODIGOS_PROVISION = frozenset(
    {"CESANTIAS", "INT_CESANTIAS", "PRIMA", "VACACIONES_PROV"}
)
CODIGOS_ENTIDAD_SALUD = frozenset({"SALUD_EMP", "SALUD_PAT"})
CODIGOS_ENTIDAD_PENSION = frozenset({"PENSION_EMP", "PENSION_PAT", "FSP"})
CODIGOS_ENTIDAD_ARL = frozenset({"ARL"})
CODIGOS_ENTIDAD_CCF = frozenset({"CCF"})
CODIGOS_ENTIDAD_SENA = frozenset({"SENA"})
CODIGOS_ENTIDAD_ICBF = frozenset({"ICBF"})

# Atributo FK en NominaEncabezado → DocumentoCt por bloque del motor.
FK_DOCUMENTO_CT_POR_BLOQUE = {
    BLOQUE_NOM: "documento_ct_nom_id",
    BLOQUE_PRV: "documento_ct_prv_id",
    BLOQUE_PAR: "documento_ct_par_id",
}
