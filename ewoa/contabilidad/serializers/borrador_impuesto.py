"""
Serializers DRF — borrador de impuestos (Fase 1 parametrización + Fase 2 preview).

Validación de tipos y estructura del body; la lógica de negocio vive en los
servicios de parametrización, preview e informe.
"""

from rest_framework import serializers


class BorradorImpuestoParametrizacionItemSerializer(serializers.Serializer):
    """Una fila del lote PUT parametrización: casilla + fórmula opcional."""

    casilla_id = serializers.IntegerField(
        help_text="Id de BorradorImpuestoCasilla (debe coincidir con tipo_impuesto)."
    )
    formula = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        help_text="Expresión PUC. Vacío = diligenciamiento manual en previsualización.",
    )


class BorradorImpuestoGuardarParametrizacionSerializer(serializers.Serializer):
    """Body del PUT /borrador-impuestos/parametrizacion/."""

    tipo_impuesto = serializers.IntegerField(help_text="1=IVA, 2=Retención, 3=ICA.")
    parametrizaciones = BorradorImpuestoParametrizacionItemSerializer(
        many=True,
        help_text="Lista de casillas a crear/actualizar en la misma transacción.",
    )


class BorradorImpuestoPeriodoSerializer(serializers.Serializer):
    """Identificación de período para operaciones de preview (Fase 2)."""

    tipo_impuesto = serializers.IntegerField(help_text="1=IVA, 2=Retención, 3=ICA.")
    anio = serializers.IntegerField(help_text="Año del período contable.")
    mes = serializers.IntegerField(help_text="Mes del período (1–12).")


class BorradorImpuestoValorManualItemSerializer(serializers.Serializer):
    """Un valor manual en la previsualización."""

    casilla_id = serializers.IntegerField()
    ica_actividad_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        help_text="Obligatorio para casillas ICA (tipo_impuesto=3).",
    )
    valor = serializers.DecimalField(
        max_digits=21,
        decimal_places=2,
        required=False,
        allow_null=True,
        help_text="Null o vacío elimina el override manual.",
    )


class BorradorImpuestoGuardarValoresSerializer(BorradorImpuestoPeriodoSerializer):
    """Body del PUT /borrador-impuestos/preview/valores/."""

    valores = BorradorImpuestoValorManualItemSerializer(many=True)


class BorradorImpuestoIcaActividadCrearSerializer(BorradorImpuestoPeriodoSerializer):
    """Body POST /borrador-impuestos/ica/actividades/."""

    municipio = serializers.CharField(max_length=120)
    codigo_actividad = serializers.CharField(
        required=False, allow_blank=True, default=""
    )
    descripcion = serializers.CharField(required=False, allow_blank=True, default="")


class BorradorImpuestoIcaActividadActualizarSerializer(serializers.Serializer):
    """Body PUT /borrador-impuestos/ica/actividades/{id}/."""

    municipio = serializers.CharField(max_length=120, required=False)
    codigo_actividad = serializers.CharField(required=False, allow_blank=True)
    descripcion = serializers.CharField(required=False, allow_blank=True)
    orden = serializers.IntegerField(required=False, min_value=1)
