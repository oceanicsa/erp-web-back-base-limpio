"""
Interfaz y reversión de documentos de inventario hacia cartera CxC.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Dict, List, Tuple

from django.db.models import Q

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.common.utils.periodo_utils import periodo_esta_abierto
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.cxc.errors.errores_documento_interfaz_cxc import (
    DocumentoInterfazCxcConMovimientosError,
    DocumentoInterfazCxcDocumentoAnuladoError,
    DocumentoInterfazCxcDocumentoNotFoundError,
    DocumentoInterfazCxcEdicionAbiertaError,
    DocumentoInterfazCxcFacturaOrigenRequeridaError,
    DocumentoInterfazCxcFacturaOrigenSinCarteraError,
    DocumentoInterfazCxcFormaPagoInvalidaError,
    DocumentoInterfazCxcModoSinInterfazError,
    DocumentoInterfazCxcNoInterfazadoError,
    DocumentoInterfazCxcOperacionInterfazError,
    DocumentoInterfazCxcOperacionRevertirError,
    DocumentoInterfazCxcOrigenConNotasError,
    DocumentoInterfazCxcPagoPendienteError,
    DocumentoInterfazCxcPeriodoCerradoError,
    DocumentoInterfazCxcPermissionError,
    DocumentoInterfazCxcRegistroCarteraDuplicadoError,
    DocumentoInterfazCxcSaldoInicialNoRevertibleError,
    DocumentoInterfazCxcSinCarteraError,
    DocumentoInterfazCxcSinItemsError,
    DocumentoInterfazCxcTerceroInvalidoError,
    DocumentoInterfazCxcTipoDocumentoClaseError,
    DocumentoInterfazCxcYaInterfazadoError,
)
from ewoa.cxc.models.documento_saldo import DocumentoCxc, SaldoCxc
from ewoa.cxc.models.recibo import ReciboFacturaPagada
from ewoa.cxc.serializers.documento_interfaz_cxc import (
    DocumentoInterfazCxcInterfazDataSerializer,
    DocumentoInterfazCxcRevertirDataSerializer,
)
from ewoa.cxc.utils.tercero_documento_cxc import tercero_cxc_desde_documento
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoItem,
    EstadoEdicionChoices,
    EstadoInterfazCxcChoices,
    EstadoPagoChoices,
)
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    ModoInterfazCxcChoices,
)
from ewoa.inventory.services.importar_cartera_service import ImportarCarteraService
from ewoa.inventory.services.notas_cartera_origen import (
    aplicar_monto_en_fila_origen,
    es_nota,
    es_nota_credito,
    revertir_monto_en_fila_origen,
    valores_stub_o_propia,
)
from ewoa.inventory.utils.interfaz_contabilidad import (
    documento_tiene_detalle_contabilizable,
)

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

_CLASES_CXC = frozenset(
    {
        TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
    }
)

_SOLUCION_INTERFAZ_RECARGUE = (
    "Verifique el documento y los datos. Recargue e intente nuevamente."
)


class DocumentoInterfazCxcService:
    """Caso de uso interfaz / revertir CxC.

    Se instancia por operación (p. ej.
    ``DocumentoInterfazCxcService().interfazar(...)``).
    Solo ``validate_permissions`` es estático: no depende de estado del servicio.
    """

    @staticmethod
    def validate_permissions(user: AbstractUser, action: str) -> None:
        if not user.is_authenticated:
            raise DocumentoInterfazCxcPermissionError()

        permission_map = {
            "interfazar": "cxc.add_documentocxc",
            "revertir": "cxc.delete_documentocxc",
        }
        permission = permission_map.get(action)
        if not permission:
            raise AccionInvalidaError(action)
        if not user.has_perm(permission):
            raise DocumentoInterfazCxcPermissionError()

    def _max_dias_plazo_forma(self, forma_de_pago_id: int) -> int:
        from ewoa.inventory.services.forma_pago_plazo_utils import (
            max_dias_plazo_forma_pago,
        )

        return max_dias_plazo_forma_pago(forma_de_pago_id)

    def _propina_pagos(
        self, documento: Documento, *, solo_lineas_credito: bool
    ) -> Decimal:
        """
        Propina POS vive en ``DocumentoPago.valor_propina``, fuera de tot_gran_total.
        """
        total = Decimal("0")
        for pago in documento.documentos_pagos.filter(
            es_domicilio=False
        ).select_related("forma_pago"):
            if solo_lineas_credito:
                forma = pago.forma_pago
                if not forma or not forma.activo:
                    continue
                if self._max_dias_plazo_forma(forma.id) <= 0:
                    continue
            total += abs(Decimal(str(pago.valor_propina or 0)))
        return total

    def _origen_sin_pendiente_inventario(self, origen_id: int) -> bool:
        if not DocumentoItem.objects.filter(documento_id=origen_id).exists():
            return False
        return not DocumentoItem.objects.filter(
            documento_id=origen_id,
            cantidad_pendiente__gt=0,
        ).exists()

    def _ajustar_monto_nc_saldo_origen_si_inventario_cerrado(
        self, documento: Documento, monto: Decimal
    ) -> Decimal:
        """
        Si la NC cerró inventario del origen, aplicar hasta el saldo CxC restante.
        """
        clase = documento.tipo_de_documento.clase_documento
        if not es_nota_credito(clase) or not documento.factura_origen_id:
            return monto
        if not self._origen_sin_pendiente_inventario(documento.factura_origen_id):
            return monto
        origen_cxc = DocumentoCxc.objects.filter(
            documento_id=documento.factura_origen_id
        ).first()
        if not origen_cxc:
            return monto
        saldo = abs(Decimal(str(origen_cxc.saldo or 0)))
        if saldo <= 0 or monto >= saldo:
            return monto
        return saldo

    def _monto_documento(self, documento: Documento) -> Decimal:
        tot = documento.tot_gran_total
        if tot is None:
            return Decimal("0")
        if (
            documento.tipo_de_documento.cab_req_forma_pago
            != CabReqFormaPagoChoices.SI_MULTIPLE
        ):
            monto = abs(Decimal(str(tot))) + self._propina_pagos(
                documento, solo_lineas_credito=False
            )
            return self._ajustar_monto_nc_saldo_origen_si_inventario_cerrado(
                documento, monto
            )

        monto_credito = Decimal("0")
        for pago in documento.documentos_pagos.select_related("forma_pago").all():
            forma = pago.forma_pago
            if not forma or not forma.activo:
                continue
            if self._max_dias_plazo_forma(forma.id) <= 0:
                continue
            monto_credito += abs(Decimal(str(pago.valor_pago or 0)))
            monto_credito += abs(Decimal(str(pago.valor_propina or 0)))
        return self._ajustar_monto_nc_saldo_origen_si_inventario_cerrado(
            documento, monto_credito
        )

    def _aplicar_valores_por_clase(
        self, documento: Documento, monto: Decimal, row: DocumentoCxc
    ) -> Decimal:
        clase = documento.tipo_de_documento.clase_documento
        if clase == TipoDocumentoConstants.CLASE_FACTURA_VENTA:
            row.valor_factura = monto
            row.saldo = monto
            return monto
        valor_nc, valor_nd, saldo = valores_stub_o_propia(
            es_nc=es_nota_credito(clase),
            tiene_origen=documento.factura_origen_id is not None,
            monto=monto,
        )
        row.valor_notas_credito = valor_nc
        row.valor_notas_debito = valor_nd
        row.saldo = saldo
        return saldo

    def _sync_saldo_periodos_abiertos(
        self, documento: Documento, saldo: Decimal, desde
    ) -> None:
        periodos = self._periodos_abiertos_desde_fecha(desde.year, desde.month)
        for p in periodos:
            SaldoCxc.objects.update_or_create(
                documento=documento,
                anio=p.anio,
                mes=p.mes,
                defaults={"saldo": saldo},
            )

    def _aplicar_nota_a_origen(self, nota: Documento, monto: Decimal) -> None:
        clase = nota.tipo_de_documento.clase_documento
        if not es_nota(clase):
            return
        if es_nota_credito(clase) and nota.factura_origen_id is None:
            raise DocumentoInterfazCxcFacturaOrigenRequeridaError()
        if nota.factura_origen_id is None:
            return
        origen_cxc = (
            DocumentoCxc.objects.select_for_update()
            .filter(documento_id=nota.factura_origen_id)
            .first()
        )
        if origen_cxc is None:
            raise DocumentoInterfazCxcFacturaOrigenSinCarteraError()
        aplicar_monto_en_fila_origen(origen_cxc, monto, es_nc=es_nota_credito(clase))
        origen_cxc.save(
            update_fields=[
                "valor_notas_credito",
                "valor_notas_debito",
                "saldo",
                "updated_at",
            ]
        )
        self._sync_saldo_periodos_abiertos(
            origen_cxc.documento, origen_cxc.saldo, nota.fecha
        )

    def _revertir_nota_en_origen(
        self, nota: Documento, monto: Decimal, fila_nota
    ) -> None:
        clase = nota.tipo_de_documento.clase_documento
        if not es_nota(clase) or nota.factura_origen_id is None:
            return
        # Datos viejos: la nota tenía saldo propio; no se aplicó a la factura.
        if fila_nota is not None and (fila_nota.saldo or 0) > 0:
            return
        origen_cxc = (
            DocumentoCxc.objects.select_for_update()
            .filter(documento_id=nota.factura_origen_id)
            .first()
        )
        if origen_cxc is None:
            return
        revertir_monto_en_fila_origen(origen_cxc, monto, es_nc=es_nota_credito(clase))
        origen_cxc.save(
            update_fields=[
                "valor_notas_credito",
                "valor_notas_debito",
                "saldo",
                "updated_at",
            ]
        )
        self._sync_saldo_periodos_abiertos(
            origen_cxc.documento, origen_cxc.saldo, nota.fecha
        )

    def _periodos_abiertos_desde_fecha(self, anio: int, mes: int) -> List[Periodo]:
        return list(
            Periodo.objects.filter(
                Q(anio__gt=anio) | Q(anio=anio, mes__gte=mes),
                estado=EstadoPeriodoChoices.ABIERTO,
            ).order_by("anio", "mes")
        )

    def _payload_data(
        self,
        documento: Documento,
        *,
        cxc: DocumentoCxc | None,
        incluir_saldo: bool,
    ) -> Dict[str, Any]:
        ter = tercero_cxc_desde_documento(documento)
        fp = (
            cxc.forma_de_pago
            if cxc and cxc.forma_de_pago_id
            else documento.forma_de_pago
        )
        data: Dict[str, Any] = {
            "id": documento.id,
            "prefijo": documento.prefijo,
            "numero_documento": documento.numero_documento,
            "fecha": documento.fecha.isoformat() if documento.fecha else None,
            "fecha_vencimiento": (
                cxc.fecha_vencimiento.isoformat()
                if cxc and cxc.fecha_vencimiento
                else None
            ),
            "tercero": ter.id if ter else None,
            "tercero_nit": ter.identificacion if ter else None,
            "tercero_desc": ter.nombre_persona_o_empresa if ter else None,
            "forma_de_pago": fp.id if fp else None,
            "forma_de_pago_desc": getattr(fp, "descripcion", None)
            or (str(fp) if fp else None),
            "observaciones": documento.observaciones or "",
            "created_at": (
                documento.created_at.isoformat() if documento.created_at else None
            ),
            "updated_at": (
                documento.updated_at.isoformat() if documento.updated_at else None
            ),
        }
        if incluir_saldo and cxc is not None:
            data["saldo"] = str(cxc.saldo)
        return data

    def _resolver_forma_pago_para_interfaz(
        self, documento: Documento
    ) -> Tuple[int, int]:
        tipo = documento.tipo_de_documento
        if tipo.cab_req_forma_pago != CabReqFormaPagoChoices.SI_MULTIPLE:
            if documento.forma_de_pago_id is None:
                raise DocumentoInterfazCxcFormaPagoInvalidaError(
                    mensaje="El documento debe tener forma de pago.",
                    solucion="Asigne una forma de pago en la cabecera.",
                )
            if not documento.forma_de_pago.activo:
                raise DocumentoInterfazCxcFormaPagoInvalidaError(
                    mensaje="La forma de pago debe estar activa.",
                    solucion="Use una forma de pago activa.",
                )
            return documento.forma_de_pago_id, self._max_dias_plazo_forma(
                documento.forma_de_pago_id
            )

        forma_pago_sel_id: int | None = None
        max_dias = -1
        for pago in documento.documentos_pagos.select_related("forma_pago").all():
            forma = pago.forma_pago
            if not forma or not forma.activo:
                continue
            dias = self._max_dias_plazo_forma(forma.id)
            if dias > max_dias:
                max_dias = dias
                forma_pago_sel_id = forma.id

        if forma_pago_sel_id is None:
            raise DocumentoInterfazCxcFormaPagoInvalidaError(
                mensaje=(
                    "Para pago multiple el documento debe tener al menos una "
                    "forma de pago activa en el detalle."
                ),
                solucion="Registre pagos en el detalle con forma de pago activa.",
            )
        return forma_pago_sel_id, max_dias

    def _validar_para_interfazar(self, documento: Documento) -> None:
        tipo = documento.tipo_de_documento
        if tipo.clase_documento not in _CLASES_CXC:
            raise DocumentoInterfazCxcTipoDocumentoClaseError()
        if tipo.modo_interfaz_cxc != ModoInterfazCxcChoices.INTERFAZ_CXC:
            raise DocumentoInterfazCxcModoSinInterfazError()
        if documento.anulado:
            raise DocumentoInterfazCxcDocumentoAnuladoError()
        if tipo.cab_req_forma_pago == CabReqFormaPagoChoices.SI_MULTIPLE:
            if documento.estado_pago != EstadoPagoChoices.PAGADO:
                raise DocumentoInterfazCxcPagoPendienteError()
        if documento.estado_interfaz_cxc != EstadoInterfazCxcChoices.SIN_INTERFAZAR:
            raise DocumentoInterfazCxcYaInterfazadoError()
        if documento.estado_edicion != EstadoEdicionChoices.EDICION_CERRADA:
            raise DocumentoInterfazCxcEdicionAbiertaError()
        if not documento_tiene_detalle_contabilizable(documento):
            raise DocumentoInterfazCxcSinItemsError()
        if not periodo_esta_abierto(documento.fecha.year, documento.fecha.month):
            raise DocumentoInterfazCxcPeriodoCerradoError()
        if documento.tercero_id is None:
            raise DocumentoInterfazCxcTerceroInvalidoError(
                mensaje="El documento debe tener tercero.",
                solucion="Asigne un tercero al documento.",
            )
        if not documento.tercero.activo:
            raise DocumentoInterfazCxcTerceroInvalidoError(
                mensaje="El tercero debe estar activo.",
                solucion="Active el tercero o asigne otro tercero.",
            )
        if documento.operador_crediticio_id:
            op = documento.operador_crediticio
            if not op or not op.activo:
                raise DocumentoInterfazCxcTerceroInvalidoError(
                    mensaje="El operador crediticio debe estar activo.",
                    solucion=(
                        "Active el operador crediticio o seleccione otro "
                        "en la cabecera del documento."
                    ),
                )
        if DocumentoCxc.objects.filter(documento_id=documento.id).exists():
            raise DocumentoInterfazCxcRegistroCarteraDuplicadoError()

    def _validar_para_revertir(self, documento: Documento) -> None:
        if ImportarCarteraService.es_documento_saldo_inicial(documento):
            raise DocumentoInterfazCxcSaldoInicialNoRevertibleError()
        if documento.estado_interfaz_cxc != EstadoInterfazCxcChoices.INTERFAZADO:
            raise DocumentoInterfazCxcNoInterfazadoError()
        if not periodo_esta_abierto(documento.fecha.year, documento.fecha.month):
            raise DocumentoInterfazCxcPeriodoCerradoError(revertir=True)
        if not DocumentoCxc.objects.filter(documento_id=documento.id).exists():
            clase = documento.tipo_de_documento.clase_documento
            if not (
                es_nota(clase)
                and documento.estado_interfaz_cxc
                == EstadoInterfazCxcChoices.INTERFAZADO
            ):
                raise DocumentoInterfazCxcSinCarteraError()
        if ReciboFacturaPagada.objects.filter(documento_id=documento.id).exists():
            raise DocumentoInterfazCxcConMovimientosError()
        if not es_nota(documento.tipo_de_documento.clase_documento):
            hay_notas = Documento.objects.filter(
                factura_origen_id=documento.id,
                anulado=False,
                estado_interfaz_cxc=EstadoInterfazCxcChoices.INTERFAZADO,
            ).exists()
            if hay_notas:
                raise DocumentoInterfazCxcOrigenConNotasError()

    def _validar_nota_aplicar_solo_en_factura_origen(
        self, documento: Documento
    ) -> None:
        """
        Nota cuyo tipo no interfaza CxC; la factura origen sí está en cartera.
        """
        clase = documento.tipo_de_documento.clase_documento
        if not es_nota(clase):
            raise DocumentoInterfazCxcTipoDocumentoClaseError()
        if documento.tipo_de_documento.modo_interfaz_cxc == (
            ModoInterfazCxcChoices.INTERFAZ_CXC
        ):
            raise DocumentoInterfazCxcModoSinInterfazError()
        if documento.estado_interfaz_cxc == EstadoInterfazCxcChoices.INTERFAZADO:
            raise DocumentoInterfazCxcYaInterfazadoError()
        if documento.anulado:
            raise DocumentoInterfazCxcDocumentoAnuladoError()
        if documento.estado_edicion != EstadoEdicionChoices.EDICION_CERRADA:
            raise DocumentoInterfazCxcEdicionAbiertaError()
        if not documento_tiene_detalle_contabilizable(documento):
            raise DocumentoInterfazCxcSinItemsError()
        if not periodo_esta_abierto(documento.fecha.year, documento.fecha.month):
            raise DocumentoInterfazCxcPeriodoCerradoError()
        origen = documento.factura_origen
        if origen is None:
            return
        tipo_origen = origen.tipo_de_documento
        if tipo_origen.modo_interfaz_cxc != ModoInterfazCxcChoices.INTERFAZ_CXC:
            raise DocumentoInterfazCxcModoSinInterfazError()
        if origen.estado_interfaz_cxc != EstadoInterfazCxcChoices.INTERFAZADO:
            raise DocumentoInterfazCxcFacturaOrigenSinCarteraError()

    def _nota_aplica_en_cartera_desde_factura_origen(
        self, documento: Documento
    ) -> bool:
        clase = documento.tipo_de_documento.clase_documento
        if not es_nota(clase) or documento.factura_origen_id is None:
            return False
        if (
            documento.tipo_de_documento.modo_interfaz_cxc
            == ModoInterfazCxcChoices.INTERFAZ_CXC
        ):
            return False
        origen = documento.factura_origen
        if (
            origen.tipo_de_documento.modo_interfaz_cxc
            != ModoInterfazCxcChoices.INTERFAZ_CXC
        ):
            return False
        if origen.estado_interfaz_cxc != EstadoInterfazCxcChoices.INTERFAZADO:
            return False
        if documento.estado_interfaz_cxc == EstadoInterfazCxcChoices.INTERFAZADO:
            return False
        return True

    @atomic_tenant
    def aplicar_nota_en_cartera_desde_factura_origen(
        self, user: AbstractUser, documento_id: int
    ) -> Dict[str, Any]:
        """
        Aplica NC/ND en la fila CxC de la factura origen cuando el tipo de la nota no
        tiene interfaz CxC pero la factura sí (regla cartera por documento origen).
        """
        try:
            try:
                documento = (
                    Documento.objects.select_for_update(of=("self",))
                    .select_related(
                        "tipo_de_documento",
                        "factura_origen",
                        "factura_origen__tipo_de_documento",
                    )
                    .get(pk=documento_id)
                )
            except Documento.DoesNotExist:
                raise DocumentoInterfazCxcDocumentoNotFoundError() from None

            if not self._nota_aplica_en_cartera_desde_factura_origen(documento):
                return {"aplica": False}

            DocumentoInterfazCxcService.validate_permissions(user, "interfazar")

            self._validar_nota_aplicar_solo_en_factura_origen(documento)
            monto = self._monto_documento(documento)
            self._aplicar_nota_a_origen(documento, monto)
            documento.estado_interfaz_cxc = EstadoInterfazCxcChoices.INTERFAZADO
            documento.save(update_fields=["estado_interfaz_cxc", "updated_at"])

            origen = documento.factura_origen
            origen_cxc = DocumentoCxc.objects.get(documento_id=origen.id)
            return {
                "aplica": True,
                "message": "Nota aplicada en cartera de la factura origen",
                "saldo_origen": str(origen_cxc.saldo),
            }
        except (
            DocumentoInterfazCxcPermissionError,
            DocumentoInterfazCxcDocumentoNotFoundError,
            DocumentoInterfazCxcTipoDocumentoClaseError,
            DocumentoInterfazCxcModoSinInterfazError,
            DocumentoInterfazCxcDocumentoAnuladoError,
            DocumentoInterfazCxcYaInterfazadoError,
            DocumentoInterfazCxcEdicionAbiertaError,
            DocumentoInterfazCxcSinItemsError,
            DocumentoInterfazCxcPeriodoCerradoError,
            DocumentoInterfazCxcFacturaOrigenRequeridaError,
            DocumentoInterfazCxcFacturaOrigenSinCarteraError,
        ):
            raise
        except Exception as exc:
            raise DocumentoInterfazCxcOperacionInterfazError(
                mensaje=str(exc),
                solucion=_SOLUCION_INTERFAZ_RECARGUE,
            ) from exc

    @atomic_tenant
    def interfazar(self, user: AbstractUser, documento_id: int) -> Dict[str, Any]:
        try:
            DocumentoInterfazCxcService.validate_permissions(user, "interfazar")
            try:
                documento = (
                    Documento.objects.select_for_update(of=("self",))
                    .select_related(
                        "tipo_de_documento",
                        "tercero",
                        "operador_crediticio",
                        "forma_de_pago",
                    )
                    .get(pk=documento_id)
                )
            except Documento.DoesNotExist:
                raise DocumentoInterfazCxcDocumentoNotFoundError() from None

            self._validar_para_interfazar(documento)
            forma_pago_id, dias = self._resolver_forma_pago_para_interfaz(documento)

            fecha_vto = documento.fecha + timedelta(days=dias)
            monto = self._monto_documento(documento)
            self._aplicar_nota_a_origen(documento, monto)

            cxc = DocumentoCxc(
                documento=documento,
                forma_de_pago_id=forma_pago_id,
                fecha_vencimiento=fecha_vto,
            )
            saldo_mes = self._aplicar_valores_por_clase(documento, monto, cxc)
            cxc.save()

            periodos = self._periodos_abiertos_desde_fecha(
                documento.fecha.year, documento.fecha.month
            )
            saldos = [
                SaldoCxc(
                    anio=p.anio,
                    mes=p.mes,
                    documento=documento,
                    saldo=saldo_mes,
                )
                for p in periodos
            ]
            if saldos:
                SaldoCxc.objects.bulk_create(saldos, ignore_conflicts=True)

            documento.estado_interfaz_cxc = EstadoInterfazCxcChoices.INTERFAZADO
            documento.save(update_fields=["estado_interfaz_cxc", "updated_at"])

            raw = self._payload_data(documento, cxc=cxc, incluir_saldo=True)
            ser = DocumentoInterfazCxcInterfazDataSerializer(data=raw)
            ser.is_valid(raise_exception=True)
            return {
                "message": "Documento registrado en CxC exitosamente",
                "data": ser.data,
            }

        except (
            DocumentoInterfazCxcPermissionError,
            DocumentoInterfazCxcDocumentoNotFoundError,
            DocumentoInterfazCxcTipoDocumentoClaseError,
            DocumentoInterfazCxcModoSinInterfazError,
            DocumentoInterfazCxcDocumentoAnuladoError,
            DocumentoInterfazCxcPagoPendienteError,
            DocumentoInterfazCxcYaInterfazadoError,
            DocumentoInterfazCxcEdicionAbiertaError,
            DocumentoInterfazCxcSinItemsError,
            DocumentoInterfazCxcPeriodoCerradoError,
            DocumentoInterfazCxcTerceroInvalidoError,
            DocumentoInterfazCxcFormaPagoInvalidaError,
            DocumentoInterfazCxcRegistroCarteraDuplicadoError,
            DocumentoInterfazCxcFacturaOrigenRequeridaError,
            DocumentoInterfazCxcFacturaOrigenSinCarteraError,
        ):
            raise
        except Exception as exc:
            raise DocumentoInterfazCxcOperacionInterfazError(
                mensaje=str(exc),
                solucion=_SOLUCION_INTERFAZ_RECARGUE,
            ) from exc

    @atomic_tenant
    def revertir_interfaz(
        self, user: AbstractUser, documento_id: int
    ) -> Dict[str, Any]:
        try:
            DocumentoInterfazCxcService.validate_permissions(user, "revertir")
            try:
                documento = (
                    Documento.objects.select_for_update(of=("self",))
                    .select_related(
                        "tipo_de_documento",
                        "tercero",
                        "operador_crediticio",
                        "forma_de_pago",
                    )
                    .get(pk=documento_id)
                )
            except Documento.DoesNotExist:
                raise DocumentoInterfazCxcDocumentoNotFoundError() from None

            self._validar_para_revertir(documento)
            cxc = DocumentoCxc.objects.filter(documento=documento).first()
            raw = self._payload_data(documento, cxc=cxc, incluir_saldo=False)
            self._revertir_nota_en_origen(
                documento, self._monto_documento(documento), cxc
            )

            SaldoCxc.objects.filter(documento=documento).delete()
            if cxc:
                cxc.delete()

            documento.estado_interfaz_cxc = EstadoInterfazCxcChoices.SIN_INTERFAZAR
            documento.save(update_fields=["estado_interfaz_cxc", "updated_at"])

            ser = DocumentoInterfazCxcRevertirDataSerializer(data=raw)
            ser.is_valid(raise_exception=True)
            return {
                "message": "Documento revertido de CxC exitosamente",
                "data": ser.data,
            }

        except (
            DocumentoInterfazCxcPermissionError,
            DocumentoInterfazCxcDocumentoNotFoundError,
            DocumentoInterfazCxcNoInterfazadoError,
            DocumentoInterfazCxcPeriodoCerradoError,
            DocumentoInterfazCxcSinCarteraError,
            DocumentoInterfazCxcConMovimientosError,
            DocumentoInterfazCxcOrigenConNotasError,
            DocumentoInterfazCxcSaldoInicialNoRevertibleError,
        ):
            raise
        except Exception as exc:
            raise DocumentoInterfazCxcOperacionRevertirError(
                mensaje=str(exc),
                solucion=_SOLUCION_INTERFAZ_RECARGUE,
            ) from exc
