"""
Importación y exportación del contrato JSON calendario tributario.
"""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, Mapping, Optional

from django.db import router, transaction
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime, parse_time

from ewoa.calendario_tributario.models import (
    CriterioDigito,
    CtuCalendarioAnio,
    CtuCifraIndicador,
    CtuCifraRecargoLaboral,
    CtuObligacionGrupo,
    CtuObligacionPeriodo,
    CtuRetefuenteBaseTarifa,
    CtuVencimiento,
    TipoObligacion,
)

SECCIONES_OBLIGATORIAS_REEMPLAZO = (
    "renta",
    "iva",
    "retefuente",
    "exogena",
    "nomina_electronica",
    "cifras",
)


def validar_contrato_importacion_completa(data: Mapping[str, Any]) -> None:
    """
    Exige todas las secciones antes de borrar datos existentes.
    """
    for key in SECCIONES_OBLIGATORIAS_REEMPLAZO:
        valor = data.get(key)
        if valor is None:
            raise ValueError(f"Falta la sección obligatoria «{key}» en el JSON.")
        if valor == {} or valor == []:
            raise ValueError(
                f"La sección obligatoria «{key}» no puede estar vacía."
            )


def _decimal_json(val: Decimal) -> str:
    return format(val, "f")


def _parse_date(value: str | None, *, contexto: str = "") -> date:
    raw = str(value or "").strip()
    pref = f"{contexto}: " if contexto else ""
    if not raw:
        raise ValueError(f"{pref}La fecha es obligatoria.")
    parsed = parse_date(raw)
    if parsed is None:
        raise ValueError(f"{pref}Fecha inválida «{raw}».")
    return parsed


def _parse_time_opt(value: Optional[str]) -> Optional[time]:
    if not value:
        return None
    try:
        parsed = parse_time(value)
    except ValueError:
        parsed = None
    if parsed is None:
        raise ValueError(f"Hora inválida: {value}")
    return parsed


def _normalizar_dos_digitos_rango(raw: Any) -> str:
    s = str(raw).strip()
    if not s.isdigit():
        raise ValueError(f"Rango debe ser dos dígitos (00–99): {raw}")
    n = int(s)
    if n < 0 or n > 99:
        raise ValueError(f"Rango fuera de 00–99: {raw}")
    return str(n).zfill(2)


def _parse_actualizado_en(data: Mapping[str, Any]) -> Optional[datetime]:
    raw = data.get("actualizado_en")
    if not raw:
        return None
    text = str(raw).replace("Z", "+00:00")
    dt = parse_datetime(text)
    if dt is None:
        raise ValueError(f"actualizado_en inválido: {raw}")
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, timezone=timezone.utc)
    return dt


def _mapa_grupos(cal: CtuCalendarioAnio) -> dict[str, CtuObligacionGrupo]:
    return {g.tipo: g for g in cal.obligacion_grupos.all()}


def _vencimientos_digito_ordenados(
    periodo: CtuObligacionPeriodo,
) -> list[CtuVencimiento]:
    vencs = list(periodo.vencimientos.all())
    vencs.sort(
        key=lambda v: (
            v.digito if v.digito is not None else -1,
            v.id,
        ),
    )
    return vencs


def _vencimientos_grupo_sin_periodo(
    grupo: CtuObligacionGrupo,
) -> list[CtuVencimiento]:
    vencs = [
        v for v in grupo.vencimientos_grupo.all() if v.obligacion_periodo_id is None
    ]
    vencs.sort(key=lambda v: (v.fecha, v.digitos_desde or "", v.id))
    return vencs


def _vencimiento_digito_payload(v: CtuVencimiento) -> dict[str, Any]:
    return {"digito": v.digito, "fecha": v.fecha.isoformat()}


def _vencimiento_rango_payload(v: CtuVencimiento) -> dict[str, Any]:
    return {
        "desde": v.digitos_desde,
        "hasta": v.digitos_hasta,
        "fecha": v.fecha.isoformat(),
    }


