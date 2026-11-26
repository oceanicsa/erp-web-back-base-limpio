"""
Interfaz y reversión de documentos de inventario hacia CxP.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from typing import Any, Dict, List, Tuple

from django.db.models import Q
from rest_framework import status

from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.common.utils.periodo_utils import periodo_esta_abierto
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.cxp.models.documento_saldo import DocumentoCxp, SaldoCxp
from ewoa.cxp.models.egreso_pago import EgresoObligacionPagada
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import (
    Documento,
    EstadoEdicionChoices,
    EstadoInterfazCxpChoices,
    EstadoPagoChoices,
)
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    ModoInterfazCxpChoices,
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

_CLASES_CXP = frozenset(
    {
        TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
        TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA,
    }
)


class DocumentoInterfazCxpService:
    @staticmethod
    def validate_permissions(user, action: str) -> None:
        if not user or not user.is_authenticated:
            raise CxpError(
                code="CXPINT_001",
                message="No tiene acceso a la interfaz CxP.",
                solution="Inicie sesión e intente nuevamente.",
                field="permiso",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        permission_map = {
            "interfazar": "cxp.add_documentocxp",
            "revertir": "cxp.delete_documentocxp",
        }
        permission = permission_map.get(action)
        if not permission or not user.has_perm(permission):
            raise CxpError(
                code="CXPINT_001",
                message="No tiene permiso para operar interfaz CxP.",
                solution="Solicite permisos de adicionar/eliminar obligación CxP.",
                field="permiso",
                status_code=status.HTTP_403_FORBIDDEN,
            )

    def _max_dias_plazo_forma(self, forma_de_pago_id: int) -> int:
        from ewoa.inventory.services.forma_pago_plazo_utils import (
            max_dias_plazo_forma_pago,
        )

        return max_dias_plazo_forma_pago(forma_de_pago_id)

    def _monto_documento(self, documento: Documento) -> Decimal:
        tot = documento.tot_gran_total
        if tot is None:
            return Decimal("0")
        if (
            documento.tipo_de_documento.cab_req_forma_pago
            != CabReqFormaPagoChoices.SI_MULTIPLE
        ):
            return abs(Decimal(str(tot)))

        monto_credito = Decimal("0")
        for pago in documento.documentos_pagos.select_related("forma_pago").all():
            forma = pago.forma_pago
            if not forma or not forma.activo:
                continue
            if self._max_dias_plazo_forma(forma.id) <= 0:
                continue
            monto_credito += abs(Decimal(str(pago.valor_pago or 0)))
        return monto_credito

    def _aplicar_valores_por_clase(
        self, documento: Documento, monto: Decimal, row: DocumentoCxp
    ) -> Decimal:
        clase = documento.tipo_de_documento.clase_documento
        if clase == TipoDocumentoConstants.CLASE_FACTURA_COMPRA:
            row.valor_obligacion = monto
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
            SaldoCxp.objects.update_or_create(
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
            raise CxpError(
                code="CXPINT_030",
                message=(
                    "La nota crédito debe asociarse a una factura de compra origen "
                    "para aplicarse en CxP."
                ),
                solution="Seleccione la factura origen en la nota e intente de nuevo.",
                field="factura_origen",
            )
        if nota.factura_origen_id is None:
            return
        origen_cxp = (
            DocumentoCxp.objects.select_for_update()
            .filter(documento_id=nota.factura_origen_id)
            .first()
        )
        if origen_cxp is None:
            raise CxpError(
                code="CXPINT_031",
                message=(
                    "La factura origen no está interfazada a CxP. "
                    "No se puede aplicar la nota."
                ),
                solution="Interfaze primero la factura origen y luego la nota.",
                field="factura_origen",
            )
        aplicar_monto_en_fila_origen(origen_cxp, monto, es_nc=es_nota_credito(clase))
        origen_cxp.save(
            update_fields=[
                "valor_notas_credito",
                "valor_notas_debito",
                "saldo",
                "updated_at",
            ]
        )
        self._sync_saldo_periodos_abiertos(
            origen_cxp.documento, origen_cxp.saldo, nota.fecha
        )

    def _revertir_nota_en_origen(
        self, nota: Documento, monto: Decimal, fila_nota
    ) -> None:
        clase = nota.tipo_de_documento.clase_documento
        if not es_nota(clase) or nota.factura_origen_id is None:
            return
        if fila_nota is not None and (fila_nota.saldo or 0) > 0:
            return
        origen_cxp = (
            DocumentoCxp.objects.select_for_update()
            .filter(documento_id=nota.factura_origen_id)
            .first()
        )
        if origen_cxp is None:
            return
        revertir_monto_en_fila_origen(origen_cxp, monto, es_nc=es_nota_credito(clase))
        origen_cxp.save(
            update_fields=[
                "valor_notas_credito",
                "valor_notas_debito",
                "saldo",
                "updated_at",
            ]
        )
        self._sync_saldo_periodos_abiertos(
            origen_cxp.documento, origen_cxp.saldo, nota.fecha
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
        cxp: DocumentoCxp | None,
        incluir_saldo: bool,
    ) -> Dict[str, Any]:
        ter = documento.tercero
        fp = (
            cxp.forma_de_pago
            if cxp and cxp.forma_de_pago_id
            else documento.forma_de_pago
        )
        data: Dict[str, Any] = {
            "id": documento.id,
            "prefijo": documento.prefijo,
            "numero_documento": documento.numero_documento,
            "fecha": documento.fecha.isoformat() if documento.fecha else None,
            "fecha_vencimiento": (
                cxp.fecha_vencimiento.isoformat()
                if cxp and cxp.fecha_vencimiento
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
        if incluir_saldo and cxp is not None:
            data["saldo"] = str(cxp.saldo)
        return data

    def _resolver_forma_pago_para_interfaz(
        self, documento: Documento
    ) -> Tuple[int, int]:
        tipo = documento.tipo_de_documento
        if tipo.cab_req_forma_pago != CabReqFormaPagoChoices.SI_MULTIPLE:
            if documento.forma_de_pago_id is None:
                raise CxpError(
                    code="CXPINT_012",
                    message="El documento debe tener forma de pago.",
                    solution="Asigne una forma de pago en la cabecera.",
                    field="forma_de_pago",
                )
            if not documento.forma_de_pago.activo:
                raise CxpError(
                    code="CXPINT_012",
                    message="La forma de pago debe estar activa.",
                    solution="Use una forma de pago activa.",
                    field="forma_de_pago",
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
            raise CxpError(
                code="CXPINT_012",
                message="No hay forma de pago activa para pago múltiple.",
                solution="Registre pagos detalle con forma de pago activa.",
                field="forma_de_pago",
            )
        return forma_pago_sel_id, max_dias

    def _validar_para_interfazar(self, documento: Documento) -> None:
        tipo = documento.tipo_de_documento
        if tipo.clase_documento not in _CLASES_CXP:
            raise CxpError(
                code="TIPDINV_006",
                message="Clase de documento no permitida para interfaz con CxP.",
                solution="Use tipo FC/NC/ND de compra.",
                field="tipo_de_documento",
            )
        if tipo.modo_interfaz_cxp != ModoInterfazCxpChoices.INTERFAZ_CXP:
            raise CxpError(
                code="TIPDINV_023",
                message="El tipo de documento no requiere interfaz con CxP.",
                solution="Active modo interfaz CxP en el tipo de documento.",
                field="modo_interfaz_cxp",
            )
        if documento.anulado:
            raise CxpError(
                code="CXPINT_002",
                message="El documento no puede estar anulado.",
                solution="Use un documento vigente.",
                field="anulado",
            )
        if tipo.cab_req_forma_pago == CabReqFormaPagoChoices.SI_MULTIPLE:
            if documento.estado_pago != EstadoPagoChoices.PAGADO:
                raise CxpError(
                    code="CXPINT_003",
                    message="Documento con pago múltiple debe estar pagado.",
                    solution="Complete los pagos del documento antes de interfazar.",
                    field="estado_pago",
                )
        if documento.estado_interfaz_cxp != EstadoInterfazCxpChoices.SIN_INTERFAZAR:
            raise CxpError(
                code="CXPINT_004",
                message="El documento ya está interfazado a CxP.",
                solution="Use revertir interfaz antes de volver a interfazar.",
                field="estado_interfaz_cxp",
            )
        if documento.estado_edicion != EstadoEdicionChoices.EDICION_CERRADA:
            raise CxpError(
                code="CXPINT_005",
                message="El documento debe tener edición cerrada.",
                solution="Cierre la edición y reintente.",
                field="estado_edicion",
            )
        if not documento_tiene_detalle_contabilizable(documento):
            raise CxpError(
                code="CXPINT_006",
                message="El documento no tiene items registrados.",
                solution="Agregue al menos un item al documento.",
                field="documentos_items",
            )
        if not periodo_esta_abierto(documento.fecha.year, documento.fecha.month):
            raise CxpError(
                code="PER_007",
                message="Periodo cerrado.",
                solution="Abra el periodo de la fecha del documento.",
                field="fecha",
            )
        if documento.tercero_id is None or not documento.tercero.activo:
            raise CxpError(
                code="CXPINT_007",
                message="El tercero debe existir y estar activo.",
                solution="Asigne un tercero activo.",
                field="tercero",
            )
        if DocumentoCxp.objects.filter(documento_id=documento.id).exists():
            raise CxpError(
                code="CXPINT_008",
                message="Ya existe obligación CxP para el documento.",
                solution="Revise la obligación existente o revierta interfaz.",
                field="documento",
            )

    def _validar_para_revertir(self, documento: Documento) -> None:
        if ImportarCarteraService.es_documento_saldo_inicial(documento):
            raise CxpError(
                code="CXPINT_023",
                message=(
                    "Los documentos de saldo inicial importados no permiten "
                    "revertir la interfaz CxP."
                ),
                solution="Anule o ajuste la obligación mediante notas o egresos.",
                field="documento",
            )
        if documento.estado_interfaz_cxp != EstadoInterfazCxpChoices.INTERFAZADO:
            raise CxpError(
                code="CXPINT_020",
                message="El documento no está interfazado a CxP.",
                solution="Solo puede revertir documentos interfazados.",
                field="estado_interfaz_cxp",
            )
        if not periodo_esta_abierto(documento.fecha.year, documento.fecha.month):
            raise CxpError(
                code="PER_007",
                message="Periodo cerrado.",
                solution="Abra el periodo para revertir la interfaz.",
                field="fecha",
            )
        if not DocumentoCxp.objects.filter(documento_id=documento.id).exists():
            clase = documento.tipo_de_documento.clase_documento
            if not (
                es_nota(clase)
                and documento.estado_interfaz_cxp
                == EstadoInterfazCxpChoices.INTERFAZADO
            ):
                raise CxpError(
                    code="CXPINT_021",
                    message="No existe obligación CxP asociada al documento.",
                    solution="Verifique el documento y su estado de interfaz.",
                    field="documento",
                )
        if EgresoObligacionPagada.objects.filter(documento_id=documento.id).exists():
            raise CxpError(
                code="CXPINT_022",
                message=(
                    "No se puede revertir porque el documento tiene egresos "
                    "aplicados."
                ),
                solution="Revierta o anule primero los egresos relacionados.",
                field="documento",
            )
        if not es_nota(documento.tipo_de_documento.clase_documento):
            hay_notas = Documento.objects.filter(
                factura_origen_id=documento.id,
                anulado=False,
                estado_interfaz_cxp=EstadoInterfazCxpChoices.INTERFAZADO,
            ).exists()
            if hay_notas:
                raise CxpError(
                    code="CXPINT_032",
                    message=(
                        "No se puede revertir la factura porque tiene notas crédito o "
                        "débito interfazadas."
                    ),
                    solution="Revierta primero las notas asociadas a esta factura.",
                    field="documento",
                )

    @atomic_tenant
    def aplicar_nota_en_cartera_desde_factura_origen(
        self, user, documento_id: int
    ) -> Dict[str, Any]:
        """
        Igual que CxC: nota sin interfaz propia, factura compra origen en CxP.
        """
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
        except Documento.DoesNotExist as exc:
            raise CxpError(
                code="DOCINV_001",
                message="Documento no existe.",
                solution="Verifique el id enviado.",
                field="id",
                status_code=status.HTTP_404_NOT_FOUND,
            ) from exc

        clase = documento.tipo_de_documento.clase_documento
        if not es_nota(clase) or documento.factura_origen_id is None:
            return {"aplica": False}
        if (
            documento.tipo_de_documento.modo_interfaz_cxp
            == ModoInterfazCxpChoices.INTERFAZ_CXP
        ):
            return {"aplica": False}
        origen = documento.factura_origen
        if (
            origen.tipo_de_documento.modo_interfaz_cxp
            != ModoInterfazCxpChoices.INTERFAZ_CXP
        ):
            return {"aplica": False}
        if origen.estado_interfaz_cxp != EstadoInterfazCxpChoices.INTERFAZADO:
            return {"aplica": False}
        if documento.estado_interfaz_cxp == EstadoInterfazCxpChoices.INTERFAZADO:
            return {"aplica": False}

        DocumentoInterfazCxpService.validate_permissions(user, "interfazar")
        if documento.anulado:
            raise CxpError(
                code="CXPINT_002",
                message="El documento no puede estar anulado.",
                solution="Use un documento vigente.",
                field="anulado",
            )
        if documento.estado_edicion != EstadoEdicionChoices.EDICION_CERRADA:
            raise CxpError(
                code="CXPINT_005",
                message="El documento debe tener edición cerrada.",
                solution="Cierre la edición y reintente.",
                field="estado_edicion",
            )
        if not documento_tiene_detalle_contabilizable(documento):
            raise CxpError(
                code="CXPINT_006",
                message="El documento no tiene items registrados.",
                solution="Agregue al menos un item al documento.",
                field="documentos_items",
            )
        if not periodo_esta_abierto(documento.fecha.year, documento.fecha.month):
            raise CxpError(
                code="PER_007",
                message="Periodo cerrado.",
                solution="Abra el periodo de la fecha del documento.",
                field="fecha",
            )

        monto = self._monto_documento(documento)
        self._aplicar_nota_a_origen(documento, monto)
        documento.estado_interfaz_cxp = EstadoInterfazCxpChoices.INTERFAZADO
        documento.save(update_fields=["estado_interfaz_cxp", "updated_at"])

        origen_cxp = DocumentoCxp.objects.get(documento_id=origen.id)
        return {
            "aplica": True,
            "message": "Nota aplicada en CxP de la factura origen",
            "saldo_origen": str(origen_cxp.saldo),
        }

    @atomic_tenant
    def interfazar(self, user, documento_id: int) -> Dict[str, Any]:
        DocumentoInterfazCxpService.validate_permissions(user, "interfazar")
        try:
            documento = (
                Documento.objects.select_for_update(of=("self",))
                .select_related("tipo_de_documento", "tercero", "forma_de_pago")
                .get(pk=documento_id)
            )
        except Documento.DoesNotExist as exc:
            raise CxpError(
                code="DOCINV_001",
                message="Documento no existe.",
                solution="Verifique el id enviado.",
                field="id",
                status_code=status.HTTP_404_NOT_FOUND,
            ) from exc

        self._validar_para_interfazar(documento)
        forma_pago_id, dias = self._resolver_forma_pago_para_interfaz(documento)
        fecha_vto = documento.fecha + timedelta(days=dias)
        monto = self._monto_documento(documento)
        self._aplicar_nota_a_origen(documento, monto)

        cxp = DocumentoCxp(
            documento=documento,
            forma_de_pago_id=forma_pago_id,
            fecha_vencimiento=fecha_vto,
        )
        saldo_mes = self._aplicar_valores_por_clase(documento, monto, cxp)
        cxp.save()

        periodos = self._periodos_abiertos_desde_fecha(
            documento.fecha.year, documento.fecha.month
        )
        saldos = [
            SaldoCxp(anio=p.anio, mes=p.mes, documento=documento, saldo=saldo_mes)
            for p in periodos
        ]
        if saldos:
            SaldoCxp.objects.bulk_create(saldos, ignore_conflicts=True)

        documento.estado_interfaz_cxp = EstadoInterfazCxpChoices.INTERFAZADO
        documento.save(update_fields=["estado_interfaz_cxp", "updated_at"])

        return {
            "message": "Documento registrado en CxP exitosamente",
            "data": self._payload_data(documento, cxp=cxp, incluir_saldo=True),
        }

    @atomic_tenant
    def revertir_interfaz(self, user, documento_id: int) -> Dict[str, Any]:
        DocumentoInterfazCxpService.validate_permissions(user, "revertir")
        try:
            documento = (
                Documento.objects.select_for_update(of=("self",))
                .select_related("tipo_de_documento", "tercero", "forma_de_pago")
                .get(pk=documento_id)
            )
        except Documento.DoesNotExist as exc:
            raise CxpError(
                code="DOCINV_001",
                message="Documento no existe.",
                solution="Verifique el id enviado.",
                field="id",
                status_code=status.HTTP_404_NOT_FOUND,
            ) from exc

        self._validar_para_revertir(documento)
        cxp = DocumentoCxp.objects.filter(documento=documento).first()
        raw = self._payload_data(documento, cxp=cxp, incluir_saldo=False)
        self._revertir_nota_en_origen(documento, self._monto_documento(documento), cxp)

        SaldoCxp.objects.filter(documento=documento).delete()
        if cxp:
            cxp.delete()

        documento.estado_interfaz_cxp = EstadoInterfazCxpChoices.SIN_INTERFAZAR
        documento.save(update_fields=["estado_interfaz_cxp", "updated_at"])
        return {
            "message": "Documento revertido de CxP exitosamente",
            "data": raw,
        }
