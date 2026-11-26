"""Importación de cartera CxC / CxP desde Excel (saldo inicial)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Literal, Optional, Set, Tuple, Type

from dateutil.relativedelta import relativedelta
from django.contrib.auth.models import AbstractUser
from django.db import IntegrityError
from django.db.models import Q
from django.utils import timezone

from ewoa.common.models.periodo import Periodo
from ewoa.common.models.tercero import Tercero
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.cxc.models.documento_saldo import DocumentoCxc, SaldoCxc
from ewoa.cxc.models.importacion_cartera import (
    ImportacionCarteraEjecucion,
    ModuloCarteraImportacionChoices,
)
from ewoa.cxp.models.documento_saldo import DocumentoCxp, SaldoCxp
from ewoa.importer.models.interface import ImportModelInterface
from ewoa.importer.utils import get_import_instances_from_excel
from ewoa.importer.validacion_importacion import (
    mensaje_excepcion_importacion,
    normalizar_identificacion_excel,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_consecutivo import ConsecutivoCreateError
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import (
    Documento,
    EstadoEdicionChoices,
    EstadoInterfazContabilidadChoices,
    EstadoInterfazCxcChoices,
    EstadoInterfazCxpChoices,
    OrigenChoices,
)
from ewoa.inventory.models.forma_pago import FormaDePago
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    TipoDocumento,
    TipoDocumentoValorPredeterminado,
)
from ewoa.inventory.services.consecutivo_services import ConsecutivoService
from ewoa.inventory.utils.cartera_importacion_externo import (
    formato_documento_externo_importacion,
)

ModuloCartera = Literal["cxc", "cxp"]

OBSERVACION_SALDO_INICIAL = "Saldo Inicial — Importación"

LOGGER = logging.getLogger(__name__)


@dataclass
class ImportarCarteraContext:
    user: AbstractUser
    bodega: Bodega
    modulo: ModuloCartera
    seen_keys: set[tuple[str, str]]


class ImportarCarteraError(Exception):
    def __init__(
        self,
        *,
        code: str,
        message: str,
        solution: str,
        field: str = "archivo",
        status_code: int = 400,
    ):
        self.detail = {
            "message": message,
            "errors": [
                {
                    "code": code,
                    "message": message,
                    "solution": solution,
                    "field": field,
                }
            ],
        }
        self.status_code = status_code
        super().__init__(message)


class ImportarCarteraService:
    _context: Optional[ImportarCarteraContext] = None

    @classmethod
    def get_context(cls) -> Optional[ImportarCarteraContext]:
        return cls._context

    @classmethod
    def begin_context(
        cls, *, user: AbstractUser, bodega: Bodega, modulo: ModuloCartera
    ) -> None:
        cls._context = ImportarCarteraContext(
            user=user,
            bodega=bodega,
            modulo=modulo,
            seen_keys=set(),
        )

    @classmethod
    def end_context(cls) -> None:
        cls._context = None

    @classmethod
    def validate_permission(cls, user: AbstractUser, modulo: ModuloCartera) -> None:
        perm = "cxc.add_documentocxc" if modulo == "cxc" else "cxp.add_documentocxp"
        if not user.is_authenticated or not user.has_perm(perm):
            raise ImportarCarteraError(
                code="IMPCART_001",
                message="No tiene permiso para importar cartera.",
                solution="Solicite permisos al administrador del sistema.",
                field="permiso",
                status_code=403,
            )

    @classmethod
    def resolve_bodega(cls, bodega_id: Any) -> Bodega:
        if bodega_id in (None, ""):
            raise ImportarCarteraError(
                code="IMPCART_002",
                message="Debe indicar la bodega para la importación.",
                solution="Envíe el campo bodega con el identificador de bodega activa.",
                field="bodega",
            )
        try:
            bodega = Bodega.objects.get(pk=int(bodega_id), activo=True)
        except (Bodega.DoesNotExist, TypeError, ValueError):
            raise ImportarCarteraError(
                code="IMPCART_003",
                message="La bodega indicada no existe o está inactiva.",
                solution="Seleccione una bodega activa registrada en el sistema.",
                field="bodega",
            ) from None
        return bodega

    @classmethod
    def _clase_documento(cls, modulo: ModuloCartera) -> int:
        if modulo == "cxc":
            return TipoDocumentoConstants.CLASE_SALDO_INICIAL_CXC
        return TipoDocumentoConstants.CLASE_SALDO_INICIAL_CXP

    @classmethod
    def _codigo_tipo_preferido(cls, modulo: ModuloCartera) -> str:
        if modulo == "cxc":
            return TipoDocumentoConstants.CODIGO_TIPO_SALDO_INICIAL_CXC
        return TipoDocumentoConstants.CODIGO_TIPO_SALDO_INICIAL_CXP

    @classmethod
    def obtener_tipo_documento(cls, modulo: ModuloCartera) -> TipoDocumento:
        codigo = cls._codigo_tipo_preferido(modulo)
        tipo = TipoDocumento.objects.filter(codigo=codigo, activo=True).first()
        if tipo is None:
            tipo = (
                TipoDocumento.objects.filter(
                    clase_documento=cls._clase_documento(modulo), activo=True
                )
                .order_by("id")
                .first()
            )
        if tipo is None:
            raise ImportarCarteraError(
                code="IMPCART_004",
                message=(
                    "No existe tipo de documento de saldo inicial configurado "
                    f"({'CxC' if modulo == 'cxc' else 'CxP'})."
                ),
                solution=(
                    "Cree y active un tipo de documento con clase "
                    f"«{TipoDocumentoConstants.get_clase_documento_display(cls._clase_documento(modulo))}» "
                    f"(código sugerido: {codigo})."
                ),
                field="tipo_de_documento",
            )
        return tipo

    @classmethod
    def _resolver_forma_pago(cls, tipo_documento: TipoDocumento) -> FormaDePago:
        pred = (
            TipoDocumentoValorPredeterminado.objects.select_related("forma_de_pago")
            .filter(tipo_documento=tipo_documento, forma_de_pago__activo=True)
            .first()
        )
        if pred and pred.forma_de_pago_id:
            return pred.forma_de_pago

        forma = FormaDePago.objects.filter(activo=True).order_by("id").first()
        if forma is None:
            raise ImportarCarteraError(
                code="IMPCART_005",
                message="No hay forma de pago activa para registrar la cartera.",
                solution="Configure al menos una forma de pago activa.",
                field="forma_de_pago",
            )
        return forma

    @classmethod
    def _ultimo_periodo_catalogo(cls) -> Optional[Tuple[int, int]]:
        return (
            Periodo.objects.filter(mes__gte=1, mes__lte=12)
            .order_by("-anio", "-mes")
            .values_list("anio", "mes")
            .first()
        )

    @classmethod
    def _periodos_calendario_entre(
        cls, inicio_anio: int, inicio_mes: int, fin_anio: int, fin_mes: int
    ) -> List[Tuple[int, int]]:
        """Meses calendario consecutivos [inicio, fin], inclusive."""
        cursor = date(inicio_anio, inicio_mes, 1)
        fin = date(fin_anio, fin_mes, 1)
        if cursor > fin:
            return [(inicio_anio, inicio_mes)]
        claves: List[Tuple[int, int]] = []
        while cursor <= fin:
            claves.append((cursor.year, cursor.month))
            cursor = cursor + relativedelta(months=1)
        return claves

    @classmethod
    def _periodos_para_saldo_inicial(cls, anio: int, mes: int) -> List[Tuple[int, int]]:
        """
        Meses donde se registra saldo inicial.

        Todos los meses calendario desde el mes del documento hasta el último
        periodo del catálogo (``ttp_periodo``), sin huecos en ``cce_saldo_cxc``
        aunque falten meses intermedios en el catálogo.
        """
        ultimo = cls._ultimo_periodo_catalogo()
        if ultimo is None:
            hoy = timezone.localdate()
            fin_anio, fin_mes = hoy.year, hoy.month
        else:
            fin_anio, fin_mes = ultimo
        return cls._periodos_calendario_entre(anio, mes, fin_anio, fin_mes)

    @classmethod
    def _periodos_faltantes_saldo_cxc(
        cls,
        documento_id: int,
        fecha_documento: date,
        *,
        using: str = "default",
    ) -> List[Tuple[int, int]]:
        esperados: Set[Tuple[int, int]] = set(
            cls._periodos_para_saldo_inicial(
                fecha_documento.year, fecha_documento.month
            )
        )
        existentes = set(
            SaldoCxc.objects.using(using)
            .filter(documento_id=documento_id)
            .values_list("anio", "mes")
        )
        return sorted(esperados - existentes)

    @classmethod
    def reparar_huecos_saldo_cxc_importacion(
        cls,
        *,
        using: str = "default",
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """
        Inserta filas faltantes en ``cce_saldo_cxc`` para documentos importados.
        """
        documentos_cxc = (
            DocumentoCxc.objects.using(using)
            .select_related("documento")
            .filter(
                documento__anulado=False,
                documento__origen=OrigenChoices.IMPORTADO,
            )
        )
        filas_creadas = 0
        documentos_afectados = 0
        detalle: List[Dict[str, Any]] = []

        for doc_cxc in documentos_cxc:
            faltantes = cls._periodos_faltantes_saldo_cxc(
                doc_cxc.documento_id,
                doc_cxc.documento.fecha,
                using=using,
            )
            if not faltantes:
                continue
            documentos_afectados += 1
            for anio_p, mes_p in faltantes:
                detalle.append(
                    {
                        "documento_id": doc_cxc.documento_id,
                        "prefijo": doc_cxc.documento.prefijo,
                        "numero_documento": doc_cxc.documento.numero_documento,
                        "anio": anio_p,
                        "mes": mes_p,
                        "saldo": doc_cxc.saldo,
                    }
                )
                if not dry_run:
                    SaldoCxc.objects.using(using).update_or_create(
                        anio=anio_p,
                        mes=mes_p,
                        documento_id=doc_cxc.documento_id,
                        defaults={"saldo": doc_cxc.saldo},
                    )
                filas_creadas += 1

        return {
            "documentos_afectados": documentos_afectados,
            "filas_creadas": filas_creadas,
            "detalle": detalle,
        }

    @classmethod
    def reparar_huecos_saldo_cxp_importacion(
        cls,
        *,
        using: str = "default",
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """Igual que CxC para obligaciones importadas en ``cce_saldo_cxp``."""
        documentos_cxp = (
            DocumentoCxp.objects.using(using)
            .select_related("documento")
            .filter(
                documento__anulado=False,
                documento__origen=OrigenChoices.IMPORTADO,
            )
        )
        filas_creadas = 0
        documentos_afectados = 0
        detalle: List[Dict[str, Any]] = []

        for doc_cxp in documentos_cxp:
            esperados: Set[Tuple[int, int]] = set(
                cls._periodos_para_saldo_inicial(
                    doc_cxp.documento.fecha.year, doc_cxp.documento.fecha.month
                )
            )
            existentes = set(
                SaldoCxp.objects.using(using)
                .filter(documento_id=doc_cxp.documento_id)
                .values_list("anio", "mes")
            )
            faltantes = sorted(esperados - existentes)
            if not faltantes:
                continue
            documentos_afectados += 1
            for anio_p, mes_p in faltantes:
                detalle.append(
                    {
                        "documento_id": doc_cxp.documento_id,
                        "anio": anio_p,
                        "mes": mes_p,
                        "saldo": doc_cxp.saldo,
                    }
                )
                if not dry_run:
                    SaldoCxp.objects.using(using).update_or_create(
                        anio=anio_p,
                        mes=mes_p,
                        documento_id=doc_cxp.documento_id,
                        defaults={"saldo": doc_cxp.saldo},
                    )
                filas_creadas += 1

        return {
            "documentos_afectados": documentos_afectados,
            "filas_creadas": filas_creadas,
            "detalle": detalle,
        }

    @classmethod
    def _resolver_fecha_documento(cls, fila: Any) -> date:
        fecha = getattr(fila, "fecha_factura", None)
        if fecha is None:
            raise ImportarCarteraError(
                code="IMPCART_010",
                message="La fecha de factura es obligatoria.",
                solution="Agregue la columna Fecha de factura en el Excel.",
                field="fecha_factura",
            )
        return fecha

    @classmethod
    def _existe_cartera(
        cls,
        *,
        modulo: ModuloCartera,
        tercero_id: int,
        numero_factura: str,
    ) -> bool:
        documento_externo = formato_documento_externo_importacion(
            modulo, numero_factura
        )
        qs = Documento.objects.filter(
            tercero_id=tercero_id,
            anulado=False,
        ).filter(
            Q(documento_externo=documento_externo) | Q(documento_externo=numero_factura)
        )
        if modulo == "cxc":
            return qs.filter(cxc_documento__isnull=False).exists()
        return qs.filter(cxp_documento__isnull=False).exists()

    @classmethod
    def _parse_anticipos(cls, fila: Any) -> Decimal:
        """Anticipos opcionales: vacío/None → 0 (abono ya aplicado sobre el saldo)."""
        raw = getattr(fila, "anticipos", None)
        if raw is None or raw == "":
            return Decimal("0")
        return Decimal(str(raw))

    @classmethod
    def _resolver_valores_cartera(cls, fila: Any) -> Tuple[Decimal, Decimal, Decimal]:
        """
        Retorna (valor_documento, anticipos, saldo_pendiente).

        El Saldo del Excel es el valor de la factura/obligación.
        Anticipos actúa como abono: saldo_pendiente = saldo - anticipos.
        No crea recibo/egreso contable (solo traslada cartera pendiente).
        """
        valor = Decimal(str(fila.saldo))
        anticipos = cls._parse_anticipos(fila)
        pendiente = valor - anticipos
        return valor, anticipos, pendiente

    @classmethod
    def _validar_fila(cls, fila: Any, ctx: ImportarCarteraContext) -> Optional[str]:
        numero = str(fila.numero_factura or "").strip()
        nit = normalizar_identificacion_excel(fila.tercero_identificacion) or ""
        if not numero:
            return "El número de factura es obligatorio."
        if not nit:
            return "El tercero es obligatorio."
        if fila.saldo is None:
            return "El saldo es obligatorio."
        if fila.saldo <= 0:
            return "El saldo debe ser mayor a cero."
        if getattr(fila, "fecha_factura", None) is None:
            return "La fecha de factura es obligatoria."
        if fila.fecha_vencimiento is None:
            return "La fecha de vencimiento es obligatoria."

        try:
            _, anticipos, pendiente = cls._resolver_valores_cartera(fila)
        except Exception:
            return "El valor de anticipos no es numérico."
        if anticipos < 0:
            return "Los anticipos deben ser mayor o igual a cero."
        if anticipos > Decimal(str(fila.saldo)):
            return (
                "Los anticipos no pueden ser mayores que el saldo "
                "(el abono debe ser consistente con el valor pendiente)."
            )
        if pendiente <= 0:
            return (
                "El saldo pendiente debe ser mayor a cero "
                "(Saldo menos Anticipos no puede quedar en cero)."
            )

        key = (nit, numero.upper())
        if key in ctx.seen_keys:
            return (
                f"Factura duplicada en el archivo para el tercero {nit} "
                f"con número {numero}."
            )
        ctx.seen_keys.add(key)

        try:
            tercero = Tercero.objects.get(identificacion=nit)
        except Tercero.DoesNotExist:
            return f"No existe tercero con identificación {nit}."
        if not tercero.activo:
            return f"El tercero {nit} no está activo."

        if cls._existe_cartera(
            modulo=ctx.modulo, tercero_id=tercero.id, numero_factura=numero
        ):
            return (
                f"Ya existe cartera registrada para la factura {numero} "
                f"del tercero {nit}."
            )
        return None

    @classmethod
    @atomic_tenant
    def crear_desde_fila(cls, fila: Any, ctx: ImportarCarteraContext) -> Documento:
        error = cls._validar_fila(fila, ctx)
        if error:
            raise ImportarCarteraError(
                code="IMPCART_006",
                message=error,
                solution="Corrija la fila en el archivo e importe nuevamente.",
                field="fila",
            )

        nit_resuelto = (
            normalizar_identificacion_excel(fila.tercero_identificacion) or ""
        )
        tercero = Tercero.objects.get(identificacion=nit_resuelto)
        tipo_documento = cls.obtener_tipo_documento(ctx.modulo)
        forma_pago = cls._resolver_forma_pago(tipo_documento)

        fecha_documento = cls._resolver_fecha_documento(fila)

        try:
            numero_documento = (
                ConsecutivoService.obtener_siguiente_consecutivo_documento(
                    tipo_documento,
                    ctx.bodega.prefijo,
                    fecha_documento,
                    incrementar=True,
                )
            )
        except ConsecutivoCreateError:
            raise ImportarCarteraError(
                code="IMPCART_008",
                message=(
                    "No hay consecutivo configurado para el tipo de documento "
                    "en la bodega seleccionada."
                ),
                solution="Configure el consecutivo del tipo de saldo inicial en la bodega.",
                field="bodega",
            ) from None

        valor_documento, _anticipos, saldo_pendiente = cls._resolver_valores_cartera(
            fila
        )
        numero_factura = str(fila.numero_factura).strip()
        documento_externo = formato_documento_externo_importacion(
            ctx.modulo, numero_factura
        )

        documento_kwargs: Dict[str, Any] = {
            "tipo_de_documento": tipo_documento,
            "prefijo": ctx.bodega.prefijo,
            "numero_documento": numero_documento,
            "fecha": fecha_documento,
            "anio": fecha_documento.year,
            "mes": fecha_documento.month,
            "documento_externo": documento_externo,
            "tercero": tercero,
            "observaciones": OBSERVACION_SALDO_INICIAL,
            "estado_edicion": EstadoEdicionChoices.EDICION_CERRADA,
            "origen": OrigenChoices.IMPORTADO,
            "anulado": False,
            "tot_gran_total": valor_documento,
            "usuario": ctx.user,
        }

        if tipo_documento.cab_req_forma_pago != CabReqFormaPagoChoices.NO:
            documento_kwargs["forma_de_pago"] = forma_pago

        documento_kwargs["estado_interfaz_contabilidad"] = (
            EstadoInterfazContabilidadChoices.SIN_INTERFAZAR
        )
        if ctx.modulo == "cxc":
            documento_kwargs["estado_interfaz_cxc"] = (
                EstadoInterfazCxcChoices.INTERFAZADO
            )
        else:
            documento_kwargs["estado_interfaz_cxp"] = (
                EstadoInterfazCxpChoices.INTERFAZADO
            )

        try:
            documento = Documento.objects.create(**documento_kwargs)

            if ctx.modulo == "cxc":
                cxc = DocumentoCxc.objects.create(
                    documento=documento,
                    forma_de_pago=forma_pago,
                    fecha_vencimiento=fila.fecha_vencimiento,
                    valor_factura=valor_documento,
                    saldo=saldo_pendiente,
                )
                periodos = cls._periodos_para_saldo_inicial(
                    fecha_documento.year, fecha_documento.month
                )
                SaldoCxc.objects.bulk_create(
                    [
                        SaldoCxc(
                            anio=anio_p,
                            mes=mes_p,
                            documento=documento,
                            saldo=cxc.saldo,
                        )
                        for anio_p, mes_p in periodos
                    ],
                    ignore_conflicts=True,
                )
            else:
                cxp = DocumentoCxp.objects.create(
                    documento=documento,
                    forma_de_pago=forma_pago,
                    fecha_vencimiento=fila.fecha_vencimiento,
                    valor_obligacion=valor_documento,
                    saldo=saldo_pendiente,
                )
                periodos = cls._periodos_para_saldo_inicial(
                    fecha_documento.year, fecha_documento.month
                )
                SaldoCxp.objects.bulk_create(
                    [
                        SaldoCxp(
                            anio=anio_p,
                            mes=mes_p,
                            documento=documento,
                            saldo=cxp.saldo,
                        )
                        for anio_p, mes_p in periodos
                    ],
                    ignore_conflicts=True,
                )
        except IntegrityError:
            LOGGER.exception("Error de integridad al crear documento de saldo inicial")
            raise ImportarCarteraError(
                code="IMPCART_009",
                message=(
                    "No se pudo crear el documento de saldo inicial. "
                    "Verifique los datos de la fila e intente de nuevo."
                ),
                solution="Si el problema continúa, contacte a soporte.",
                field="fila",
            ) from None

        return documento

    @classmethod
    def _columna_error_cartera(cls, mensaje: str) -> str:
        texto = (mensaje or "").lower()
        if "tercero" in texto:
            return "Tercero"
        if "fecha" in texto or "vencimiento" in texto:
            return "Fecha de vencimiento"
        if "factura" in texto or "duplicad" in texto:
            return "Número de factura"
        if "saldo" in texto or "anticipo" in texto:
            return "Saldo"
        return "General"

    @classmethod
    def _fila_excel_instancia(cls, inst: Any, fallback: int) -> int:
        return int(getattr(inst, "_excel_fila", fallback))

    @classmethod
    def _validar_obligatorios_cartera(
        cls, instances: List[Any], campos_esperados
    ) -> List[Dict[str, Any]]:
        errores: List[Dict[str, Any]] = []
        for idx, inst in enumerate(instances):
            fila = cls._fila_excel_instancia(inst, idx + 2)
            valores = {c.llave: getattr(inst, c.llave, None) for c in campos_esperados}
            for campo in campos_esperados:
                if not campo.obligatorio:
                    continue
                raw = valores.get(campo.llave)
                if raw is None or (isinstance(raw, str) and not raw.strip()):
                    errores.append(
                        {
                            "fila": fila,
                            "columna": campo.titulo,
                            "valor": "(vacío)",
                            "error": f"El campo '{campo.titulo}' es obligatorio.",
                            "tipo_error": "Campo requerido",
                        }
                    )
        return errores

    @classmethod
    def procesar_archivo(
        cls,
        *,
        request,
        import_model: Type[ImportModelInterface],
        modulo: ModuloCartera,
    ) -> Tuple[bool, Optional[Dict[str, Any]], Dict[str, Any]]:
        cls.validate_permission(request.user, modulo)
        bodega = cls.resolve_bodega(request.data.get("bodega"))

        if "file" not in request.FILES:
            raise ImportarCarteraError(
                code="IMPCART_009",
                message="Falta el archivo Excel.",
                solution="Adjunte un archivo .xlsx con la cartera a importar.",
                field="file",
            )

        file = request.FILES["file"]
        if not file.name.lower().endswith((".xlsx", ".xls")):
            raise ImportarCarteraError(
                code="IMPCART_010",
                message="El archivo debe ser Excel (.xlsx o .xls).",
                solution="Descargue la plantilla oficial y guarde como .xlsx.",
                field="file",
            )

        cls.begin_context(user=request.user, bodega=bodega, modulo=modulo)
        try:
            instances, errores_parsing = get_import_instances_from_excel(
                file, import_model, None
            )
            campos = import_model().destination_model().obtener_campos_importar()
            errores_obligatorios = cls._validar_obligatorios_cartera(instances, campos)

            errores_detalle = list(errores_parsing) + errores_obligatorios
            filas_con_error_obligatorio = {e["fila"] for e in errores_obligatorios}
            instances_validas = [
                inst
                for inst in instances
                if cls._fila_excel_instancia(inst, 0) not in filas_con_error_obligatorio
            ]

            cant_procesados = len(instances) + len(errores_parsing)
            cant_creados = 0
            cant_con_error = len(errores_parsing) + len(errores_obligatorios)

            for import_instance in instances_validas:
                fila_excel = cls._fila_excel_instancia(import_instance, 0)
                try:
                    import_instance.add_or_create(
                        only_create=True, save_import_instance=False
                    )
                    cant_creados += 1
                except ImportarCarteraError as exc:
                    cant_con_error += 1
                    msg_error = exc.detail["errors"][0]["message"]
                    errores_detalle.append(
                        {
                            "fila": fila_excel,
                            "columna": cls._columna_error_cartera(msg_error),
                            "valor": getattr(import_instance, "numero_factura", "N/A"),
                            "error": msg_error,
                            "tipo_error": "Validación",
                        }
                    )
                except ImportModelInterface.FoundExistingInstance as exc:
                    cant_con_error += 1
                    errores_detalle.append(
                        {
                            "fila": fila_excel,
                            "columna": "Número de factura",
                            "valor": getattr(import_instance, "numero_factura", "N/A"),
                            "error": str(exc),
                            "tipo_error": "Duplicado",
                        }
                    )
                except Exception as exc:  # pylint: disable=broad-except
                    cant_con_error += 1
                    msg_error = mensaje_excepcion_importacion(exc)
                    errores_detalle.append(
                        {
                            "fila": fila_excel,
                            "columna": cls._columna_error_cartera(msg_error),
                            "valor": getattr(
                                import_instance, "tercero_identificacion", "N/A"
                            ),
                            "error": msg_error,
                            "tipo_error": "Validación",
                        }
                    )

            ImportacionCarteraEjecucion.objects.create(
                modulo=(
                    ModuloCarteraImportacionChoices.CXC
                    if modulo == "cxc"
                    else ModuloCarteraImportacionChoices.CXP
                ),
                usuario=request.user,
                bodega=bodega,
                cant_procesados=cant_procesados,
                cant_creados=cant_creados,
                cant_con_error=cant_con_error,
            )

            contadores = {
                "cant_procesados": cant_procesados,
                "cant_creados": cant_creados,
                "cant_con_error": cant_con_error,
                "errores_detalle": errores_detalle,
            }

            if errores_detalle and cant_con_error > 0:
                try:
                    from ewoa.importer.utils.s3_error_reports import (
                        generate_error_report_s3,
                    )

                    nombre_modelo = (
                        import_model().destination_model()._meta.verbose_name
                    )
                    url_reporte = generate_error_report_s3(
                        errores_detalle, nombre_modelo
                    )
                    if url_reporte:
                        contadores["archivo_errores"] = url_reporte
                except Exception as exc:
                    LOGGER.warning(
                        "No se pudo generar el archivo de errores de cartera: %s",
                        exc,
                    )

            return True, None, contadores
        finally:
            cls.end_context()

    @classmethod
    def es_documento_saldo_inicial(cls, documento: Documento) -> bool:
        clase = documento.tipo_de_documento.clase_documento
        return clase in (
            TipoDocumentoConstants.CLASE_SALDO_INICIAL_CXC,
            TipoDocumentoConstants.CLASE_SALDO_INICIAL_CXP,
        )
