"""
Helpers pytest — contabilización de nómina.
"""

# pylint: disable=too-many-arguments

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

from django.contrib.auth.models import Permission
from django.db import connection
from django.utils import timezone

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import (
    CentroDeCostoFactory,
    PeriodoFactory,
    TerceroFactory,
)
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    ORIGEN_NOMINA,
)
from ewoa.contabilidad.constants.nomina_contabilidad import (
    BLOQUE_NOM,
    BLOQUE_PAR,
    BLOQUE_PRV,
    CODIGO_CONTRAPARTIDA_DIFERENCIA,
    TERCERO_EMPLEADO,
    TERCERO_ENTIDAD,
    TIPO_REGLA_CONTRAPARTIDA,
    TIPO_REGLA_DEDUCCION,
    TIPO_REGLA_DEVENGO,
    TIPO_REGLA_GASTO,
    TIPO_REGLA_POR_PAGAR,
    TIPO_REGLA_PROVISION,
)
from ewoa.contabilidad.models.nomina_regla_contable import NominaReglaContable
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante
from ewoa.contabilidad.tests.factories import (
    PlanDeCuentasFactory,
    TipoComprobanteConsecutivoFactory,
)
from ewoa.core.queue import EventEnvelope
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.tests.factories import BodegaFactory, CiudadFactory
from ewoa.nomina.models.concepto import NominaConcepto
from ewoa.nomina.models.liquidacion import (
    EstadoNominaChoices,
    NominaConceptoCalculado,
    NominaDetalle,
    NominaEncabezado,
)
from ewoa.nomina.tests.factories import EmpleadoFactory, TipoNominaFactory
from ewoa.users.tests.factories import UserFactory


def cuenta_puc(suffix: str | None = None, **kwargs):
    suf = suffix or uuid4().hex[:4]
    defaults = {
        "tipo_cuenta": TipoCuentaChoices.DETALLE,
        "cuenta_contable": f"51{suf}",
        "descripcion": f"Cuenta {suf}",
        "activo": True,
    }
    defaults.update(kwargs)
    return PlanDeCuentasFactory(**defaults)


