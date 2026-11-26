"""Estado de historial de recibos CxC (listado transacciones)."""

from decimal import Decimal

from django.db.models import Count, DecimalField, Q, QuerySet, Sum, Value
from django.db.models.functions import Coalesce
from django.utils.translation import gettext as _

from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.models import ReciboCaja, ReciboCuentaBancaria

ESTADOS_HISTORIAL_FILTRO = frozenset({"sin_pago", "anticipo"})


def calcular_estado_historial_recibo(
    *,
    anulado: bool,
    total_caja: Decimal,
    valor_anticipo_aplicado: Decimal,
    cantidad_facturas: int,
) -> str:
    if anulado:
        return "anulado"
    if total_caja == 0 and valor_anticipo_aplicado == 0:
        return "sin_pago"
    if cantidad_facturas == 0 and total_caja > 0:
        return "anticipo"
    return "registrado"


def anotar_metricas_estado_historial(queryset: QuerySet) -> QuerySet:
    """Suma de caja y cantidad de facturas para filtro y serializer."""
    from django.db.models import OuterRef, Subquery

    cuenta_subq = (
        ReciboCuentaBancaria.objects.filter(recibo_caja_id=OuterRef("pk"))
        .values("recibo_caja_id")
        .annotate(s=Sum("valor_recibido"))
        .values("s")[:1]
    )
    return queryset.annotate(
        _total_caja=Coalesce(
            Subquery(cuenta_subq, output_field=DecimalField()),
            Value(Decimal("0")),
            output_field=DecimalField(),
        ),
        _cnt_facturas=Count("facturas_pagadas", distinct=True),
    )


def filtrar_recibos_por_estado_historial(
    queryset: QuerySet, estado_raw: str
) -> QuerySet:
    estado = (estado_raw or "").strip().lower()
    if estado not in ESTADOS_HISTORIAL_FILTRO:
        raise CxcCatalogoError(
            code="CXCREC_006",
            message=_("estado_historial inválido."),
            solution=_("Use estado_historial=sin_pago o anticipo."),
            field="estado_historial",
        )
    qs = anotar_metricas_estado_historial(queryset.filter(anulado=False))
    if estado == "sin_pago":
        return qs.filter(
            Q(valor_anticipo_aplicado=0) | Q(valor_anticipo_aplicado__isnull=True),
            _total_caja=Decimal("0"),
        )
    return qs.filter(
        Q(_cnt_facturas=0, _total_caja__gt=0) | Q(valor_excedente__gt=0),
    )


def metricas_estado_historial_de_recibo(recibo: ReciboCaja) -> tuple[Decimal, int]:
    total = getattr(recibo, "_total_caja", None)
    if total is None:
        total = sum(
            (x.valor_recibido for x in recibo.cuentas_bancarias.all()),
            Decimal("0"),
        )
    cnt = getattr(recibo, "_cnt_facturas", None)
    if cnt is None:
        cnt = recibo.facturas_pagadas.count()
    return Decimal(str(total)), int(cnt)