"""
Orquestación envío nómina electrónica vía cola FacLatam.
"""

from __future__ import annotations

import json
import uuid
import zlib
from typing import Dict, List, Optional, Tuple

from django.db import connections, transaction
from django.utils.translation import gettext as _

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.inventory.services.faclatam_service import FaclatamService
from ewoa.inventory.services.folio_resumen_service import (
    obtener_proximo_inc_folio_disponible,
)
from ewoa.nomina.errors.errores_nomina import NominaError
from ewoa.nomina.models import (
    EstadoNominaChoices,
    NominaDetalle,
    NominaElectronica,
    NominaElectronicaLog,
    TipoDocumentoNelChoices,
)
from ewoa.nomina.models.nomina_electronica import EstadoEnvioNelChoices
from ewoa.nomina.services.faclatam.constants import (
    CONFIG_NEL_PREFIJO,
    ENDPOINT_PAYROLL,
    ENDPOINT_PAYROLL_ADJUST_NOTE,
    NEL_PAYLOAD_META_ID,
    NEL_PREFIJO_DEFAULT,
)
from ewoa.nomina.services.faclatam.payload_builder import NominaFaclatamPayloadBuilder
from ewoa.nomina.services.faclatam.precondiciones_envio import (
    NominaFaclatamPrecondicionesEnvio,
    _raise_nel_010_sin_folios,
)

# Namespace distinto de otros advisory locks (ej. IA quota).
_NEL_PREFIJO_ADVISORY_NS = 913_418