def _bodega_col_tiene_codigo_externo() -> bool:
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT 1 FROM information_schema.columns
            WHERE table_name = 'inp_bodega' AND column_name = 'codigo_externo'
            """
        )
        return bool(cur.fetchone())


def _bodega_nomina_test(prefijo: str) -> Bodega:
    """
    Crea bodega de prueba; tolera columna codigo_externo solo en BD.
    """
    if not _bodega_col_tiene_codigo_externo():
        return BodegaFactory(prefijo=prefijo, activo=True)
    cc = CentroDeCostoFactory(activo=True)
    ciudad = CiudadFactory()
    ahora = timezone.now()
    codigo_ext = f"NM-{prefijo}"
    sql = (
        "INSERT INTO inp_bodega (activo, descripcion, prefijo, "
        "maneja_existencias, centro_costo_id, ciudad_id, created_at, "
        "updated_at, codigo_externo) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id"
    )
    params = [
        True,
        f"Bodega nómina {prefijo}",
        prefijo,
        True,
        cc.pk,
        ciudad.pk,
        ahora,
        ahora,
        codigo_ext,
    ]
    with connection.cursor() as cur:
        cur.execute(sql, params)
        bodega_id = cur.fetchone()[0]
    return Bodega.objects.get(pk=bodega_id)


def entorno_comprobante_nomina(*, anio=2026, mes=11, prefijo: str | None = None):
    prefijo = prefijo or uuid4().hex[:5].upper()
    from ewoa.contabilidad.services.tipo_comprobante_nomina_seed_service import (
        asegurar_tipos_comprobante_nomina,
    )

    PeriodoFactory(anio=anio, mes=mes, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = _bodega_nomina_test(prefijo)
    asegurar_tipos_comprobante_nomina()
    tipos = []
    for codigo in ("NOM", "PRV", "PAR"):
        tipo = TipoComprobante.objects.get(codigo=codigo)
        TipoComprobanteConsecutivoFactory(
            tipo_comprobante=tipo,
            bodega=bodega,
            consecutivo=0,
        )
        tipos.append(tipo)
    return bodega, tipos[0]


def envelope_contabilizar_nomina(
    enc_id: int,
    *,
    user_id: int | None = None,
    fecha_contable: str = "2026-11-30",
    correlation_id: str | None = None,
) -> EventEnvelope:
    payload: dict = {
        "origen": ORIGEN_NOMINA,
        "documento_id": enc_id,
        "fecha_contable": fecha_contable,
    }
    if user_id is not None:
        payload["usuario_disparador_id"] = user_id
    return EventEnvelope.create(
        EVENT_CONTABILIZAR_DOCUMENTO,
        tenant_id=1,
        payload=payload,
        correlation_id=correlation_id or f"nomina-{enc_id}",
    )


def usuario_contador_nomina():
    user = UserFactory(is_superuser=True)
    return user


def usuario_reabrir_nomina():
    user = UserFactory(is_superuser=False)
    for codename in ("reabrir", "view_nominaencabezado"):
        user.user_permissions.add(
            Permission.objects.get(
                codename=codename,
                content_type__app_label="nomina",
            )
        )
    return user


def _concepto_linea_liquidacion(codigo: str) -> NominaConcepto:
    if codigo == "CESANTIAS":
        return concepto_nomina(
            codigo,
            tipo=NominaConcepto.Tipo.PROVISION,
            clase=NominaConcepto.Clase.PROVISION,
        )
    if codigo == "SENA":
        return concepto_nomina(
            codigo,
            tipo=NominaConcepto.Tipo.APORTE,
            clase=NominaConcepto.Clase.EMPLEADOR,
        )
    tipo = (
        NominaConcepto.Tipo.DEDUCCION
        if codigo.endswith("_EMP")
        else NominaConcepto.Tipo.DEVENGO
    )
    return concepto_nomina(codigo, tipo=tipo)


def usuario_reglas_nomina():
    user = UserFactory(is_superuser=False)
    for codename in (
        "view_nominareglacontable",
        "change_nominareglacontable",
    ):
        perm = Permission.objects.get(
            codename=codename,
            content_type__app_label="contabilidad",
        )
        user.user_permissions.add(perm)
    return user


def concepto_nomina(
    codigo: str,
    *,
    tipo: str = NominaConcepto.Tipo.DEVENGO,
    clase: str = NominaConcepto.Clase.EMPLEADO,
    nombre: str | None = None,
) -> NominaConcepto:
    obj, _ = NominaConcepto.objects.get_or_create(
        codigo=codigo,
        defaults={
            "nombre": nombre or codigo,
            "tipo": tipo,
            "clase": clase,
            "tipo_valor": NominaConcepto.TipoValor.AUTOMATICO,
            "activo": True,
        },
    )
    return obj


def regla_contable(
    cc,
    *,
    bloque: str,
    codigo: str,
    tipo_regla: str,
    cuenta,
    naturaleza: str,
    tercero_modo: str,
    concepto: NominaConcepto | None = None,
):
    return NominaReglaContable.objects.create(
        centro_costo=cc,
        bloque=bloque,
        codigo_concepto=codigo,
        nomina_concepto=concepto,
        tipo_regla=tipo_regla,
        cuenta_contable=cuenta,
        naturaleza=naturaleza,
        tercero_modo=tercero_modo,
        activo=True,
    )


def nomina_liquidada_con_lineas(
    *,
    cc=None,
    lineas: list[tuple[str, Decimal]] | None = None,
):
    """
    Encabezado liquidado + detalle con conceptos calculados.
    """
    cc = cc or CentroDeCostoFactory(activo=True)
    tipo = TipoNominaFactory(activo=True)
    enc = NominaEncabezado.objects.create(
        tipo_nomina=tipo,
        nombre="Nómina prueba",
        fecha_inicio=date(2026, 11, 1),
        fecha_fin=date(2026, 11, 15),
        estado=EstadoNominaChoices.LIQUIDADA,
    )
    tercero = TerceroFactory(activo=True)
    empleado = EmpleadoFactory(activo=True, tercero=tercero)
    det = NominaDetalle.objects.create(
        encabezado=enc,
        empleado=empleado,
        estado=EstadoNominaChoices.LIQUIDADA,
        centro_costo=cc,
        neto=Decimal("0"),
    )
    filas = lineas or [("SALARIO", Decimal("1000000"))]
    for codigo, valor in filas:
        concepto = _concepto_linea_liquidacion(codigo)
        NominaConceptoCalculado.objects.create(
            detalle=det,
            concepto=concepto,
            codigo=codigo,
            nombre=concepto.nombre,
            tipo=concepto.tipo,
            clase=concepto.clase,
            valor=valor,
        )
    return enc, det, cc


def reglas_nom_cuadre_basico(cc, cuenta_debe, cuenta_haber):
    concepto_sal = concepto_nomina("SALARIO")
    concepto_salud = concepto_nomina(
        "SALUD_EMP",
        tipo=NominaConcepto.Tipo.DEDUCCION,
    )
    regla_contable(
        cc,
        bloque=BLOQUE_NOM,
        codigo="SALARIO",
        tipo_regla=TIPO_REGLA_DEVENGO,
        cuenta=cuenta_debe,
        naturaleza="D",
        tercero_modo=TERCERO_EMPLEADO,
        concepto=concepto_sal,
    )
    regla_contable(
        cc,
        bloque=BLOQUE_NOM,
        codigo="SALUD_EMP",
        tipo_regla=TIPO_REGLA_DEDUCCION,
        cuenta=cuenta_haber,
        naturaleza="C",
        tercero_modo=TERCERO_ENTIDAD,
        concepto=concepto_salud,
    )
    regla_contable(
        cc,
        bloque=BLOQUE_NOM,
        codigo=CODIGO_CONTRAPARTIDA_DIFERENCIA,
        tipo_regla=TIPO_REGLA_CONTRAPARTIDA,
        cuenta=cuenta_puc("9999"),
        naturaleza="D",
        tercero_modo=TERCERO_EMPLEADO,
    )


def reglas_tres_bloques_cuadre(
    cc,
    nom_debe,
    nom_haber,
    prv_gasto,
    prv_provision,
    par_gasto,
    par_por_pagar,
):
    """
    Reglas cuadradas NOM + PRV (CESANTIAS) + PAR (SENA).
    """
    reglas_nom_cuadre_basico(cc, nom_debe, nom_haber)
    c_ces = _concepto_linea_liquidacion("CESANTIAS")
    c_sena = _concepto_linea_liquidacion("SENA")
    regla_contable(
        cc,
        bloque=BLOQUE_PRV,
        codigo="CESANTIAS",
        tipo_regla=TIPO_REGLA_GASTO,
        cuenta=prv_gasto,
        naturaleza="D",
        tercero_modo=TERCERO_EMPLEADO,
        concepto=c_ces,
    )
    regla_contable(
        cc,
        bloque=BLOQUE_PRV,
        codigo="CESANTIAS",
        tipo_regla=TIPO_REGLA_PROVISION,
        cuenta=prv_provision,
        naturaleza="C",
        tercero_modo=TERCERO_EMPLEADO,
        concepto=c_ces,
    )
    regla_contable(
        cc,
        bloque=BLOQUE_PRV,
        codigo=CODIGO_CONTRAPARTIDA_DIFERENCIA,
        tipo_regla=TIPO_REGLA_CONTRAPARTIDA,
        cuenta=cuenta_puc("prv-dif"),
        naturaleza="D",
        tercero_modo=TERCERO_EMPLEADO,
    )
    regla_contable(
        cc,
        bloque=BLOQUE_PAR,
        codigo="SENA",
        tipo_regla=TIPO_REGLA_GASTO,
        cuenta=par_gasto,
        naturaleza="D",
        tercero_modo=TERCERO_ENTIDAD,
        concepto=c_sena,
    )
    regla_contable(
        cc,
        bloque=BLOQUE_PAR,
        codigo="SENA",
        tipo_regla=TIPO_REGLA_POR_PAGAR,
        cuenta=par_por_pagar,
        naturaleza="C",
        tercero_modo=TERCERO_ENTIDAD,
        concepto=c_sena,
    )
    regla_contable(
        cc,
        bloque=BLOQUE_PAR,
        codigo=CODIGO_CONTRAPARTIDA_DIFERENCIA,
        tipo_regla=TIPO_REGLA_CONTRAPARTIDA,
        cuenta=cuenta_puc("par-dif"),
        naturaleza="D",
        tercero_modo=TERCERO_ENTIDAD,
    )