def _cuotas_payload(grupo: CtuObligacionGrupo) -> list[dict[str, Any]]:
    cuotas: list[dict[str, Any]] = []
    periodos = list(grupo.periodos.all())
    periodos.sort(key=lambda p: (p.orden, p.numero or 0, p.id))
    for periodo in periodos:
        vencs = _vencimientos_digito_ordenados(periodo)
        item: dict[str, Any] = {
            "numero": periodo.numero,
            "etiqueta": periodo.etiqueta,
            "mes_presentacion": periodo.mes_presentacion,
            "vencimientos": [_vencimiento_digito_payload(v) for v in vencs],
        }
        cuotas.append(item)
    return cuotas


def _periodos_iva_payload(grupo: CtuObligacionGrupo) -> list[dict[str, Any]]:
    resultado: list[dict[str, Any]] = []
    filas = list(grupo.periodos.all())
    filas.sort(key=lambda p: (p.orden, p.codigo or "", p.id))
    for periodo in filas:
        vencs = _vencimientos_digito_ordenados(periodo)
        item: dict[str, Any] = {
            "codigo": periodo.codigo,
            "etiqueta": periodo.etiqueta,
            "periodo_desde": (
                periodo.periodo_desde.isoformat() if periodo.periodo_desde else None
            ),
            "periodo_hasta": (
                periodo.periodo_hasta.isoformat() if periodo.periodo_hasta else None
            ),
            "mes_presentacion": periodo.mes_presentacion,
            "anio_presentacion": periodo.anio_presentacion,
            "vencimientos": [_vencimiento_digito_payload(v) for v in vencs],
        }
        resultado.append(item)
    return resultado


def _periodos_retefuente_payload(grupo: CtuObligacionGrupo) -> list[dict[str, Any]]:
    resultado: list[dict[str, Any]] = []
    filas = list(grupo.periodos.all())
    filas.sort(key=lambda p: (p.orden, p.mes_obligacion or 0, p.id))
    for periodo in filas:
        vencs = _vencimientos_digito_ordenados(periodo)
        item: dict[str, Any] = {
            "mes_obligacion": periodo.mes_obligacion,
            "etiqueta": periodo.etiqueta,
            "mes_presentacion": periodo.mes_presentacion,
            "anio_presentacion": periodo.anio_presentacion,
            "vencimientos": [_vencimiento_digito_payload(v) for v in vencs],
        }
        resultado.append(item)
    return resultado


