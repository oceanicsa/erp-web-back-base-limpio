"""Serializers — gastos / retenciones / cuentas contables."""

from __future__ import annotations

from typing import TYPE_CHECKING

from rest_framework import serializers

from ewoa.contabilidad.models.gasto_retencion_cuenta_contable import CUENTAS_API
from ewoa.contabilidad.services.resolver_tarifa_concepto import (
    serializar_tarifas_concepto,
)

if TYPE_CHECKING:
    from ewoa.contabilidad.models.gasto_retencion_cuenta_contable import (
        GastoRetencionCuentaContable,
    )


def serializar_gasto_retencion_api(registro: "GastoRetencionCuentaContable") -> dict:
    """Presentación API de una parametrización (fuera del modelo, SRP)."""
    resultado = {
        "id": registro.pk,
        "gasto": registro.gasto_id,
        "gasto_codigo": registro.gasto_codigo,
        "gasto_nombre": registro.gasto_nombre,
        "gasto_categoria_nombre": registro.gasto_categoria_nombre,
        **serializar_tarifas_concepto(registro.concepto_retencion),
        "tiene_regla": True,
        "estado_configuracion": "CONFIGURADO",
        "created_at": registro.created_at,
        "updated_at": registro.updated_at,
    }
    for api_key in CUENTAS_API:
        cuenta = getattr(registro, api_key, None)
        resultado[api_key] = cuenta.pk if cuenta else None
        resultado[f"{api_key}_cod"] = (
            getattr(cuenta, "cuenta_contable", "") if cuenta else ""
        )
        resultado[f"{api_key}_desc"] = (
            getattr(cuenta, "descripcion", "") if cuenta else ""
        )
    return resultado


class GastoRetencionCuentaContableWriteSerializer(serializers.Serializer):
    """Entrada create/update. Create exige gasto, concepto y cuentas Retefuente."""

    gasto = serializers.IntegerField(required=False)
    concepto_retencion = serializers.IntegerField(required=False)

    def __init__(self, *args, partial: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        self.partial = partial
        for api_key in CUENTAS_API:
            allow_null = api_key in (
                "cuenta_reteica_declarante",
                "cuenta_reteica_no_declarante",
            )
            self.fields[api_key] = serializers.IntegerField(
                required=False, allow_null=allow_null
            )
        if not partial:
            self.fields["gasto"].required = True
            self.fields["concepto_retencion"].required = True
            self.fields["cuenta_retefuente_declarante"].required = True
            self.fields["cuenta_retefuente_no_declarante"].required = True


class GastoRetencionCuentaContableSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    gasto = serializers.IntegerField(read_only=True)
    gasto_codigo = serializers.CharField(read_only=True)
    gasto_nombre = serializers.CharField(read_only=True)
    gasto_categoria_nombre = serializers.CharField(read_only=True)
    concepto_retencion = serializers.IntegerField(allow_null=True, required=False)
    concepto_retencion_desc = serializers.CharField(allow_null=True, required=False)
    concepto_retencion_anio = serializers.IntegerField(allow_null=True, required=False)
    pct_declarante = serializers.CharField(allow_null=True, required=False)
    pct_no_declarante = serializers.CharField(allow_null=True, required=False)
    valor_base_uvt = serializers.CharField(allow_null=True, required=False)
    tiene_regla = serializers.BooleanField(read_only=True)
    estado_configuracion = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True, allow_null=True)
    updated_at = serializers.DateTimeField(read_only=True, allow_null=True)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for api_key in CUENTAS_API:
            self.fields[api_key] = serializers.IntegerField(
                allow_null=True, required=False
            )
            self.fields[f"{api_key}_cod"] = serializers.CharField(
                allow_null=True, required=False
            )
            self.fields[f"{api_key}_desc"] = serializers.CharField(
                allow_null=True, required=False
            )


class GastoRetencionCatalogoSerializer(serializers.Serializer):
    """Fila del catálogo con semáforo de retención."""

    gasto_id = serializers.IntegerField()
    codigo = serializers.CharField()
    nombre = serializers.CharField()
    categoria_nombre = serializers.CharField()
    activo = serializers.BooleanField()
    tiene_regla = serializers.BooleanField()
    estado_configuracion = serializers.CharField()
    regla_id = serializers.IntegerField(allow_null=True)
    concepto_retencion = serializers.IntegerField(allow_null=True)
    concepto_retencion_desc = serializers.CharField(allow_null=True, required=False)
    concepto_retencion_anio = serializers.IntegerField(allow_null=True, required=False)
    pct_declarante = serializers.CharField(allow_null=True, required=False)
    pct_no_declarante = serializers.CharField(allow_null=True, required=False)
    valor_base_uvt = serializers.CharField(allow_null=True, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for api_key in CUENTAS_API:
            self.fields[api_key] = serializers.IntegerField(allow_null=True)
            self.fields[f"{api_key}_cod"] = serializers.CharField(
                allow_null=True, required=False
            )
            self.fields[f"{api_key}_desc"] = serializers.CharField(
                allow_null=True, required=False
            )
