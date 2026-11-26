"""
Servicio para importar documentos electrónicos desde Excel.
"""

import logging
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from typing import Any, Dict, List, Optional, Tuple

from django.contrib.auth import get_user_model
from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from openpyxl import load_workbook

from ewoa.common.models.tercero import Tercero, TipoDeIdentificacion
from ewoa.core.models.configuracion_general import ConfiguracionGeneral

# Modelo temporal eliminado - importamos directamente
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoElectronico,
    EstadoEnvioChoices,
)
from ewoa.inventory.models.forma_pago import FormaDePago, ValoresMetodoDePagoDian
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.serializers.documentos import (
    DocumentoElectronicoSerializer,
    DocumentoSerializer,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.utils.importar_documento_utils import (
    buscar_factura_relacionada,
    calcular_valor_sin_iva,
    extraer_prefijo_folio,
    obtener_configuracion_iva_incluido,
    obtener_nit_empresa,
    obtener_prefijos_bodega,
)

User = get_user_model()
logger = logging.getLogger(__name__)


class ImportarDocumentoElectronicoService:
    """
    Servicio para validar e importar documentos electrónicos desde Excel.
    """

    def __init__(self, user):
        self.user = user
        self.nit_empresa = obtener_nit_empresa(user)
        self.prefijos_bodega = obtener_prefijos_bodega()
        self.iva_incluido = obtener_configuracion_iva_incluido(user)
        logger.info(
            f"ImportarDocumentoElectronicoService inicializado. Prefijos bodega: {self.prefijos_bodega}"
        )

    def validar_excel(self, archivo_excel) -> List[Dict]:
        """Valida un archivo Excel y retorna lista de documentos validados.

        Args:
            archivo_excel: Archivo Excel subido

        Returns:
            Lista de diccionarios con datos validados de cada documento
        """
        documentos_validados = []

        try:
            wb = load_workbook(BytesIO(archivo_excel.read()), data_only=True)
            sheet = wb.active

            # Leer encabezados (primera fila)
            headers = [cell.value for cell in sheet[1]]
            header_map = {
                str(h).strip().upper() if h else "": i for i, h in enumerate(headers)
            }

            # Mapeo de nombres de columnas esperadas (case-insensitive)
            columnas_esperadas = {
                "TIPO DE DOCUMENTO": "tipo_documento",
                "CUFE/CUDE": "cufe_cude",
                "FOLIO": "folio",
                "PREFIJO": "prefijo",
                "DIVISA": "divisa",
                "FORMA DE PAGO": "forma_pago",
                "MEDIO DE PAGO": "medio_pago",
                "FECHA EMISIÓN": "fecha_emision",
                "FECHA RECEPCIÓN": "fecha_recepcion",
                "NIT EMISOR": "nit_emisor",
                "NOMBRE EMISOR": "nombre_emisor",
                "NIT RECEPTOR": "nit_receptor",
                "NOMBRE RECEPTOR": "nombre_receptor",
                "IVA": "iva",
                "ICA": "ica",
                "IC": "ic",
                "INC": "inc",
                "TIMBRE": "timbre",
                "INC BOLSAS": "inc_bolsas",
                "IN CARBONO": "in_carbono",
                "IN COMBUSTIBLES": "in_combustibles",
                "IC DATOS": "ic_datos",
                "ICL": "icl",
                "INPP": "inpp",
                "IBUA": "ibua",
                "ICUI": "icui",
                "RETE IVA": "rete_iva",
                "RETE RENTA": "rete_renta",
                "RETE ICA": "rete_ica",
                "TOTAL": "total",
                "ESTADO": "estado",
                "GRUPO": "grupo",
            }

            # Crear mapeo de índices de columnas
            col_indices = {}
            for col_nombre, campo in columnas_esperadas.items():
                if col_nombre in header_map:
                    col_indices[campo] = header_map[col_nombre]

            # Procesar cada fila (empezando desde la fila 2)
            for row_idx, row in enumerate(
                sheet.iter_rows(min_row=2, values_only=True), start=2
            ):
                if not any(row):
                    continue

                # Extraer valores de la fila
                datos_fila = {}
                for campo, idx in col_indices.items():
                    if idx < len(row):
                        datos_fila[campo] = row[idx]
                    else:
                        datos_fila[campo] = None

                # Validar y procesar la fila
                resultado = self._validar_fila(datos_fila, row_idx)
                documentos_validados.append(resultado)

        except Exception as e:
            logger.error(f"Error al procesar Excel: {str(e)}", exc_info=True)
            raise ValueError(f"Error al procesar el archivo Excel: {str(e)}")

        return documentos_validados

    @staticmethod
    def _extraer_datos_crudos_fila_importacion(datos_fila: Dict) -> Dict:
        return {
            "tipo_documento_excel": str(datos_fila.get("tipo_documento", ""))
            .strip()
            .upper(),
            "cufe_cude": (
                str(datos_fila.get("cufe_cude", "")).strip()
                if datos_fila.get("cufe_cude")
                else ""
            ),
            "folio_str": (
                str(datos_fila.get("folio", "")).strip()
                if datos_fila.get("folio")
                else ""
            ),
            "prefijo_str": (
                str(datos_fila.get("prefijo", "")).strip()
                if datos_fila.get("prefijo")
                else ""
            ),
            "nit_emisor": (
                str(datos_fila.get("nit_emisor", "")).strip()
                if datos_fila.get("nit_emisor")
                else ""
            ),
            "nit_receptor": (
                str(datos_fila.get("nit_receptor", "")).strip()
                if datos_fila.get("nit_receptor")
                else ""
            ),
            "fecha_emision": datos_fila.get("fecha_emision"),
            "total": datos_fila.get("total"),
            "iva": datos_fila.get("iva") or Decimal("0"),
        }

    @staticmethod
    def _clase_documento_desde_tipo_excel_o_none(
        tipo_documento_excel: str,
    ) -> Optional[int]:
        return TipoDocumentoConstants.obtener_clase_desde_tipo_excel(
            tipo_documento_excel
        )

    def _validar_prefijo_folio_fila_importacion(
        self,
        prefijo_str: str,
        folio_str: str,
    ) -> Tuple[Optional[str], Optional[str], List[str]]:
        errores: List[str] = []
        prefijo, folio = self._extraer_prefijo_folio(prefijo_str, folio_str)
        if not prefijo or not folio:
            errores.append(
                f"No se pudo extraer prefijo y folio válidos. "
                f"Prefijo recibido: '{prefijo_str}', Folio recibido: '{folio_str}'. "
                f"Prefijos válidos: {', '.join(self.prefijos_bodega) if self.prefijos_bodega else 'Ninguno'}"
            )
            return None, None, errores
        if prefijo not in self.prefijos_bodega:
            errores.append(
                f"Prefijo '{prefijo}' no es válido. Prefijos válidos: {', '.join(self.prefijos_bodega) if self.prefijos_bodega else 'Ninguno'}"
            )
        return prefijo, folio, errores

    def _resolver_documento_relacionado_nc_fila(
        self,
        clase_documento: int,
        prefijo: str,
        folio: str,
        nit_receptor: str,
        fecha_procesada: date,
        valor_sin_iva: Decimal,
    ) -> Tuple[Optional[int], List[str]]:
        advertencias: List[str] = []
        if clase_documento != TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA:
            return None, advertencias
        factura_relacionada = buscar_factura_relacionada(
            prefijo,
            folio,
            nit_receptor,
            fecha_procesada,
            valor_sin_iva,
            clase_documento,
        )
        if factura_relacionada:
            return factura_relacionada.id, advertencias
        advertencias.append("No se encontró factura relacionada para la nota crédito")
        return None, advertencias

    def _validar_fila(self, datos_fila: Dict, fila_numero: int) -> Dict:
        """Valida una fila del Excel y retorna resultado de validación.

        Args:
            datos_fila: Diccionario con datos de la fila
            fila_numero: Número de fila en el Excel

        Returns:
            Diccionario con datos validados y estado de importación
        """
        errores = []
        advertencias = []
        importable = False

        crudos = self._extraer_datos_crudos_fila_importacion(datos_fila)
        tipo_documento_excel = crudos["tipo_documento_excel"]
        cufe_cude = crudos["cufe_cude"]
        folio_str = crudos["folio_str"]
        prefijo_str = crudos["prefijo_str"]
        nit_emisor = crudos["nit_emisor"]
        nit_receptor = crudos["nit_receptor"]
        fecha_emision = crudos["fecha_emision"]
        total = crudos["total"]
        iva = crudos["iva"]

        clase_documento = self._clase_documento_desde_tipo_excel_o_none(
            tipo_documento_excel
        )
        if not clase_documento:
            errores.append(f"Tipo de documento '{tipo_documento_excel}' no es válido")
            return self._crear_resultado_validacion(
                datos_fila, fila_numero, importable, errores, advertencias
            )

        # Validar NIT según tipo de documento
        nit_valido, nit_comparado, nit_empresa_usado = self._validar_nit_empresa(
            nit_emisor, nit_receptor, clase_documento
        )
        if not nit_valido:
            campo_nit = (
                "emisor"
                if clase_documento in TipoDocumentoConstants.get_clases_venta()
                else "receptor"
            )
            errores.append(
                f"NIT {campo_nit} '{nit_comparado}' no corresponde al NIT de la empresa '{nit_empresa_usado}'"
            )
            return self._crear_resultado_validacion(
                datos_fila, fila_numero, importable, errores, advertencias
            )

        prefijo, folio, errores_prefijo = self._validar_prefijo_folio_fila_importacion(
            prefijo_str, folio_str
        )
        if errores_prefijo:
            errores.extend(errores_prefijo)
            return self._crear_resultado_validacion(
                datos_fila, fila_numero, importable, errores, advertencias
            )

        # Validar que el documento no exista
        documento_existe = self._verificar_documento_existe(
            cufe_cude, clase_documento, prefijo, folio
        )
        if documento_existe:
            errores.append("El documento ya existe en el sistema")
            return self._crear_resultado_validacion(
                datos_fila, fila_numero, importable, errores, advertencias
            )

        # Procesar fecha
        fecha_procesada = self._procesar_fecha(fecha_emision)
        if not fecha_procesada:
            errores.append("Fecha de emisión no válida")
            return self._crear_resultado_validacion(
                datos_fila, fila_numero, importable, errores, advertencias
            )

        # Calcular valor sin IVA
        valor_sin_iva = calcular_valor_sin_iva(
            Decimal(str(total)) if total else Decimal("0"),
            Decimal(str(iva)) if iva else Decimal("0"),
            self.iva_incluido,
        )

        documento_relacionado_id, adv_nc = self._resolver_documento_relacionado_nc_fila(
            clase_documento,
            prefijo,
            folio,
            nit_receptor,
            fecha_procesada,
            valor_sin_iva,
        )
        advertencias.extend(adv_nc)

        # Si no hay errores críticos, el documento es importable
        if not errores:
            importable = True

        # Preparar datos procesados
        datos_procesados = {
            "tipo_documento": tipo_documento_excel,
            "clase_documento": clase_documento,
            "cufe_cude": cufe_cude,
            "prefijo": prefijo,
            "folio": folio,
            "fecha_emision": fecha_procesada.isoformat() if fecha_procesada else None,
            "nit_emisor": nit_emisor,
            "nit_receptor": nit_receptor,
            "valor_sin_iva": str(valor_sin_iva),
            "total": str(total) if total else "0",
            "documento_relacionado_id": documento_relacionado_id,
        }

        return self._crear_resultado_validacion(
            datos_fila, fila_numero, importable, errores, advertencias, datos_procesados
        )

    def _validar_nit_empresa(
        self, nit_emisor: str, nit_receptor: str, clase_documento: int
    ) -> tuple:
        """Valida que el NIT corresponda a la empresa según el tipo de documento.

        Returns:
            Tupla (es_valido, nit_comparado, nit_empresa_usado)
        """
        if not self.nit_empresa:
            return False, nit_emisor or nit_receptor, "No configurado"

        # Normalizar NITs (remover puntos, guiones, espacios)
        def normalizar_nit(nit: str) -> str:
            return nit.replace(".", "").replace("-", "").replace(" ", "").upper()

        nit_empresa_normalizado = normalizar_nit(self.nit_empresa)
        nit_emisor_normalizado = normalizar_nit(nit_emisor) if nit_emisor else ""
        nit_receptor_normalizado = normalizar_nit(nit_receptor) if nit_receptor else ""

        # Factura Venta, NC, Doc Soporte: NIT emisor debe ser igual a NIT empresa
        if clase_documento in [
            TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            TipoDocumentoConstants.CLASE_DOC_SOPORTE,
        ]:
            es_valido = nit_emisor_normalizado == nit_empresa_normalizado
            return es_valido, nit_emisor or "(vacío)", self.nit_empresa

        # Factura Compra: NIT receptor debe ser igual a NIT empresa
        if clase_documento == TipoDocumentoConstants.CLASE_FACTURA_COMPRA:
            es_valido = nit_receptor_normalizado == nit_empresa_normalizado
            return es_valido, nit_receptor or "(vacío)", self.nit_empresa

        return False, nit_emisor or nit_receptor or "(vacío)", self.nit_empresa

    def _extraer_prefijo_folio(self, prefijo_str: str, folio_str: str) -> tuple:
        """
        Extrae prefijo y folio desde los strings proporcionados.
        """
        # Limpiar strings
        prefijo_str = str(prefijo_str).strip() if prefijo_str else ""
        folio_str = str(folio_str).strip() if folio_str else ""

        logger.info(
            f"Extrayendo prefijo/folio. Prefijo: '{prefijo_str}', Folio: '{folio_str}'"
        )
        logger.info(f"Prefijos bodega disponibles: {self.prefijos_bodega}")

        # Si hay prefijo y folio separados, validar que el prefijo sea válido
        if prefijo_str and folio_str:
            try:
                folio_int = int(folio_str)
                # Validar que el prefijo esté en la lista de prefijos válidos
                prefijo_limpio = prefijo_str.strip()
                if prefijo_limpio and prefijo_limpio in self.prefijos_bodega:
                    logger.info(f"Prefijo válido encontrado: '{prefijo_limpio}'")
                    return prefijo_limpio, folio_int
                else:
                    # Prefijo no válido o vacío, intentar extraer desde folio
                    logger.warning(
                        f"Prefijo '{prefijo_limpio}' no es válido (no está en prefijos válidos: {self.prefijos_bodega}). "
                        f"Intentando extraer desde folio: '{folio_str}'"
                    )
                    if folio_str:
                        prefijo, folio = extraer_prefijo_folio(
                            folio_str, self.prefijos_bodega
                        )
                        if prefijo and prefijo in self.prefijos_bodega:
                            return prefijo, folio
                    # Si no se puede extraer, usar el prefijo del folio si está disponible
                    # Intentar combinar prefijo_str y folio_str
                    combinado = f"{prefijo_str}{folio_str}"
                    prefijo, folio = extraer_prefijo_folio(
                        combinado, self.prefijos_bodega
                    )
                    if prefijo and prefijo in self.prefijos_bodega:
                        return prefijo, folio
            except ValueError:
                pass

        # Si solo hay folio (que puede contener prefijo), extraerlo
        if folio_str and not prefijo_str:
            prefijo, folio = extraer_prefijo_folio(folio_str, self.prefijos_bodega)
            if prefijo and prefijo in self.prefijos_bodega:
                return prefijo, folio

        # Si hay prefijo pero no folio, intentar extraer desde prefijo
        if prefijo_str and not folio_str:
            prefijo, folio = extraer_prefijo_folio(prefijo_str, self.prefijos_bodega)
            if prefijo and prefijo in self.prefijos_bodega:
                return prefijo, folio

        # Si hay ambos pero no se pudo validar, intentar combinarlos
        if prefijo_str and folio_str:
            combinado = f"{prefijo_str}{folio_str}"
            prefijo, folio = extraer_prefijo_folio(combinado, self.prefijos_bodega)
            if prefijo and prefijo in self.prefijos_bodega:
                return prefijo, folio

        logger.warning(
            f"No se pudo extraer prefijo válido. Prefijo recibido: '{prefijo_str}', Folio recibido: '{folio_str}'. "
            f"Prefijos válidos disponibles: {self.prefijos_bodega}"
        )
        return "", 0

    def _verificar_documento_existe(
        self, cufe_cude: str, clase_documento: int, prefijo: str, folio: int
    ) -> bool:
        """
        Verifica si el documento ya existe en el sistema.
        """
        # Buscar por CUFE/CUDE
        if cufe_cude:
            try:
                DocumentoElectronico.objects.get(cufe=cufe_cude)
                return True
            except ObjectDoesNotExist:
                pass

        # Buscar por tipo_documento + prefijo + numero_documento
        try:
            tipo_documento = TipoDocumento.objects.filter(
                clase_documento=clase_documento
            ).first()
            if tipo_documento:
                Documento.objects.get(
                    tipo_de_documento=tipo_documento,
                    prefijo=prefijo,
                    numero_documento=folio,
                )
                return True
        except ObjectDoesNotExist:
            pass

        return False

    def _procesar_fecha(self, fecha_valor) -> Optional[date]:
        """
        Procesa un valor de fecha desde Excel.
        """
        if not fecha_valor:
            return None

        if isinstance(fecha_valor, date):
            return fecha_valor

        if isinstance(fecha_valor, datetime):
            return fecha_valor.date()

        if isinstance(fecha_valor, str):
            try:
                # Intentar parsear diferentes formatos
                for fmt in ["%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y"]:
                    try:
                        return datetime.strptime(fecha_valor.strip(), fmt).date()
                    except ValueError:
                        continue
            except Exception:
                pass

        return None

    def _crear_resultado_validacion(
        self,
        datos_fila: Dict,
        fila_numero: int,
        importable: bool,
        errores: List[str],
        advertencias: List[str],
        datos_procesados: Optional[Dict] = None,
    ) -> Dict:
        """
        Crea el diccionario de resultado de validación.
        """
        return {
            "fila": fila_numero,
            "importable": importable,
            "errores": errores,
            "advertencias": advertencias,
            "datos": {
                "tipo_documento": datos_fila.get("tipo_documento"),
                "cufe_cude": datos_fila.get("cufe_cude"),
                "folio": datos_fila.get("folio"),
                "prefijo": datos_fila.get("prefijo"),
                "fecha_emision": datos_fila.get("fecha_emision"),
                "nit_emisor": datos_fila.get("nit_emisor"),
                "nombre_emisor": datos_fila.get("nombre_emisor"),
                "nit_receptor": datos_fila.get("nit_receptor"),
                "nombre_receptor": datos_fila.get("nombre_receptor"),
                "total": datos_fila.get("total"),
                "estado": datos_fila.get("estado"),
                "grupo": datos_fila.get("grupo"),
            },
            "datos_procesados": datos_procesados or {},
        }

    @transaction.atomic
    def importar_documentos_seleccionados(
        self, documentos_validados: List[Dict], filas_seleccionadas: List[int]
    ) -> Dict:
        """Importa los documentos seleccionados directamente desde los datos validados.

        Args:
            documentos_validados: Lista completa de documentos validados (del endpoint de validación)
            filas_seleccionadas: Lista de números de fila seleccionadas para importar

        Returns:
            Diccionario con resultado de la importación
        """
        documentos_importados = []
        documentos_con_error = []

        # Convertir documentos_validados a lista de diccionarios si es necesario
        # (Django REST Framework puede enviar QueryDict u otros formatos)
        if not isinstance(documentos_validados, list):
            documentos_validados = (
                list(documentos_validados) if documentos_validados else []
            )

        # Crear diccionario indexado por fila para acceso rápido
        documentos_por_fila = {}
        for doc in documentos_validados:
            # Asegurarse de que doc es un diccionario
            if isinstance(doc, dict):
                fila = doc.get("fila")
                if fila is not None:
                    try:
                        documentos_por_fila[int(fila)] = doc
                    except (ValueError, TypeError):
                        logger.warning(f"No se pudo convertir fila a int: {fila}")
                        continue
            else:
                # Si no es dict, intentar convertir
                try:
                    doc_dict = dict(doc) if hasattr(doc, "__iter__") else {}
                    fila = doc_dict.get("fila")
                    if fila is not None:
                        try:
                            documentos_por_fila[int(fila)] = doc_dict
                        except (ValueError, TypeError):
                            logger.warning(f"No se pudo convertir fila a int: {fila}")
                            continue
                except Exception:
                    logger.warning(f"No se pudo procesar documento: {doc}")
                    continue

        # Normalizar filas_seleccionadas - extraer números de fila si vienen como objetos
        # Log para debugging
        logger.info(
            f"filas_seleccionadas recibidas: {filas_seleccionadas}, tipo: {type(filas_seleccionadas)}"
        )

        filas_normalizadas = []
        for item in filas_seleccionadas:
            try:
                if isinstance(item, (int, float)):
                    filas_normalizadas.append(int(item))
                elif isinstance(item, dict):
                    # Si es un diccionario, intentar extraer el número de fila
                    fila = item.get("fila") or item.get("id") or item.get("value")
                    if fila is not None:
                        try:
                            filas_normalizadas.append(int(fila))
                        except (ValueError, TypeError) as e:
                            logger.warning(
                                f"No se pudo convertir fila a int desde dict: {item}, error: {e}"
                            )
                            continue
                    else:
                        logger.warning(f"Dict sin campo 'fila', 'id' o 'value': {item}")
                elif isinstance(item, str):
                    try:
                        filas_normalizadas.append(int(item))
                    except ValueError as e:
                        logger.warning(
                            f"No se pudo convertir fila string a int: {item}, error: {e}"
                        )
                        continue
                else:
                    # Intentar convertir directamente
                    try:
                        filas_normalizadas.append(int(item))
                    except (ValueError, TypeError) as e:
                        logger.warning(
                            f"Tipo de fila no reconocido: {type(item)} - {item}, error: {e}"
                        )
                        continue
            except Exception as e:
                logger.error(
                    f"Error procesando item de filas_seleccionadas: {item}, error: {e}",
                    exc_info=True,
                )
                continue

        logger.info(f"filas_normalizadas: {filas_normalizadas}")

        logger.info(f"Procesando {len(filas_normalizadas)} filas para importar")
        logger.info(
            f"Documentos disponibles en documentos_por_fila: {list(documentos_por_fila.keys())}"
        )

        for fila_numero in filas_normalizadas:
            try:
                logger.info(f"Procesando fila {fila_numero}")

                # Obtener documento validado por número de fila
                doc_validado = documentos_por_fila.get(fila_numero)

                if not doc_validado:
                    logger.warning(
                        f"Documento validado no encontrado para fila {fila_numero}"
                    )
                    documentos_con_error.append(
                        {
                            "fila": fila_numero,
                            "error": "Documento validado no encontrado",
                        }
                    )
                    continue

                logger.info(
                    f"Documento encontrado para fila {fila_numero}, importable: {doc_validado.get('importable')}"
                )

                if not doc_validado.get("importable"):
                    logger.warning(f"Documento fila {fila_numero} no es importable")
                    documentos_con_error.append(
                        {
                            "fila": fila_numero,
                            "error": "Documento no es importable",
                        }
                    )
                    continue

                # Obtener datos procesados
                datos_procesados = doc_validado.get("datos_procesados", {})
                logger.info(
                    f"Datos procesados para fila {fila_numero}: {datos_procesados}"
                )

                if not datos_procesados:
                    logger.warning(
                        f"Datos procesados no encontrados para fila {fila_numero}"
                    )
                    documentos_con_error.append(
                        {
                            "fila": fila_numero,
                            "error": "Datos procesados no encontrados",
                        }
                    )
                    continue

                # Crear documento real en la base de datos
                documento_creado = self._crear_documento_completo(
                    datos_procesados, doc_validado, fila_numero
                )

                if documento_creado:
                    prefijo = datos_procesados.get("prefijo", "")
                    folio = datos_procesados.get("folio", "")
                    numero_documento = (
                        f"{prefijo}-{folio}"
                        if prefijo and folio
                        else f"Fila {fila_numero}"
                    )

                    logger.info(
                        f"Documento creado exitosamente. Fila {fila_numero}, Documento: {numero_documento}, ID: {documento_creado.get('id')}"
                    )
                    documentos_importados.append(
                        {
                            "fila": fila_numero,
                            "prefijo": prefijo,
                            "folio": folio,
                            "numero_documento": numero_documento,
                            "cufe_cude": datos_procesados.get("cufe_cude", ""),
                            "documento_id": documento_creado.get("id"),
                        }
                    )
                else:
                    documentos_con_error.append(
                        {
                            "fila": fila_numero,
                            "error": "No se pudo crear el documento",
                        }
                    )

            except Exception as e:
                logger.error(
                    f"Error al importar documento fila {fila_numero}: {str(e)}",
                    exc_info=True,
                )
                documentos_con_error.append(
                    {
                        "fila": fila_numero,
                        "error": str(e),
                    }
                )

        logger.info(
            f"Importación completada. Importados: {len(documentos_importados)}, Errores: {len(documentos_con_error)}"
        )

        return {
            "documentos_importados": len(documentos_importados),
            "documentos_con_error": len(documentos_con_error),
            "detalle_errores": documentos_con_error,
            "documentos_creados": documentos_importados,
        }

    def _normalizar_nit(self, nit: str) -> str:
        """
        Normaliza un NIT removiendo puntos, guiones y espacios.
        """
        if not nit:
            return ""
        return nit.replace(".", "").replace("-", "").replace(" ", "").upper()

    def _obtener_tipo_identificacion_por_codigo(
        self, codigo_dian: str
    ) -> Optional[TipoDeIdentificacion]:
        """Obtiene el tipo de identificación por código DIAN.

        Args:
            codigo_dian: Código DIAN (ej: "31" para NIT, "13" para Cédula)

        Returns:
            Instancia de TipoDeIdentificacion o None si hay error
        """
        try:
            tipo = TipoDeIdentificacion.objects.filter(codigo_dian=codigo_dian).first()
            if tipo:
                return tipo

            logger.warning(
                f"No se encontró tipo de identificación con código DIAN {codigo_dian}"
            )
            return None

        except Exception as e:
            logger.error(
                f"Error al obtener tipo de identificación código DIAN {codigo_dian}: {str(e)}",
                exc_info=True,
            )
            return None

    def _determinar_tipo_identificacion(
        self, nit: str
    ) -> Tuple[Optional[TipoDeIdentificacion], bool]:
        """Determina el tipo de identificación basado en el NIT.

        Basado en la lógica de Visual Basic.

        Args:
            nit: NIT del tercero (normalizado)

        Returns:
            Tupla (TipoDeIdentificacion, es_cliente)
            - es_cliente: True si es cédula (persona natural), False si es NIT (empresa)
        """
        try:
            # Si el NIT tiene 9 dígitos y empieza con "9" o "8" → NIT (empresa)
            if len(nit) == 9 and (nit.startswith("9") or nit.startswith("8")):
                tipo = self._obtener_tipo_identificacion_por_codigo("31")
                return tipo, False  # No es cliente (es empresa)

            # Por defecto → Cédula (persona natural)
            tipo = self._obtener_tipo_identificacion_por_codigo("13")
            return tipo, True  # Es cliente (persona natural)

        except Exception as e:
            logger.error(
                f"Error al determinar tipo de identificación para NIT {nit}: {str(e)}",
                exc_info=True,
            )
            # Fallback a NIT
            tipo = self._obtener_tipo_identificacion_por_codigo("31")
            return tipo, False

    @staticmethod
    def _separar_nombres_apellidos(
        nombre_completo: str,
    ) -> Tuple[str, str, str, str]:
        """Separa nombres y apellidos desde un nombre completo.

        Basado en la lógica de Visual Basic Devolver_Nombres_Apellidos.

        Args:
            nombre_completo: Nombre completo del cliente

        Returns:
            Tupla (nombre_1, nombre_2, apellido_1, apellido_2)
        """
        if not nombre_completo:
            return "", "", "", ""

        # Limpiar espacios múltiples
        nombre_limpio = nombre_completo.strip()
        while "  " in nombre_limpio:
            nombre_limpio = nombre_limpio.replace("  ", " ")

        # Dividir por espacios
        partes = nombre_limpio.split()

        nombre_1 = ""
        nombre_2 = ""
        apellido_1 = ""
        apellido_2 = ""

        num_partes = len(partes)

        if num_partes == 1:
            # Solo un nombre → asignar a nombre_1 y apellido_1
            nombre_1 = partes[0]
            apellido_1 = partes[0]
        elif num_partes == 2:
            # Nombre Apellido
            nombre_1 = partes[0]
            apellido_1 = partes[1]
        elif num_partes == 3:
            # Nombre Apellido1 Apellido2
            nombre_1 = partes[0]
            apellido_1 = partes[1]
            apellido_2 = partes[2]
        else:
            # 4 o más partes: Nombre1 Nombre2 Apellido1 Apellido2...
            nombre_1 = partes[0]
            nombre_2 = partes[1] if num_partes > 1 else ""
            apellido_1 = partes[2] if num_partes > 2 else ""
            apellido_2 = partes[3] if num_partes > 3 else ""

        return nombre_1, nombre_2, apellido_1, apellido_2

    @staticmethod
    def _construir_datos_tercero_nuevo_importacion_dian(
        nit_normalizado: str,
        nombre_limpio: str,
        tipo_identificacion,
        es_cliente: bool,
    ) -> Dict[str, Any]:
        descripcion = (
            nombre_limpio[:200] if nombre_limpio else f"Tercero {nit_normalizado}"
        )
        datos_tercero: Dict[str, Any] = {
            "identificacion": nit_normalizado,
            "descripcion": descripcion,
            "tipo_identificacion": tipo_identificacion,
            "activo": True,
            "contacto": "(IMPORTADOR DIAN)",
        }
        if es_cliente:
            nombre_1, nombre_2, apellido_1, apellido_2 = (
                ImportarDocumentoElectronicoService._separar_nombres_apellidos(
                    nombre_limpio
                )
            )
            datos_tercero.update(
                {
                    "nombre_1": nombre_1[:100] if nombre_1 else "",
                    "nombre_2": nombre_2[:100] if nombre_2 else "",
                    "apellido_1": apellido_1[:100] if apellido_1 else "",
                    "apellido_2": apellido_2[:100] if apellido_2 else "",
                    "naturaleza_juridica": "N",
                }
            )
        else:
            datos_tercero.update(
                {
                    "nombre_1": (
                        nombre_limpio[:100]
                        if nombre_limpio
                        else f"Tercero {nit_normalizado}"
                    ),
                    "naturaleza_juridica": "J",
                }
            )
        return datos_tercero

    def _obtener_o_crear_tercero(
        self, nit: str, nombre: str = "", es_factura_venta: bool = False
    ) -> Optional[Tercero]:
        """Obtiene un tercero por NIT o lo crea si no existe.

        Basado en la lógica de Visual Basic Intentar_CrearTercero.

        Args:
            nit: NIT del tercero
            nombre: Nombre del tercero (opcional, para crear si no existe)
            es_factura_venta: True si es factura de venta (usa receptor), False si es compra (usa emisor)

        Returns:
            Instancia de Tercero o None si hay error
        """
        if not nit:
            return None

        nit_normalizado = self._normalizar_nit(nit)
        if not nit_normalizado:
            return None

        try:
            # Buscar tercero por identificación
            tercero = Tercero.objects.filter(identificacion=nit_normalizado).first()

            if tercero:
                return tercero

            # Si no existe y tenemos nombre, crear uno con la lógica completa
            if not nombre:
                logger.warning(
                    f"Tercero con NIT {nit_normalizado} no encontrado y no se proporcionó nombre para crearlo"
                )
                return None

            # Determinar tipo de identificación y si es cliente (persona natural)
            tipo_identificacion, es_cliente = self._determinar_tipo_identificacion(
                nit_normalizado
            )
            if not tipo_identificacion:
                logger.error(
                    f"No se pudo obtener tipo de identificación para crear tercero {nit_normalizado}"
                )
                return None

            nombre_limpio = nombre.strip().upper()
            datos_tercero = self._construir_datos_tercero_nuevo_importacion_dian(
                nit_normalizado,
                nombre_limpio,
                tipo_identificacion,
                es_cliente,
            )

            logger.info(
                f"Creando tercero nuevo - NIT: {nit_normalizado}, "
                f"Nombre: {nombre_limpio}, Tipo: {'Cliente' if es_cliente else 'Empresa'}"
            )

            tercero = Tercero.objects.create(**datos_tercero)
            return tercero

        except Exception as e:
            logger.error(
                f"Error al obtener/crear tercero NIT {nit_normalizado}: {str(e)}",
                exc_info=True,
            )
            return None

    def _obtener_tipo_documento(self, clase_documento: int) -> Optional[TipoDocumento]:
        """Obtiene el TipoDocumento basado en la clase de documento.

        Args:
            clase_documento: Clase de documento (1=Factura Venta, 4=Factura Compra, etc.)

        Returns:
            Instancia de TipoDocumento o None si hay error
        """
        try:
            tipo_doc = TipoDocumento.objects.filter(
                clase_documento=clase_documento,
                activo=True,
                es_documento_electronico=True,
            ).first()

            if not tipo_doc:
                logger.warning(
                    f"No se encontró TipoDocumento activo con clase_documento={clase_documento}"
                )

            return tipo_doc
        except Exception as e:
            logger.error(
                f"Error al obtener TipoDocumento clase_documento={clase_documento}: {str(e)}",
                exc_info=True,
            )
            return None

    def _obtener_forma_pago_credito(self) -> Optional[FormaDePago]:
        """Obtiene una forma de pago a crédito por defecto.

        Returns:
            Instancia de FormaDePago a crédito o None
        """
        try:
            forma_pago = FormaDePago.objects.filter(
                activo=True, metodo_pago_dian=ValoresMetodoDePagoDian.CREDITO
            ).first()
            return forma_pago
        except Exception as e:
            logger.warning(f"Error al obtener forma de pago crédito: {str(e)}")
            return None

    @transaction.atomic
    def _crear_documento_completo(
        self, datos_procesados: Dict, doc_validado: Dict, fila_numero: int
    ) -> Optional[Dict]:
        """Crea un documento completo con DocumentoElectronico en la base de datos.

        Args:
            datos_procesados: Datos procesados del documento
            doc_validado: Documento validado completo (incluye datos originales)
            fila_numero: Número de fila

        Returns:
            Dict con información del documento creado o None si hay error
        """
        try:
            clase_documento = datos_procesados.get("clase_documento")
            prefijo = datos_procesados.get("prefijo", "")
            folio = datos_procesados.get("folio")
            fecha_emision = datos_procesados.get("fecha_emision")
            nit_emisor = datos_procesados.get("nit_emisor", "")
            nit_receptor = datos_procesados.get("nit_receptor", "")
            cufe_cude = datos_procesados.get("cufe_cude", "")
            total = Decimal(datos_procesados.get("total", "0"))
            valor_sin_iva = Decimal(datos_procesados.get("valor_sin_iva", "0"))

            # Obtener datos originales del Excel
            datos_originales = doc_validado.get("datos", {})
            nombre_emisor = datos_originales.get("nombre_emisor", "")
            nombre_receptor = datos_originales.get("nombre_receptor", "")

            # Obtener TipoDocumento
            tipo_documento = self._obtener_tipo_documento(clase_documento)
            if not tipo_documento:
                logger.error(
                    f"Fila {fila_numero}: No se pudo obtener TipoDocumento para clase_documento={clase_documento}"
                )
                return None

            DocumentoService.asegurar_tipo_contabilidad_para_tipo_documento(
                self.user, tipo_documento
            )

            # Determinar tercero según tipo de documento
            # Factura Venta: tercero es el receptor (cliente)
            # Factura Compra: tercero es el emisor (proveedor)
            es_factura_venta = (
                clase_documento in TipoDocumentoConstants.get_clases_venta()
            )
            if es_factura_venta:
                nit_tercero = nit_receptor
                nombre_tercero = nombre_receptor
            else:
                nit_tercero = nit_emisor
                nombre_tercero = nombre_emisor

            # Obtener o crear tercero (pasar es_factura_venta para contexto)
            tercero = self._obtener_o_crear_tercero(
                nit_tercero, nombre_tercero, es_factura_venta
            )
            if not tercero:
                logger.error(
                    f"Fila {fila_numero}: No se pudo obtener/crear tercero con NIT {nit_tercero}"
                )
                return None

            # Obtener forma de pago (a crédito por defecto para documentos electrónicos)
            forma_pago = self._obtener_forma_pago_credito()
            if not forma_pago:
                logger.warning(
                    f"Fila {fila_numero}: No se encontró forma de pago a crédito, usando primera disponible"
                )
                forma_pago = FormaDePago.objects.filter(activo=True).first()
                if not forma_pago:
                    logger.error(
                        f"Fila {fila_numero}: No hay formas de pago disponibles"
                    )
                    return None

            # Parsear fecha
            try:
                if isinstance(fecha_emision, str):
                    fecha_doc = datetime.fromisoformat(
                        fecha_emision.replace("Z", "+00:00")
                    ).date()
                elif isinstance(fecha_emision, date):
                    fecha_doc = fecha_emision
                else:
                    fecha_doc = date.today()
            except Exception as e:
                logger.warning(
                    f"Fila {fila_numero}: Error al parsear fecha '{fecha_emision}', usando fecha actual: {str(e)}"
                )
                fecha_doc = date.today()

            # Preparar datos para crear documento
            documento_data = {
                "tipo_de_documento": tipo_documento.id,
                "prefijo": prefijo,
                "numero_documento": int(folio),
                "fecha": fecha_doc.isoformat(),
                "tercero": tercero.id,
                "forma_de_pago": forma_pago.id,
                "tot_gran_total": float(total),
                "tot_valor_iva": float(total - valor_sin_iva),
                "anulado": False,
            }

            # Validar campos requeridos
            DocumentoService.validate_required_fields(documento_data)

            # Preparar datos del documento
            # Nota: _preparar_datos_documento ya valida unicidad internamente
            documento_data = DocumentoService._preparar_datos_documento(
                self.user, documento_data, tipo_documento
            )

            # Verificar que no requiera incremento de consecutivo (ya tenemos el número del Excel)
            requiere_incremento = documento_data.pop(
                "_requiere_incremento_consecutivo", False
            )
            if requiere_incremento:
                logger.warning(
                    f"Fila {fila_numero}: El documento requiere incremento de consecutivo, pero usaremos el folio del Excel"
                )

            # Crear documento usando serializer
            serializer = DocumentoSerializer(data=documento_data)
            serializer.is_valid(raise_exception=True)
            documento = serializer.save()

            logger.info(
                f"Fila {fila_numero}: Documento creado - ID: {documento.id}, Prefijo: {prefijo}, Folio: {folio}"
            )

            # Crear DocumentoElectronico
            if cufe_cude:
                info_electronica = {
                    "cufe": cufe_cude,
                    "estado_envio": EstadoEnvioChoices.ENVIADO,  # Asumimos que está enviado si tiene CUFE
                }

                try:
                    DocumentoService._registrar_documento_electronico(
                        documento, info_electronica
                    )
                    logger.info(
                        f"Fila {fila_numero}: DocumentoElectronico creado con CUFE: {cufe_cude[:20]}..."
                    )
                except Exception as e:
                    logger.error(
                        f"Fila {fila_numero}: Error al crear DocumentoElectronico: {str(e)}",
                        exc_info=True,
                    )
                    # No fallar la importación si falla el documento electrónico

            return {
                "id": documento.id,
                "prefijo": prefijo,
                "folio": folio,
                "numero_documento": documento.numero_documento,
            }

        except Exception as e:
            logger.error(
                f"Fila {fila_numero}: Error al crear documento completo: {str(e)}",
                exc_info=True,
            )
            return None