# pylint: disable=too-many-locals,too-many-branches,too-many-statements
def export_calendario_json(calendario: CtuCalendarioAnio) -> dict[str, Any]:
    cal = CtuCalendarioAnio.objects.prefetch_related(
        "obligacion_grupos__periodos__vencimientos",
        "obligacion_grupos__vencimientos_grupo",
        "retefuente_bases",
        "cifra_indicadores",
        "cifra_recargos",
    ).get(pk=calendario.pk)
    grupos = _mapa_grupos(cal)

    payload: dict[str, Any] = {
        "schema_version": cal.schema_version,
        "anio": cal.anio,
        "pais": cal.pais,
        "actualizado_en": cal.actualizado_en.astimezone(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z"),
        "fuente": cal.fuente or "",
    }

    renta: dict[str, Any] = {}
    for tipo, key in (
        (TipoObligacion.RENTA_GRANDES, "grandes_contribuyentes"),
        (TipoObligacion.RENTA_JURIDICAS, "personas_juridicas"),
    ):
        grupo = grupos.get(tipo)
        if grupo:
            renta[key] = {
                "criterio_tipo": grupo.criterio_tipo,
                "cuotas": _cuotas_payload(grupo),
            }

    grupo_nat = grupos.get(TipoObligacion.RENTA_NATURALES)
    if grupo_nat:
        vencs = _vencimientos_grupo_sin_periodo(grupo_nat)
        renta["personas_naturales"] = {
            "criterio_tipo": grupo_nat.criterio_tipo,
            "documento": grupo_nat.documento or None,
            "vencimientos": [_vencimiento_rango_payload(v) for v in vencs],
        }
    if renta:
        payload["renta"] = renta

    iva: dict[str, Any] = {}
    for tipo, key in (
        (TipoObligacion.IVA_BIMESTRAL, "bimestral"),
        (TipoObligacion.IVA_CUATRIMESTRAL, "cuatrimestral"),
    ):
        grupo = grupos.get(tipo)
        if grupo:
            iva[key] = {
                "criterio_tipo": grupo.criterio_tipo,
                "periodos": _periodos_iva_payload(grupo),
            }
    if iva:
        payload["iva"] = iva

    grupo_rf = grupos.get(TipoObligacion.RETEFUENTE_DECL)
    bases = list(cal.retefuente_bases.all())
    bases.sort(key=lambda b: (b.orden, b.id))
    if grupo_rf or bases:
        retefuente: dict[str, Any] = {}
        if grupo_rf:
            decl: dict[str, Any] = {
                "criterio_tipo": grupo_rf.criterio_tipo,
                "periodos": _periodos_retefuente_payload(grupo_rf),
            }
            if grupo_rf.periodicidad:
                decl["periodicidad"] = grupo_rf.periodicidad
            retefuente["declaracion"] = decl
        if bases:
            retefuente["bases_y_tarifas"] = [
                {
                    "codigo": b.codigo,
                    "concepto": b.concepto,
                    "base_minima_uvt": _decimal_json(b.base_minima_uvt),
                    "base_minima_pesos": b.base_minima_pesos,
                    "porcentaje_retencion": _decimal_json(b.porcentaje_retencion),
                    **(
                        {"declarante": b.declarante} if b.declarante is not None else {}
                    ),
                }
                for b in bases
            ]
        payload["retefuente"] = retefuente

    exogena: dict[str, Any] = {}
    anio_gravable = None
    for tipo, key in (
        (TipoObligacion.EXOGENA_GRANDES, "grandes_contribuyentes"),
        (TipoObligacion.EXOGENA_JUR_NAT, "personas_juridicas_y_naturales"),
    ):
        grupo = grupos.get(tipo)
        if not grupo:
            continue
        if grupo.anio_gravable:
            anio_gravable = grupo.anio_gravable
        vencs = _vencimientos_grupo_sin_periodo(grupo)
        if grupo.criterio_tipo == CriterioDigito.ULTIMO_DIGITO:
            vencs.sort(key=lambda v: (v.digito if v.digito is not None else -1, v.id))
        if grupo.criterio_tipo == CriterioDigito.ULTIMO_DIGITO:
            items = [_vencimiento_digito_payload(v) for v in vencs]
        else:
            items = [_vencimiento_rango_payload(v) for v in vencs]
        exogena[key] = {
            "criterio_tipo": grupo.criterio_tipo,
            "vencimientos": items,
        }
    if exogena:
        if anio_gravable:
            exogena["anio_gravable"] = anio_gravable
        payload["exogena"] = exogena

    grupo_nom = grupos.get(TipoObligacion.NOMINA_ELECTRONICA)
    if grupo_nom:
        plazos: list[dict[str, Any]] = []
        periodos_nom = list(grupo_nom.periodos.all())
        periodos_nom.sort(
            key=lambda p: (p.orden, p.anio_nomina or 0, p.mes_nomina or 0, p.id),
        )
        for periodo in periodos_nom:
            vencs = list(periodo.vencimientos.all())
            vencs.sort(key=lambda v: (v.fecha, v.id))
            venc = vencs[0] if vencs else None
            if not venc:
                continue
            plazos.append(
                {
                    "mes_nomina": periodo.mes_nomina,
                    "anio_nomina": periodo.anio_nomina,
                    "fecha_limite_envio": venc.fecha.isoformat(),
                }
            )
        payload["nomina_electronica"] = {
            "regla": grupo_nom.regla,
            "plazos": plazos,
        }

    anios_cifras = sorted(
        {row.anio_cifras for row in cal.cifra_indicadores.all()}
        | {row.anio_cifras for row in cal.cifra_recargos.all()}
    )
    if anios_cifras:
        bloques: list[dict[str, Any]] = []
        indicadores_por_anio: dict[int, list[CtuCifraIndicador]] = {}
        for row in cal.cifra_indicadores.all():
            indicadores_por_anio.setdefault(row.anio_cifras, []).append(row)
        recargos_por_anio: dict[int, list[CtuCifraRecargoLaboral]] = {}
        for row in cal.cifra_recargos.all():
            recargos_por_anio.setdefault(row.anio_cifras, []).append(row)
        for anio_c in anios_cifras:
            indicadores = {
                row.clave: _decimal_json(row.valor)
                for row in indicadores_por_anio.get(anio_c, [])
            }
            recargos = []
            recs = recargos_por_anio.get(anio_c, [])
            recs.sort(key=lambda r: (r.orden, r.id))
            for rec in recs:
                item: dict[str, Any] = {
                    "codigo": rec.codigo,
                    "nombre": rec.nombre,
                    "porcentaje_recargo": _decimal_json(rec.porcentaje_recargo),
                    "factor": _decimal_json(rec.factor),
                }
                if rec.horario_desde:
                    item["horario_desde"] = rec.horario_desde.strftime("%H:%M")
                if rec.horario_hasta:
                    item["horario_hasta"] = rec.horario_hasta.strftime("%H:%M")
                if rec.nota:
                    item["nota"] = rec.nota
                recargos.append(item)
            bloques.append(
                {
                    "anio": anio_c,
                    "indicadores": indicadores,
                    "recargos_laborales": recargos,
                }
            )
        payload["cifras"] = bloques

    return payload


def _limpiar_datos_hijos(calendario: CtuCalendarioAnio) -> None:
    CtuObligacionGrupo.objects.filter(calendario_anio=calendario).delete()
    CtuRetefuenteBaseTarifa.objects.filter(calendario_anio=calendario).delete()
    CtuCifraIndicador.objects.filter(calendario_anio=calendario).delete()
    CtuCifraRecargoLaboral.objects.filter(calendario_anio=calendario).delete()


def _crear_grupo(
    calendario: CtuCalendarioAnio,
    tipo: str,
    criterio: str,
    **extra: Any,
) -> CtuObligacionGrupo:
    return CtuObligacionGrupo.objects.create(
        calendario_anio=calendario,
        tipo=tipo,
        criterio_tipo=criterio,
        **extra,
    )


def _guardar_vencimientos_digito(
    grupo: CtuObligacionGrupo,
    periodo: Optional[CtuObligacionPeriodo],
    items: list[Mapping[str, Any]],
) -> None:
    for raw in items:
        CtuVencimiento.objects.create(
            obligacion_grupo=grupo,
            obligacion_periodo=periodo,
            digito=int(raw["digito"]),
            fecha=_parse_date(raw["fecha"]),
        )


def _guardar_vencimientos_rango(
    grupo: CtuObligacionGrupo,
    periodo: Optional[CtuObligacionPeriodo],
    items: list[Mapping[str, Any]],
) -> None:
    for raw in items:
        CtuVencimiento.objects.create(
            obligacion_grupo=grupo,
            obligacion_periodo=periodo,
            digitos_desde=_normalizar_dos_digitos_rango(raw["desde"]),
            digitos_hasta=_normalizar_dos_digitos_rango(raw["hasta"]),
            fecha=_parse_date(raw["fecha"]),
        )


def _importar_renta(calendario: CtuCalendarioAnio, renta: Mapping[str, Any]) -> None:
    for json_key, tipo in (
        ("grandes_contribuyentes", TipoObligacion.RENTA_GRANDES),
        ("personas_juridicas", TipoObligacion.RENTA_JURIDICAS),
    ):
        block = renta.get(json_key)
        if not block:
            continue
        grupo = _crear_grupo(
            calendario,
            tipo,
            block.get("criterio_tipo", CriterioDigito.ULTIMO_DIGITO),
        )
        for orden, cuota in enumerate(block.get("cuotas") or []):
            periodo = CtuObligacionPeriodo.objects.create(
                obligacion_grupo=grupo,
                numero=cuota.get("numero"),
                etiqueta=cuota.get("etiqueta", ""),
                mes_presentacion=cuota.get("mes_presentacion"),
                orden=orden,
            )
            _guardar_vencimientos_digito(
                grupo, periodo, list(cuota.get("vencimientos") or [])
            )

    naturales = renta.get("personas_naturales")
    if naturales:
        grupo = _crear_grupo(
            calendario,
            TipoObligacion.RENTA_NATURALES,
            naturales.get("criterio_tipo", CriterioDigito.RANGO_DOS_DIGITOS),
            documento=naturales.get("documento") or "",
        )
        _guardar_vencimientos_rango(
            grupo, None, list(naturales.get("vencimientos") or [])
        )


def _importar_iva(calendario: CtuCalendarioAnio, iva: Mapping[str, Any]) -> None:
    mapping = (
        ("bimestral", TipoObligacion.IVA_BIMESTRAL),
        ("cuatrimestral", TipoObligacion.IVA_CUATRIMESTRAL),
    )
    for json_key, tipo in mapping:
        block = iva.get(json_key)
        if not block:
            continue
        grupo = _crear_grupo(
            calendario,
            tipo,
            block.get("criterio_tipo", CriterioDigito.ULTIMO_DIGITO),
        )
        for orden, per in enumerate(block.get("periodos") or []):
            periodo = CtuObligacionPeriodo.objects.create(
                obligacion_grupo=grupo,
                codigo=per.get("codigo") or "",
                etiqueta=per.get("etiqueta", ""),
                mes_presentacion=per.get("mes_presentacion"),
                anio_presentacion=per.get("anio_presentacion"),
                periodo_desde=(
                    _parse_date(per["periodo_desde"])
                    if per.get("periodo_desde")
                    else None
                ),
                periodo_hasta=(
                    _parse_date(per["periodo_hasta"])
                    if per.get("periodo_hasta")
                    else None
                ),
                orden=orden,
            )
            _guardar_vencimientos_digito(
                grupo, periodo, list(per.get("vencimientos") or [])
            )


def _importar_retefuente(
    calendario: CtuCalendarioAnio, retefuente: Mapping[str, Any]
) -> None:
    decl = retefuente.get("declaracion")
    if decl:
        grupo = _crear_grupo(
            calendario,
            TipoObligacion.RETEFUENTE_DECL,
            decl.get("criterio_tipo", CriterioDigito.ULTIMO_DIGITO),
            periodicidad=decl.get("periodicidad") or "",
        )
        for orden, per in enumerate(decl.get("periodos") or []):
            periodo = CtuObligacionPeriodo.objects.create(
                obligacion_grupo=grupo,
                mes_obligacion=per.get("mes_obligacion"),
                etiqueta=per.get("etiqueta", ""),
                mes_presentacion=per.get("mes_presentacion"),
                anio_presentacion=per.get("anio_presentacion"),
                orden=orden,
            )
            _guardar_vencimientos_digito(
                grupo, periodo, list(per.get("vencimientos") or [])
            )

    for orden, row in enumerate(retefuente.get("bases_y_tarifas") or []):
        declarante = row.get("declarante")
        CtuRetefuenteBaseTarifa.objects.create(
            calendario_anio=calendario,
            codigo=row["codigo"],
            concepto=row["concepto"],
            declarante=declarante if declarante is not None else None,
            base_minima_uvt=Decimal(str(row.get("base_minima_uvt", 0))),
            base_minima_pesos=int(row.get("base_minima_pesos", 0)),
            porcentaje_retencion=Decimal(str(row["porcentaje_retencion"])),
            orden=orden,
        )


def _importar_exogena(
    calendario: CtuCalendarioAnio, exogena: Mapping[str, Any]
) -> None:
    anio_gravable = exogena.get("anio_gravable")
    for json_key, tipo in (
        ("grandes_contribuyentes", TipoObligacion.EXOGENA_GRANDES),
        ("personas_juridicas_y_naturales", TipoObligacion.EXOGENA_JUR_NAT),
    ):
        block = exogena.get(json_key)
        if not block:
            continue
        criterio = block.get("criterio_tipo", CriterioDigito.ULTIMO_DIGITO)
        grupo = _crear_grupo(
            calendario,
            tipo,
            criterio,
            anio_gravable=anio_gravable,
        )
        vencs = list(block.get("vencimientos") or [])
        if criterio == CriterioDigito.ULTIMO_DIGITO:
            _guardar_vencimientos_digito(grupo, None, vencs)
        else:
            _guardar_vencimientos_rango(grupo, None, vencs)


def _importar_nomina(calendario: CtuCalendarioAnio, nomina: Mapping[str, Any]) -> None:
    grupo = _crear_grupo(
        calendario,
        TipoObligacion.NOMINA_ELECTRONICA,
        CriterioDigito.NINGUNO,
        regla=nomina.get("regla") or "",
    )
    for orden, plazo in enumerate(nomina.get("plazos") or []):
        periodo = CtuObligacionPeriodo.objects.create(
            obligacion_grupo=grupo,
            mes_nomina=plazo.get("mes_nomina"),
            anio_nomina=plazo.get("anio_nomina"),
            etiqueta=f"Nómina {plazo.get('mes_nomina')}/{plazo.get('anio_nomina')}",
            orden=orden,
        )
        CtuVencimiento.objects.create(
            obligacion_grupo=grupo,
            obligacion_periodo=periodo,
            fecha=_parse_date(plazo["fecha_limite_envio"]),
        )


def _importar_cifras(
    calendario: CtuCalendarioAnio, cifras: list[Mapping[str, Any]]
) -> None:
    for bloque in cifras:
        anio_c = int(bloque["anio"])
        indicadores = bloque.get("indicadores") or {}
        for clave, valor in indicadores.items():
            CtuCifraIndicador.objects.create(
                calendario_anio=calendario,
                anio_cifras=anio_c,
                clave=str(clave),
                valor=Decimal(str(valor)),
            )
        for orden, rec in enumerate(bloque.get("recargos_laborales") or []):
            CtuCifraRecargoLaboral.objects.create(
                calendario_anio=calendario,
                anio_cifras=anio_c,
                codigo=rec["codigo"],
                nombre=rec["nombre"],
                porcentaje_recargo=Decimal(str(rec.get("porcentaje_recargo", 0))),
                factor=Decimal(str(rec.get("factor", 0))),
                horario_desde=_parse_time_opt(rec.get("horario_desde")),
                horario_hasta=_parse_time_opt(rec.get("horario_hasta")),
                nota=rec.get("nota") or "",
                orden=orden,
            )


def _using_db_calendario(calendario: CtuCalendarioAnio) -> str:
    if calendario._state.db:
        return calendario._state.db
    return router.db_for_write(CtuCalendarioAnio)


def importar_calendario_json(
    calendario: CtuCalendarioAnio,
    data: Mapping[str, Any],
    *,
    reemplazar: bool = True,
) -> CtuCalendarioAnio:
    using = _using_db_calendario(calendario)
    with transaction.atomic(using=using):
        return _importar_calendario_json_en_db(
            calendario,
            data,
            reemplazar=reemplazar,
            using=using,
        )


def _importar_calendario_json_en_db(
    calendario: CtuCalendarioAnio,
    data: Mapping[str, Any],
    *,
    reemplazar: bool,
    using: str,
) -> CtuCalendarioAnio:
    if int(data.get("anio", 0)) != calendario.anio:
        raise ValueError("El año del JSON no coincide con el calendario.")

    if reemplazar:
        validar_contrato_importacion_completa(data)
        _limpiar_datos_hijos(calendario)

    schema_version = int(data.get("schema_version", 1))
    pais = (data.get("pais") or "CO")[:2]
    fuente = data.get("fuente") or ""

    renta = data.get("renta")
    if renta:
        _importar_renta(calendario, renta)
    iva = data.get("iva")
    if iva:
        _importar_iva(calendario, iva)
    retefuente = data.get("retefuente")
    if retefuente:
        _importar_retefuente(calendario, retefuente)
    exogena = data.get("exogena")
    if exogena:
        _importar_exogena(calendario, exogena)
    nomina = data.get("nomina_electronica")
    if nomina:
        _importar_nomina(calendario, nomina)
    cifras = data.get("cifras")
    if cifras:
        _importar_cifras(calendario, list(cifras))

    update_fields: dict[str, Any] = {
        "schema_version": schema_version,
        "pais": pais,
        "fuente": fuente,
        "publicado": True,
    }
    actualizado = _parse_actualizado_en(data)
    if actualizado is not None:
        update_fields["actualizado_en"] = actualizado
    CtuCalendarioAnio.objects.using(using).filter(pk=calendario.pk).update(
        **update_fields,
    )
    calendario.refresh_from_db(using=using)
    return calendario


def obtener_calendario_publicado(anio: int) -> Optional[CtuCalendarioAnio]:
    return CtuCalendarioAnio.objects.filter(anio=anio, publicado=True).first()
