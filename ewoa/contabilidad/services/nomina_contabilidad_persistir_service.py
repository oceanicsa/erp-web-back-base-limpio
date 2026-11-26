"""
Persistencia de comprobantes contables desde nómina liquidada.
"""

# pylint: disable=too-many-arguments

from __future__ import annotations

from datetime import date
from typing import Any

from django.contrib.auth import get_user_model

from ewoa.contabilidad.constants.nomina_contabilidad import (
    BLOQUE_NOM,
    BLOQUE_PAR,
    BLOQUE_PRV,
    FK_DOCUMENTO_CT_POR_BLOQUE,
)
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.errors.errores_nomina_regla_contable import (
    mensaje_nomina_contabilizar_cola,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante
from ewoa.contabilidad.models.tipo_comprobante_consecutivo import (
    TipoComprobanteConsecutivo,
)
from ewoa.contabilidad.services.documento_ct_item_service import DocumentoCtItemService
from ewoa.contabilidad.services.documento_ct_service import DocumentoCtService
from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (
    observaciones_cabecera_documento_ct,
)
from ewoa.contabilidad.services.motor_reglas_contables.nomina_reglas import (
    MotorReglasNomina,
    ResultadoMotorNomina,
)
from ewoa.contabilidad.services.tipo_comprobante_nomina_seed_service import (
    tipo_comprobante_activo_por_bloque,
)
from ewoa.inventory.models.bodega import Bodega
from ewoa.nomina.models.liquidacion import NominaEncabezado

User = get_user_model()

_BLOQUE_ETIQUETA = {
    BLOQUE_NOM: "NOM",
    BLOQUE_PRV: "PRV",
    BLOQUE_PAR: "PAR",
}


class NominaContabilidadPersistirService:
    @classmethod
    def tipo_comprobante_por_bloque(cls, bloque: str) -> TipoComprobante:
        etiqueta = _BLOQUE_ETIQUETA.get(bloque, bloque.upper())
        tipo = tipo_comprobante_activo_por_bloque(bloque)
        if tipo is None:
            raise ContabilizarDocumentoReglaError(
                "NOMCTB_020",
                mensaje_nomina_contabilizar_cola(
                    "NOMCTB_020",
                    bloque=etiqueta,
                ),
            )
        return tipo

    @classmethod
    def prefijo_bodega(cls, tipo: TipoComprobante) -> str:
        bodega_id = (
            TipoComprobanteConsecutivo.objects.filter(
                tipo_comprobante=tipo,
                bodega__activo=True,
            )
            .order_by("-bodega_id")
            .values_list("bodega_id", flat=True)
            .first()
        )
        if bodega_id:
            bodega = Bodega.objects.filter(pk=bodega_id, activo=True).first()
            if bodega is not None and bodega.prefijo:
                return str(bodega.prefijo)
        bodega = (
            Bodega.objects.filter(activo=True)
            .exclude(prefijo="")
            .order_by("-id")
            .first()
        )
        if bodega is None or not bodega.prefijo:
            raise ContabilizarDocumentoReglaError(
                "NOMCTB_021",
                mensaje_nomina_contabilizar_cola("NOMCTB_021"),
            )
        return str(bodega.prefijo)

    @classmethod
    def persistir_comprobantes(
        cls,
        user,
        enc: NominaEncabezado,
        motor: ResultadoMotorNomina,
        fecha_contable: date,
    ) -> dict[str, int]:
        ids: dict[str, int] = {}
        for bloque, lineas in motor.bloques.items():
            if not lineas:
                continue
            fk = FK_DOCUMENTO_CT_POR_BLOQUE.get(bloque)
            if fk:
                existente_id = getattr(enc, fk, None)
                if (
                    existente_id
                    and DocumentoCt.objects.filter(
                        pk=existente_id, anulado=False
                    ).exists()
                ):
                    ids[bloque] = int(existente_id)
                    continue
            etiqueta = _BLOQUE_ETIQUETA.get(bloque, bloque.upper())
            tipo = cls.tipo_comprobante_por_bloque(bloque)
            prefijo = cls.prefijo_bodega(tipo)
            doc_ct = cls._crear_cabecera(
                user,
                tipo,
                prefijo,
                fecha_contable,
                enc,
                etiqueta,
            )
            for linea in lineas:
                DocumentoCtItemService.adicionar(
                    user,
                    MotorReglasNomina.linea_a_payload(linea, doc_ct.pk),
                )
            DocumentoCtService.cerrar_edicion(user, doc_ct.pk)
            ids[bloque] = doc_ct.pk
        cls._vincular_encabezado(enc, ids)
        return ids

    @classmethod
    def _crear_cabecera(
        cls,
        user,
        tipo: TipoComprobante,
        prefijo: str,
        fecha: date,
        enc: NominaEncabezado,
        etiqueta_bloque: str,
    ) -> DocumentoCt:
        ref = enc.nombre or f"Nómina {enc.pk}"
        payload = {
            "tipo_comprobante": tipo.pk,
            "prefijo": prefijo,
            "anio": fecha.year,
            "mes": fecha.month,
            "dia": fecha.day,
            "documento_externo": f"NOMINA-{etiqueta_bloque}-{enc.pk}"[:50],
            "observaciones": observaciones_cabecera_documento_ct(
                etiqueta_origen=f"nómina {etiqueta_bloque} · {ref}",
                prefijo=prefijo,
                numero=enc.pk,
            )[:250],
        }
        return DocumentoCtService.adicionar(user, payload)

    @staticmethod
    def _vincular_encabezado(enc: NominaEncabezado, ids: dict[str, int]) -> None:
        update: dict[str, Any] = {}
        if BLOQUE_NOM in ids:
            update["documento_ct_nom_id"] = ids[BLOQUE_NOM]
        if BLOQUE_PRV in ids:
            update["documento_ct_prv_id"] = ids[BLOQUE_PRV]
        if BLOQUE_PAR in ids:
            update["documento_ct_par_id"] = ids[BLOQUE_PAR]
        if update:
            NominaEncabezado.objects.filter(pk=enc.pk).update(**update)
