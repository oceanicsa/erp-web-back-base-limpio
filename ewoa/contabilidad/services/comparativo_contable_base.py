"""Utilidades compartidas para informes comparativos contables.

Esta base alimenta los cuatro informes comparativos:

- **Tercero** (`ComparativoTerceroService`): movimiento neto mensual por cuenta y NIT.
- **Cuenta período** (`ComparativoCuentaPeriodoService`): dos períodos contables sobre cuentas dadas.
- **Grupos de cuentas** (`ComparativoGruposCuentasService`): dos grupos de cuentas mes a mes en un año.
- **Cuentas rango períodos** (`ComparativoCuentasRangoPeriodosService`): columnas por mes en un rango,
  con modos CT / CC / CT-CC.

Responsabilidades de esta clase:

- Parseo y validación de parámetros comunes (listas de IDs, períodos, ``valor_de``).
- Agregación de ``SaldoContable`` por cuenta, tercero y centro de costo.
- Construcción del árbol del PUC para PDF/Excel/JSON.
- Escalado y formateo de importes (incluido ``valores_en_miles``).
- Contexto de empresa y generación de PDF.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from ewoa.common.errors.errores_centro_costo import CentroCostoNotFoundError
from ewoa.common.errors.errores_periodo import PeriodoNotFoundError
from ewoa.common.errors.errores_tercero import TerceroNotFoundError
from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.models.tercero import Tercero
from ewoa.common.utils.periodo_utils import obtener_periodo
from ewoa.contabilidad.errors.errores_contabilidad import PlanDeCuentasNoEncontradaError
from ewoa.contabilidad.errors.errores_informe_comparativo import (
    ComparativoDatoRequeridoError,
    ComparativoDatosInvalidosError,
    ComparativoPermissionError,
)
from ewoa.contabilidad.models.documento_ct_item import (
    DebitoCreditoChoices,
    DocumentoCtItem,
)
from ewoa.contabilidad.models.plan_de_cuentas import (
    NaturalezaChoices,
    PlanDeCuentas,
    TipoCuentaChoices,
)
from ewoa.contabilidad.models.saldo_contable import SaldoContable
from ewoa.contabilidad.services.comparativo_constants import (
    PresentacionComparativo,
    ValorDeComparativo,
)
from ewoa.contabilidad.utils.puc_cuenta import (
    cuenta_visible_nivel,
    expandir_cuentas_detalle,
    ids_detalle_para_saldos,
)
from ewoa.utils.formatters import formato_colombiano
from ewoa.utils.request_parsers import parse_bool_param, parse_int_param

# Re-export para servicios que importan desde la base.
PRESENTACIONES_VALIDAS = PresentacionComparativo.VALIDAS


@dataclass
class SaldoBucket:
    """Acumulado de saldos contables para una llave (cuenta, tercero, centro)."""

    saldo_anterior: Decimal = Decimal("0")
    total_debitos: Decimal = Decimal("0")
    total_creditos: Decimal = Decimal("0")

    @property
    def saldo_final(self) -> Decimal:
        """Saldo al cierre del período: anterior + débitos − créditos."""
        return self.saldo_anterior + self.total_debitos - self.total_creditos


class ComparativoContableBase:
    """Helpers compartidos por los servicios de informes comparativos."""

    @staticmethod
    def validar_permiso(user) -> None:
        """Exige usuario autenticado con permiso ``contabilidad.view_plandecuentas``."""
        if not user or not user.is_authenticated:
            raise ComparativoPermissionError()
        if not user.has_perm("contabilidad.view_plandecuentas"):
            raise ComparativoPermissionError()

    @classmethod
    def parse_int_list(
        cls, query_params, field: str, *, required: bool = False
    ) -> list[int]:
        """Parsea listas enteras desde query (``campo=1,2`` o ``campo[]=1&campo[]=2``)."""
        if hasattr(query_params, "getlist"):
            raw_values = list(query_params.getlist(field))
            raw_values.extend(query_params.getlist(f"{field}[]"))
        else:
            raw_values = [query_params.get(field, "")]
        result: list[int] = []
        invalid_parts: list[str] = []
        for raw in raw_values:
            if raw is None:
                continue
            for part in str(raw).split(","):
                part = part.strip()
                if not part:
                    continue
                try:
                    result.append(int(part))
                except (TypeError, ValueError):
                    invalid_parts.append(part)
        if invalid_parts:
            raise ComparativoDatosInvalidosError(
                f"El campo {field.replace('_', ' ')} contiene valores no válidos: "
                f"{', '.join(invalid_parts)}.",
                field=field,
            )
        if required and not result:
            raise ComparativoDatoRequeridoError(field)
        return list(dict.fromkeys(result))

    @classmethod
    def validar_periodo(cls, anio: int, mes: int) -> None:
        """Comprueba que el período exista en el catálogo de períodos de la empresa."""
        if obtener_periodo(anio, mes) is None:
            raise PeriodoNotFoundError()

    @classmethod
    def validar_cuentas(cls, cuenta_ids: list[int]) -> list[PlanDeCuentas]:
        """Resuelve cuentas activas; lanza error si falta algún ID."""
        if not cuenta_ids:
            return []
        cuentas = list(PlanDeCuentas.objects.filter(id__in=cuenta_ids))
        if len(cuentas) != len(set(cuenta_ids)):
            raise PlanDeCuentasNoEncontradaError()
        return cuentas

    @classmethod
    def validar_terceros(cls, tercero_ids: list[int]) -> None:
        """Comprueba que todos los terceros indicados existan."""
        if not tercero_ids:
            return
        encontrados = Tercero.objects.filter(id__in=tercero_ids).count()
        if encontrados != len(set(tercero_ids)):
            raise TerceroNotFoundError()

    @classmethod
    def validar_centros(cls, centro_ids: list[int]) -> None:
        """Comprueba que todos los centros de costo indicados existan."""
        if not centro_ids:
            return
        encontrados = CentroDeCosto.objects.filter(id__in=centro_ids).count()
        if encontrados != len(set(centro_ids)):
            raise CentroCostoNotFoundError()

    @staticmethod
    def valor_de_param(
        query_params, default: str = ValorDeComparativo.DEBITO_CREDITO
    ) -> str:
        """Lee ``valor_de``: ``SF`` (saldo final) o ``DC`` (débitos − créditos según naturaleza)."""
        valor = (query_params.get("valor_de") or default).strip().upper()
        if valor not in ValorDeComparativo.VALIDOS:
            raise ComparativoDatosInvalidosError(
                "valor_de debe ser SF o DC.",
                field="valor_de",
            )
        return valor

    @staticmethod
    def valores_en_miles_param(query_params, default: bool = False) -> bool:
        """Indica si los importes del informe deben expresarse en miles de pesos."""
        return bool(parse_bool_param(query_params, "valores_en_miles", default=default))

    @classmethod
    def formatear_valor(cls, valor: Decimal | float, en_miles: bool) -> str:
        """Formatea un importe con ``formato_colombiano``, escalando a miles si aplica."""
        return formato_colombiano(cls.escalar_miles(valor, en_miles), decimales=2)

    @classmethod
    def escalar_miles(cls, valor: Decimal | float | int, en_miles: bool) -> Decimal:
        """Divide entre 1000 cuando ``en_miles`` es verdadero."""
        num = Decimal(str(valor))
        if en_miles:
            return num / Decimal("1000")
        return num

    @classmethod
    def float_informe(cls, valor: Decimal | float | int, en_miles: bool) -> float:
        """Convierte un importe a ``float`` para JSON, aplicando escala en miles."""
        return float(cls.escalar_miles(valor, en_miles))

    @classmethod
    def floats_informe(
        cls,
        valores: list[Decimal | float | int],
        en_miles: bool,
    ) -> list[float]:
        """Aplica ``float_informe`` a una lista de importes."""
        return [cls.float_informe(v, en_miles) for v in valores]

    @classmethod
    def tiene_movimiento(cls, valores: list[Decimal | float | int] | None) -> bool:
        """True si algún valor de la columna/período es distinto de cero."""
        for valor in valores or []:
            if Decimal(str(valor)) != 0:
                return True
        return False

    @classmethod
    def filtrar_arbol_con_movimiento(
        cls, nodos: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Elimina cuentas del árbol sin movimiento en ninguna columna ni en hijos."""
        resultado: list[dict[str, Any]] = []
        for nodo in nodos or []:
            hijos = cls.filtrar_arbol_con_movimiento(nodo.get("hijos") or [])
            if hijos or cls.tiene_movimiento(nodo.get("valores")):
                resultado.append({**nodo, "hijos": hijos})
        return resultado

    @classmethod
    def valor_desde_bucket(
        cls,
        bucket: SaldoBucket | None,
        naturaleza: str,
        valor_de: str,
    ) -> Decimal:
        """Obtiene el importe a mostrar según ``valor_de`` y la naturaleza de la cuenta."""
        data = bucket or SaldoBucket()
        if valor_de == ValorDeComparativo.SALDO_FINAL:
            return data.saldo_final
        if naturaleza == NaturalezaChoices.CREDITO:
            return data.total_creditos - data.total_debitos
        return data.total_debitos - data.total_creditos

    @classmethod
    def porcentaje_variacion(cls, base: Decimal, comparado: Decimal) -> Decimal | None:
        """Variación porcentual: ``(comparado / base * 100) - 100``; ``None`` si la base es cero."""
        if base == 0:
            return None
        return (comparado * Decimal("100") / base) - Decimal("100")

    @classmethod
    def cuentas_visibles(
        cls,
        cuentas: list[PlanDeCuentas],
        presentacion: str,
    ) -> list[PlanDeCuentas]:
        """Filtra cuentas según presentación T / M / D / N1..N6."""
        presentacion = presentacion.upper()
        if presentacion not in PresentacionComparativo.VALIDAS:
            raise ComparativoDatosInvalidosError(
                "presentacion no es válida.",
                field="presentacion",
            )
        if presentacion == PresentacionComparativo.TODAS:
            return cuentas
        if presentacion == PresentacionComparativo.MAYORES:
            return [c for c in cuentas if c.tipo_cuenta == TipoCuentaChoices.MAYOR]
        if presentacion == PresentacionComparativo.DETALLE:
            return [c for c in cuentas if c.tipo_cuenta == TipoCuentaChoices.DETALLE]
        if PresentacionComparativo.es_nivel(presentacion):
            nivel = PresentacionComparativo.nivel(presentacion)
            return [
                c for c in cuentas if cuenta_visible_nivel(c.cuenta_contable, nivel)
            ]
        return cuentas

    @classmethod
    def construir_arbol_cuentas(
        cls,
        cuentas: list[PlanDeCuentas],
        valores: dict[int, list[Decimal]] | dict[int, Decimal],
        *,
        columnas: int = 1,
    ) -> list[dict[str, Any]]:
        """Arma el árbol jerárquico del PUC con totales en cuentas mayores."""
        cuenta_by_id = {c.id: c for c in cuentas}
        visible_ids = {c.id for c in cuentas}
        hijos_map: dict[int | None, list[PlanDeCuentas]] = {}

        def _padre_visible(cuenta: PlanDeCuentas) -> int | None:
            """
            Padre inmediato que también está en el set del informe.

            Si el padre (o la cadena) no forma parte del árbol expandido —p. ej.
            se filtró solo la cuenta detalle— la cuenta se trata como raíz para
            que no quede huérfana y el PDF/Excel muestren filas vacías.
            """
            pid = cuenta.cuenta_padre_id
            while pid is not None and pid not in visible_ids:
                padre = cuenta_by_id.get(pid)
                if padre is None:
                    return None
                pid = padre.cuenta_padre_id
            return pid

        for cuenta in cuentas:
            hijos_map.setdefault(_padre_visible(cuenta), []).append(cuenta)

        def _valores_cuenta(cuenta_id: int) -> list[Decimal]:
            raw = valores.get(cuenta_id, [])
            if isinstance(raw, Decimal):
                return [raw]
            return list(raw)

        def _visitar(padre_id: int | None, nivel: int) -> list[dict[str, Any]]:
            nodos: list[dict[str, Any]] = []
            for cuenta in sorted(
                hijos_map.get(padre_id, []), key=lambda c: c.cuenta_contable
            ):
                hijos = _visitar(cuenta.id, nivel + 1)
                vals = _valores_cuenta(cuenta.id)
                if columnas > 1 and len(vals) < columnas:
                    vals = vals + [Decimal("0")] * (columnas - len(vals))
                # Con hijos: siempre consolidar (no solo si tipo=MAYOR).
                # En PUC real a veces el nivel intermedio (143505) está como
                # detalle y el padre quedaba en 0 al sumar solo ese nodo.
                if hijos:

                    def _as_dec(v: Any) -> Decimal:
                        return v if isinstance(v, Decimal) else Decimal(str(v or 0))

                    if columnas == 1:
                        vals = [
                            sum(
                                (_as_dec(h["valores"][0]) for h in hijos),
                                Decimal("0"),
                            )
                        ]
                    else:
                        vals = [
                            sum(
                                (_as_dec(h["valores"][i]) for h in hijos),
                                Decimal("0"),
                            )
                            for i in range(columnas)
                        ]
                        # Comparativo cuenta–período: [p1, p2, diff, %]
                        # El % no se suma; se recalcula sobre los consolidados.
                        if columnas == 4:
                            p1, p2 = vals[0], vals[1]
                            vals[2] = p1 - p2
                            pct = cls.porcentaje_variacion(p1, p2)
                            vals[3] = pct if pct is not None else Decimal("0")
                nodos.append(
                    {
                        "cuenta": cuenta.cuenta_contable,
                        "nombre_cuenta": cuenta.descripcion,
                        "es_mayor": cuenta.tipo_cuenta == TipoCuentaChoices.MAYOR
                        or bool(hijos),
                        "indent": nivel,
                        "valores": vals,
                        "hijos": hijos,
                    }
                )
            return nodos

        return _visitar(None, 0)

    @classmethod
    def agregar_saldos_periodo(
        cls,
        anio: int,
        mes: int,
        cuenta_ids: set[int] | None = None,
        centro_ids: list[int] | None = None,
    ) -> dict[tuple[int, int | None, int | None], SaldoBucket]:
        """Lee ``SaldoContable`` de un período y agrupa por cuenta, tercero y centro."""
        qs = SaldoContable.objects.filter(anio=anio, mes=mes)
        if cuenta_ids is not None:
            qs = qs.filter(cuenta_contable_id__in=cuenta_ids)
        if centro_ids:
            qs = qs.filter(centro_costo_id__in=centro_ids)
        resultado: dict[tuple[int, int | None, int | None], SaldoBucket] = {}
        for row in qs.iterator():
            key = (row.cuenta_contable_id, row.tercero_id, row.centro_costo_id)
            bucket = resultado.setdefault(key, SaldoBucket())
            bucket.saldo_anterior += row.saldo_anterior
            bucket.total_debitos += row.total_debitos
            bucket.total_creditos += row.total_creditos
        return resultado

    @classmethod
    def consolidar_por_cuenta(
        cls,
        agg: dict[tuple[int, int | None, int | None], SaldoBucket],
    ) -> dict[int, SaldoBucket]:
        """Suma buckets de tercero/centro en un total por cuenta contable."""
        por_cuenta: dict[int, SaldoBucket] = {}
        for (cuenta_id, _tercero, _centro), bucket in agg.items():
            dest = por_cuenta.setdefault(cuenta_id, SaldoBucket())
            dest.saldo_anterior += bucket.saldo_anterior
            dest.total_debitos += bucket.total_debitos
            dest.total_creditos += bucket.total_creditos
        return por_cuenta

    @classmethod
    def valor_cuenta_desde_agg(
        cls,
        cuenta: PlanDeCuentas,
        agg: dict[int, SaldoBucket],
        valor_de: str,
    ) -> Decimal:
        """Saldo o movimiento de una cuenta; en mayores consolida cuentas detalle."""
        if cuenta.tipo_cuenta == TipoCuentaChoices.DETALLE:
            return cls.valor_desde_bucket(
                agg.get(cuenta.id), cuenta.naturaleza, valor_de
            )
        total = Decimal("0")
        for det in expandir_cuentas_detalle([cuenta.id]):
            total += cls.valor_desde_bucket(agg.get(det.id), det.naturaleza, valor_de)
        return total

    @classmethod
    def matriz_valores_cuentas_meses(
        cls,
        anio: int,
        meses: list[int],
        cuentas: list[PlanDeCuentas],
        valor_de: str,
        centro_ids: list[int] | None = None,
    ) -> dict[int, list[Decimal]]:
        """Matriz cuenta × mes con una consulta de saldos por mes (evita N+1)."""
        ids_saldo = ids_detalle_para_saldos([c.id for c in cuentas])
        naturaleza_map = {c.id: c.naturaleza for c in cuentas}
        for det in expandir_cuentas_detalle([c.id for c in cuentas]):
            naturaleza_map.setdefault(det.id, det.naturaleza)
        resultado = {c.id: [Decimal("0")] * len(meses) for c in cuentas}
        for idx, mes in enumerate(meses):
            agg = cls.agregar_saldos_periodo(
                anio,
                mes,
                ids_saldo,
                centro_ids=centro_ids or None,
            )
            por_cuenta = cls.consolidar_por_cuenta(agg)
            for cuenta in cuentas:
                resultado[cuenta.id][idx] = cls.valor_cuenta_desde_agg(
                    cuenta, por_cuenta, valor_de
                )
        return resultado

    @classmethod
    def centros_con_movimiento(
        cls,
        anio: int,
        meses: list[int],
        cuenta_ids: set[int],
        centro_ids: list[int] | None = None,
    ) -> list[int]:
        """Centros de costo con saldo en al menos un mes del rango indicado."""
        encontrados: set[int] = set()
        for mes in meses:
            agg = cls.agregar_saldos_periodo(
                anio,
                mes,
                cuenta_ids,
                centro_ids=centro_ids or None,
            )
            encontrados.update(
                centro_id for (_, _, centro_id) in agg if centro_id is not None
            )
        return sorted(encontrados)

    @classmethod
    def movimiento_neto_item(cls, item: DocumentoCtItem) -> Decimal:
        """Importe neto de un ítem (+ débito, − crédito)."""
        if item.debito_credito == DebitoCreditoChoices.DEBITO:
            return item.valor_movimiento
        return -item.valor_movimiento

    @classmethod
    def queryset_movimientos_anio(
        cls,
        anio: int,
        cuenta_ids: list[int],
        tercero_ids: list[int] | None = None,
    ):
        """QuerySet base de movimientos del año para el informe comparativo por tercero."""
        qs = DocumentoCtItem.objects.filter(
            documento__anio=anio,
            documento__anulado=False,
        ).select_related("documento", "cuenta_contable", "tercero")
        from ewoa.contabilidad.utils.puc_cuenta import filtro_q_cuentas_contables

        qs = qs.filter(filtro_q_cuentas_contables(tuple(cuenta_ids)))
        if tercero_ids:
            qs = qs.filter(tercero_id__in=tercero_ids)
        return qs

    @staticmethod
    def parse_periodo_punto(query_params, prefijo: str) -> tuple[int, int]:
        """Parsea ``prefijo[anio]`` y ``prefijo[mes]`` (o variantes con guión bajo)."""
        anio = parse_int_param(query_params, f"{prefijo}[anio]")
        if anio is None:
            anio = parse_int_param(query_params, f"{prefijo}_anio")
        mes = parse_int_param(query_params, f"{prefijo}[mes]")
        if mes is None:
            mes = parse_int_param(query_params, f"{prefijo}_mes")
        if anio is None or mes is None:
            raise ComparativoDatosInvalidosError(
                f"El período {prefijo} es incompleto.",
                field=prefijo,
            )
        return anio, mes

    @classmethod
    def empresa_context(cls, request) -> dict[str, Any]:
        """Datos de empresa y logo para plantillas PDF de comparativos."""
        from ewoa.inventory.services.documento_impresion_service import (
            DocumentoImpresionService,
        )

        empresa = (
            DocumentoImpresionService.get_datos_empresa(request) if request else {}
        )
        logo_ctx = (
            DocumentoImpresionService.get_logo_context(request) if request else {}
        )
        return {"empresa": empresa, **logo_ctx}

    @classmethod
    def generar_pdf_response(cls, html: str, nombre: str, request=None):
        """Genera ``FileResponse`` PDF con WeasyPrint y ``base_url`` del request."""
        from io import BytesIO

        from django.http import FileResponse
        from weasyprint import HTML

        pdf_bytes = HTML(
            string=html,
            base_url=request.build_absolute_uri("/") if request else None,
        ).write_pdf()
        buffer = BytesIO(pdf_bytes)
        return FileResponse(
            buffer, as_attachment=True, filename=nombre, content_type="application/pdf"
        )

    @classmethod
    def pdf_font_pt_tabla_meses(cls, grupos, decimales: int = 2) -> str:
        """Tamaño de fuente para tablas PDF apaisadas con columnas mensuales."""
        max_len = 4
        for grupo in grupos or []:
            for fila in grupo.get("filas") or []:
                valores = list(fila.get("meses") or []) + [fila.get("total", 0)]
                for valor in valores:
                    max_len = max(max_len, len(formato_colombiano(valor, decimales)))
            totales = list(grupo.get("totales_meses") or []) + [
                grupo.get("total_general", 0)
            ]
            for valor in totales:
                max_len = max(max_len, len(formato_colombiano(valor, decimales)))
        if max_len <= 8:
            return "6pt"
        if max_len <= 10:
            return "5.5pt"
        if max_len <= 12:
            return "5pt"
        if max_len <= 14:
            return "4.5pt"
        return "4pt"

    @classmethod
    def neto_mensual_por_cuenta_tercero(
        cls,
        anio: int,
        cuenta_ids: list[int],
        tercero_ids: list[int] | None = None,
    ) -> dict[int, dict[int, list[Decimal]]]:
        """Matriz cuenta → tercero → 12 meses con movimiento neto del año."""
        matriz: dict[int, dict[int, list[Decimal]]] = {}
        qs = cls.queryset_movimientos_anio(anio, cuenta_ids, tercero_ids)
        for item in qs.iterator():
            if item.tercero_id is None:
                continue
            mes_idx = int(item.documento.mes) - 1
            if mes_idx < 0 or mes_idx > 11:
                continue
            cuenta_map = matriz.setdefault(item.cuenta_contable_id, {})
            meses = cuenta_map.setdefault(item.tercero_id, [Decimal("0")] * 12)
            meses[mes_idx] += cls.movimiento_neto_item(item)
        return matriz