class NominaFaclatamEnvioService:
    def __init__(self, *, company_id: int, using_db: Optional[str] = None):
        self.company_id = company_id
        self.using_db = using_db or get_company_db_name(company_id) or "default"
        self._precondiciones = NominaFaclatamPrecondicionesEnvio(
            company_id=self.company_id,
            using_db=self.using_db,
        )

    def materializar_desde_encabezados(
        self,
        encabezado_ids: List[int],
        proceso_uuid: Optional[uuid.UUID] = None,
    ) -> List[NominaElectronica]:
        proceso_uuid = proceso_uuid or uuid.uuid4()
        prefijo = (
            ConfiguracionGeneral.get_text(
                CONFIG_NEL_PREFIJO,
                default=NEL_PREFIJO_DEFAULT,
                using_db=self.using_db,
            ).strip()
            or NEL_PREFIJO_DEFAULT
        )
        creados: List[NominaElectronica] = []
        with transaction.atomic(using=self.using_db):
            for enc_id in encabezado_ids:
                detalles = (
                    NominaDetalle.objects.using(self.using_db)
                    .filter(
                        encabezado_id=enc_id,
                        estado=EstadoNominaChoices.LIQUIDADA,
                    )
                    .select_related("empleado")
                )
                for det in detalles:
                    if self._tiene_doc_pendiente(det.id):
                        continue
                    numero = self._siguiente_numero(prefijo)
                    doc = NominaElectronica.objects.using(self.using_db).create(
                        detalle=det,
                        proceso_uuid=proceso_uuid,
                        tipo_documento=TipoDocumentoNelChoices.SOPORTE,
                        prefijo=prefijo,
                        numero=numero,
                        consecutivo=f"{prefijo}{numero}",
                        estado_envio=EstadoEnvioNelChoices.SIN_ENVIAR,
                    )
                    creados.append(doc)
        return creados

    def materializar_nota_reemplazo(
        self,
        doc_soporte: NominaElectronica,
        *,
        proceso_uuid: Optional[uuid.UUID] = None,
    ) -> NominaElectronica:
        self._validar_soporte_para_nota_ajuste(doc_soporte)
        bloqueo = (
            NominaElectronica.objects.using(self.using_db)
            .filter(
                detalle_id=doc_soporte.detalle_id,
                tipo_documento=TipoDocumentoNelChoices.NOTA_REEMPLAZO,
                estado_envio__in=(
                    EstadoEnvioNelChoices.SIN_ENVIAR,
                    EstadoEnvioNelChoices.PENDIENTE_AUTORIZACION,
                    EstadoEnvioNelChoices.ENVIADO_OK,
                ),
            )
            .exists()
        )
        if bloqueo:
            raise ValueError(
                _("Ya existe una nota de reemplazo activa para el empleado")
            )
        return self._crear_nota_ajuste(
            doc_soporte,
            tipo_documento=TipoDocumentoNelChoices.NOTA_REEMPLAZO,
            proceso_uuid=proceso_uuid,
        )

    def materializar_nota_eliminacion(
        self,
        doc_soporte: NominaElectronica,
        *,
        proceso_uuid: Optional[uuid.UUID] = None,
    ) -> NominaElectronica:
        self._validar_soporte_para_nota_ajuste(doc_soporte)
        bloqueo = (
            NominaElectronica.objects.using(self.using_db)
            .filter(
                detalle_id=doc_soporte.detalle_id,
                tipo_documento=TipoDocumentoNelChoices.NOTA_ELIMINACION,
                estado_envio__in=(
                    EstadoEnvioNelChoices.SIN_ENVIAR,
                    EstadoEnvioNelChoices.PENDIENTE_AUTORIZACION,
                    EstadoEnvioNelChoices.ENVIADO_OK,
                ),
            )
            .exists()
        )
        if bloqueo:
            raise ValueError(
                _("Ya existe una nota de eliminación activa para el empleado")
            )
        return self._crear_nota_ajuste(
            doc_soporte,
            tipo_documento=TipoDocumentoNelChoices.NOTA_ELIMINACION,
            proceso_uuid=proceso_uuid,
        )

    def _validar_soporte_para_nota_ajuste(self, doc_soporte: NominaElectronica) -> None:
        if doc_soporte.tipo_documento != TipoDocumentoNelChoices.SOPORTE:
            raise ValueError(_("Solo aplica a documento soporte de pago"))
        if doc_soporte.estado_envio != EstadoEnvioNelChoices.ENVIADO_OK:
            raise ValueError(_("El soporte debe estar aceptado por la DIAN"))
        if not (doc_soporte.cune or "").strip():
            raise ValueError(_("El soporte aceptado no tiene CUNE"))

    def _crear_nota_ajuste(
        self,
        doc_soporte: NominaElectronica,
        *,
        tipo_documento: int,
        proceso_uuid: Optional[uuid.UUID] = None,
    ) -> NominaElectronica:
        proceso_uuid = proceso_uuid or uuid.uuid4()
        prefijo = doc_soporte.prefijo
        with transaction.atomic(using=self.using_db):
            numero = self._siguiente_numero(prefijo)
            return NominaElectronica.objects.using(self.using_db).create(
                detalle=doc_soporte.detalle,
                referencia=doc_soporte,
                proceso_uuid=proceso_uuid,
                tipo_documento=tipo_documento,
                prefijo=prefijo,
                numero=numero,
                consecutivo=f"{prefijo}{numero}",
                estado_envio=EstadoEnvioNelChoices.SIN_ENVIAR,
            )

    def enviar_lote(
        self,
        proceso_uuid: uuid.UUID,
        *,
        user=None,
    ) -> Tuple[int, int]:
        docs = (
            NominaElectronica.objects.using(self.using_db)
            .filter(
                proceso_uuid=proceso_uuid,
                estado_envio=EstadoEnvioNelChoices.SIN_ENVIAR,
            )
            .order_by("id")
        )
        ok = 0
        fail = 0
        docs_list = list(docs)
        if docs_list:
            self._precondiciones.asegurar_credenciales()
            self._precondiciones.asegurar_folios(len(docs_list))
        for doc in docs_list:
            try:
                self.encolar_documento(
                    doc,
                    user=user,
                    folios_reservados_en_lote=True,
                )
                ok += 1
            except NominaError as exc:
                code = getattr(exc, "code", None) or ""
                if code in ("NEL_009", "NEL_010"):
                    raise
                fail += 1
                msg = exc.detail.get("errors", [{}])[0].get("message", str(exc))
                self._registrar_error(doc, str(msg))
            except Exception as exc:  # pylint: disable=broad-exception-caught
                fail += 1
                self._registrar_error(doc, str(exc))
        return ok, fail

    def _asignar_inc_folio(self, doc: NominaElectronica) -> None:
        if NominaFaclatamPrecondicionesEnvio.es_ambiente_habilitacion(self.using_db):
            return
        if doc.inc_folio_id:
            return
        inc_folio = obtener_proximo_inc_folio_disponible(self.using_db)
        if inc_folio is None:
            _raise_nel_010_sin_folios()
        doc.inc_folio = inc_folio
        doc.save(
            using=self.using_db,
            update_fields=["inc_folio", "updated_at"],
        )

    def encolar_documento(
        self,
        doc: NominaElectronica,
        *,
        user=None,
        folios_reservados_en_lote: bool = False,
    ) -> Dict:
        self._precondiciones.asegurar_credenciales()
        self._precondiciones.asegurar_resolucion_faclatam()
        if not folios_reservados_en_lote:
            self._precondiciones.asegurar_folios(1)
        self._asignar_inc_folio(doc)
        builder = NominaFaclatamPayloadBuilder(
            company_id=self.company_id,
            using_db=self.using_db,
        )
        try:
            payload_faclatam = builder.build(doc)
        except ValueError as exc:
            raise NominaError(
                code="NEL_011",
                message=str(exc),
                solution=_("Revise contrato, conceptos y catálogos DIAN del empleado"),
                field="payload",
            ) from exc
        endpoint = self._endpoint_para(doc, payload_faclatam)
        payload_guardar = {
            **payload_faclatam,
            NEL_PAYLOAD_META_ID: doc.id,
        }
        service = FaclatamService()
        result = service.crear_peticion_y_enviar_a_cola(
            payload=payload_guardar,
            endpoint=endpoint,
            company_id=self.company_id,
            documento_id=None,
            using_db=self.using_db,
            payload_para_cola=payload_faclatam,
        )
        peticion_id = result["id"]
        from ewoa.inventory.models.faclatam import FaclatamPeticion

        peticion = FaclatamPeticion.objects.using(self.using_db).get(pk=peticion_id)
        doc.faclatam_peticion = peticion
        doc.usuario_envio = user
        doc.request_object = json.dumps(payload_faclatam, ensure_ascii=False)
        doc.estado_envio = EstadoEnvioNelChoices.PENDIENTE_AUTORIZACION
        doc.save(
            using=self.using_db,
            update_fields=[
                "faclatam_peticion",
                "usuario_envio",
                "request_object",
                "estado_envio",
                "updated_at",
            ],
        )
        NominaElectronicaLog.objects.using(self.using_db).create(
            nomina_electronica=doc,
            observaciones=f"Encolado FacLatam petición {peticion_id}",
        )
        return result

    @staticmethod
    def _endpoint_para(doc: NominaElectronica, payload: Dict) -> str:
        if doc.tipo_documento != TipoDocumentoNelChoices.SOPORTE:
            return ENDPOINT_PAYROLL_ADJUST_NOTE
        if "type_note" in payload:
            return ENDPOINT_PAYROLL_ADJUST_NOTE
        return ENDPOINT_PAYROLL

    def _siguiente_numero(self, prefijo: str) -> int:
        conn = connections[self.using_db]
        if conn.vendor == "postgresql":
            with conn.cursor() as cursor:
                key2 = zlib.crc32(prefijo.encode("utf-8")) & 0x7FFFFFFF
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(%s, %s)",
                    [_NEL_PREFIJO_ADVISORY_NS, key2],
                )
        last = (
            NominaElectronica.objects.using(self.using_db)
            .filter(prefijo=prefijo)
            .order_by("-numero")
            .select_for_update(of=("self",), skip_locked=False)
            .values_list("numero", flat=True)
            .first()
        )
        return int(last or 0) + 1

    def _tiene_doc_pendiente(self, detalle_id: int) -> bool:
        """
        Bloquea nuevo doc si ya hay uno sin enviar, pendiente DIAN o aceptado.
        """
        return (
            NominaElectronica.objects.using(self.using_db)
            .filter(
                detalle_id=detalle_id,
                estado_envio__in=(
                    EstadoEnvioNelChoices.SIN_ENVIAR,
                    EstadoEnvioNelChoices.PENDIENTE_AUTORIZACION,
                    EstadoEnvioNelChoices.ENVIADO_OK,
                ),
            )
            .exists()
        )

    def _registrar_error(self, doc: NominaElectronica, mensaje: str) -> None:
        doc.estado_envio = EstadoEnvioNelChoices.ENVIADO_ERROR
        doc.response_mensaje = mensaje[:4000]
        doc.save(
            using=self.using_db,
            update_fields=["estado_envio", "response_mensaje", "updated_at"],
        )
        NominaElectronicaLog.objects.using(self.using_db).create(
            nomina_electronica=doc,
            observaciones=f"Envio: {mensaje[:500]}",
        )
