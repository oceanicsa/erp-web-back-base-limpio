"""
Servicios para manejo de papelera de terceros
"""

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError, RestrictedError
from django.utils import timezone

from ewoa.common.models.tercero import (
    PapeleraTercero,
    PapeleraTerceroDato,
    PapeleraTerceroDireccionDespacho,
    PapeleraTerceroEmail,
    PapeleraTerceroResponsabilidadDian,
    PapeleraTerceroTelefono,
    PapeleraTerceroTipoDeImpuestoDian,
    Tercero,
    TerceroDato,
    TerceroDireccionDespacho,
    TerceroEmail,
    TerceroResponsabilidadDian,
    TerceroTelefono,
    TerceroTipoDeImpuestoDian,
)

User = get_user_model()


class TerceroPapeleraService:
    """Servicio para manejo de papelera de terceros"""

    @classmethod
    def eliminar_tercero(cls, tercero_id, user=None):
        """
        Eliminar un tercero y guardar toda su información en la papelera

        Args:
            tercero_id (int): ID del tercero a eliminar
            user: Usuario que realiza la eliminación

        Returns:
            dict: Resultado de la operación
        """
        try:
            with transaction.atomic():
                # Obtener el tercero
                tercero = Tercero.objects.get(id=tercero_id)

                # Si ya existe un registro en papelera con esta identificación,
                # eliminarlo para poder guardar el tercero actual (el más reciente)
                papelera_existente = PapeleraTercero.objects.filter(
                    identificacion=tercero.identificacion
                ).first()
                if papelera_existente:
                    cls._eliminar_registros_papelera(papelera_existente.tercero)

                # Crear registro en papelera del tercero principal
                from datetime import datetime

                descripcion_unica = f"Papelera_{tercero.identificacion}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

                papelera_tercero = PapeleraTercero.objects.create(
                    tercero=tercero.id,
                    identificacion=tercero.identificacion,
                    digito_verificacion=tercero.digito_verificacion,
                    nombre_1=tercero.nombre_1,
                    nombre_2=tercero.nombre_2,
                    apellido_1=tercero.apellido_1,
                    apellido_2=tercero.apellido_2,
                    tipo_identificacion=tercero.tipo_identificacion,
                    tipo_tercero=tercero.tipo_tercero,
                    centro_costo=tercero.centro_costo,
                    vendedor=tercero.vendedor,
                    ciudad=tercero.ciudad,
                    forma_de_pago_predeterminada=tercero.forma_de_pago_predeterminada,
                    forma_de_pago_proveedor=tercero.forma_de_pago_proveedor,
                    responsable_de_iva=tercero.responsable_de_iva,
                    actividad_economica=tercero.actividad_economica,
                    es_cliente=tercero.es_cliente,
                    es_proveedor=tercero.es_proveedor,
                    es_declarante=tercero.es_declarante,
                    pagina_web=tercero.pagina_web,
                    naturaleza_juridica=tercero.naturaleza_juridica,
                    autorretenedor_en_compra=tercero.autorretenedor_en_compra,
                    agente_retenedor_en_venta=tercero.agente_retenedor_en_venta,
                    observaciones=tercero.observaciones,
                    direccion=tercero.direccion,
                    contacto=tercero.contacto,
                    descripcion=descripcion_unica,
                    deleted_by=user.username if user else None,
                )

                # Copiar etiquetas
                if tercero.etiquetas.exists():
                    papelera_tercero.etiquetas.set(tercero.etiquetas.all())

                # Guardar teléfonos en papelera
                for telefono in tercero.telefonos_tercero.all():
                    PapeleraTerceroTelefono.objects.create(
                        tercero_telefono=telefono.id,
                        tercero=tercero.id,
                        telefono=telefono.telefono,
                        etiqueta=telefono.etiqueta,
                        es_whatsapp=telefono.es_whatsapp,
                        deleted_by=user.username if user else None,
                    )

                # Guardar emails en papelera
                for email in tercero.emails_tercero.all():
                    PapeleraTerceroEmail.objects.create(
                        tercero_email=email.id,
                        tercero=tercero.id,
                        email=email.email,
                        envio_informes=email.envio_informes,
                        envio_factura_electronica=email.envio_factura_electronica,
                        notificacion_resolucion=email.notificacion_resolucion,
                        notificacion_certificado_digital=email.notificacion_certificado_digital,
                        notificacion_folio=email.notificacion_folio,
                        notificacion_cartera=email.notificacion_cartera,
                        deleted_by=user.username if user else None,
                    )

                # Guardar direcciones en papelera
                for direccion in tercero.direcciones_despacho.all():
                    PapeleraTerceroDireccionDespacho.objects.create(
                        tercero_direccion=direccion.id,
                        tercero=tercero.id,
                        numero_direccion=direccion.numero_direccion,
                        ciudad=direccion.ciudad,
                        direccion=direccion.direccion,
                        telefono=direccion.telefono,
                        deleted_by=user.username if user else None,
                    )

                # Guardar datos adicionales en papelera
                for dato in tercero.datos_tercero.all():
                    PapeleraTerceroDato.objects.create(
                        tercero_dato=dato.id,
                        tercero=tercero.id,
                        dato=dato.dato,
                        valor_texto=dato.valor_texto,
                        valor_numerico=dato.valor_numerico,
                        valor_booleano=dato.valor_booleano,
                        deleted_by=user.username if user else None,
                    )

                # Guardar responsabilidades DIAN en papelera
                for responsabilidad in tercero.responsabilidades_dian.all():
                    PapeleraTerceroResponsabilidadDian.objects.create(
                        tercero_responsabilidad=responsabilidad.id,
                        tercero=tercero.id,
                        responsabilidad=responsabilidad.responsabilidad,
                        deleted_by=user.username if user else None,
                    )

                # Guardar tipos de impuesto DIAN en papelera
                for tipo_impuesto in tercero.tipos_de_impuesto_dian.all():
                    PapeleraTerceroTipoDeImpuestoDian.objects.create(
                        tercero_tipo_impuesto=tipo_impuesto.id,
                        tercero=tercero.id,
                        tipo_de_impuesto=tipo_impuesto.tipo_de_impuesto,
                        deleted_by=user.username if user else None,
                    )

                # Eliminar el tercero y todas sus relaciones
                tercero.delete()

                return {
                    "success": True,
                    "message": "Tercero eliminado exitosamente y guardado en papelera",
                    "papelera_id": papelera_tercero.id,
                }

        except Tercero.DoesNotExist:
            return {
                "success": False,
                "message": "El tercero no existe",
                "error": "TER_003",
                "error_type": "DoesNotExist",
                "error_details": None,
            }
        except ProtectedError as e:
            # Error cuando el tercero está siendo usado por otras relaciones
            protected_objects = []
            if hasattr(e, "protected_objects"):
                protected_objects = [
                    str(obj) for obj in e.protected_objects[:5]
                ]  # Limitar a 5 objetos

            error_message = "No se puede eliminar el tercero porque está siendo utilizado en otras operaciones"
            if protected_objects:
                error_message += (
                    f". Relaciones encontradas: {', '.join(protected_objects)}"
                )

            return {
                "success": False,
                "message": error_message,
                "error": "TER_005",
                "error_type": "ProtectedError",
                "error_details": {
                    "protected_objects": protected_objects,
                    "full_error": str(e),
                },
            }
        except RestrictedError as e:
            # Error cuando el tercero está siendo usado por relaciones con RESTRICT
            print(
                f"[DEBUG TerceroPapeleraService] RestrictedError capturado: {type(e)}"
            )
            print(f"[DEBUG TerceroPapeleraService] Error completo: {str(e)}")
            print(
                f"[DEBUG TerceroPapeleraService] Error args: {e.args if hasattr(e, 'args') else 'N/A'}"
            )

            # RestrictedError tiene los objetos en e.args[1] como un set
            restricted_objects = []
            if hasattr(e, "args") and len(e.args) > 1:
                # e.args[1] es un set con los objetos restringidos
                restricted_set = e.args[1]
                if isinstance(restricted_set, (set, list, tuple)):
                    # Convertir a lista y limitar a 5 objetos
                    restricted_list = list(restricted_set)[:5]
                    restricted_objects = [str(obj) for obj in restricted_list]
            elif hasattr(e, "restricted_objects"):
                # Si tiene atributo restricted_objects, convertir a lista
                restricted_set = e.restricted_objects
                if isinstance(restricted_set, (set, list, tuple)):
                    restricted_list = list(restricted_set)[:5]
                    restricted_objects = [str(obj) for obj in restricted_list]
            elif hasattr(e, "protected_objects"):
                # Fallback a protected_objects si existe
                protected_set = e.protected_objects
                if isinstance(protected_set, (set, list, tuple)):
                    protected_list = list(protected_set)[:5]
                    restricted_objects = [str(obj) for obj in protected_list]

            print(
                f"[DEBUG TerceroPapeleraService] Restricted objects: {restricted_objects}"
            )

            error_message = "No se puede eliminar el tercero porque está siendo utilizado en otras operaciones"
            if restricted_objects:
                error_message += (
                    f". Relaciones encontradas: {', '.join(restricted_objects)}"
                )

            result = {
                "success": False,
                "message": error_message,
                "error": "TER_005",
                "error_type": "RestrictedError",
                "error_details": {
                    "restricted_objects": restricted_objects,
                    "full_error": str(e),
                },
            }
            print(f"[DEBUG TerceroPapeleraService] Resultado RestrictedError: {result}")
            return result
        except IntegrityError as e:
            # Error de integridad de base de datos
            print(f"[DEBUG TerceroPapeleraService] IntegrityError capturado: {type(e)}")
            print(f"[DEBUG TerceroPapeleraService] Error completo: {str(e)}")
            print(
                f"[DEBUG TerceroPapeleraService] Error args: {e.args if hasattr(e, 'args') else 'N/A'}"
            )
            if hasattr(e, "__cause__"):
                print(f"[DEBUG TerceroPapeleraService] Error cause: {e.__cause__}")

            # El error puede venir como tupla: ("mensaje", {objeto})
            error_str = str(e)
            # Si el error tiene args y es una tupla, usar el primer elemento como mensaje
            if hasattr(e, "args") and e.args and isinstance(e.args[0], tuple):
                error_str = str(e.args[0])
                print(
                    f"[DEBUG TerceroPapeleraService] Error como tupla detectado: {error_str}"
                )

            error_message = f"Error de integridad al eliminar tercero: {error_str}"

            result = {
                "success": False,
                "message": error_message,
                "error": "TER_006",
                "error_type": "IntegrityError",
                "error_details": {
                    "full_error": error_str,
                    "error_code": (
                        getattr(e.__cause__, "pgcode", None)
                        if hasattr(e, "__cause__")
                        else None
                    ),
                },
            }
            print(f"[DEBUG TerceroPapeleraService] Resultado IntegrityError: {result}")
            return result
        except Exception as e:
            # Capturar cualquier otro error con información detallada
            print(
                f"[DEBUG TerceroPapeleraService] Exception genérica capturada: {type(e)}"
            )
            print(f"[DEBUG TerceroPapeleraService] Error completo: {str(e)}")
            print(
                f"[DEBUG TerceroPapeleraService] Error args: {e.args if hasattr(e, 'args') else 'N/A'}"
            )

            error_type = type(e).__name__
            error_message = f"Error al eliminar tercero: {str(e)}"

            # Obtener información adicional del error si está disponible
            error_details = {
                "error_type": error_type,
                "error_message": str(e),
            }

            # Si el error tiene atributos adicionales, incluirlos
            if hasattr(e, "args") and e.args:
                error_details["error_args"] = [str(arg) for arg in e.args[:3]]

            # Incluir información del módulo donde ocurrió el error si está disponible
            if hasattr(e, "__module__"):
                error_details["error_module"] = e.__module__

            result = {
                "success": False,
                "message": error_message,
                "error": "TER_006",
                "error_type": error_type,
                "error_details": error_details,
            }
            print(
                f"[DEBUG TerceroPapeleraService] Resultado Exception genérica: {result}"
            )
            return result

    @classmethod
    def restaurar_tercero(cls, papelera_tercero_id, user=None):
        """
        Restaurar un tercero desde la papelera

        Args:
            papelera_tercero_id (int): ID del registro en papelera
            user: Usuario que realiza la restauración

        Returns:
            dict: Resultado de la operación
        """
        try:
            with transaction.atomic():
                # Obtener el registro de papelera
                papelera_tercero = PapeleraTercero.objects.get(id=papelera_tercero_id)

                # Verificar si ya existe un tercero con esa identificación
                if Tercero.objects.filter(
                    identificacion=papelera_tercero.identificacion
                ).exists():
                    return {
                        "success": False,
                        "message": "Ya existe un tercero con esta identificación",
                        "error": "TER_002",
                    }

                # Crear el tercero restaurado
                tercero_restaurado = Tercero.objects.create(
                    identificacion=papelera_tercero.identificacion,
                    digito_verificacion=papelera_tercero.digito_verificacion,
                    nombre_1=papelera_tercero.nombre_1,
                    nombre_2=papelera_tercero.nombre_2,
                    apellido_1=papelera_tercero.apellido_1,
                    apellido_2=papelera_tercero.apellido_2,
                    tipo_identificacion=papelera_tercero.tipo_identificacion,
                    tipo_tercero=papelera_tercero.tipo_tercero,
                    centro_costo=papelera_tercero.centro_costo,
                    vendedor=papelera_tercero.vendedor,
                    ciudad=papelera_tercero.ciudad,
                    forma_de_pago_predeterminada=papelera_tercero.forma_de_pago_predeterminada,
                    forma_de_pago_proveedor=papelera_tercero.forma_de_pago_proveedor,
                    responsable_de_iva=papelera_tercero.responsable_de_iva,
                    actividad_economica=papelera_tercero.actividad_economica,
                    es_cliente=papelera_tercero.es_cliente,
                    es_proveedor=papelera_tercero.es_proveedor,
                    es_declarante=papelera_tercero.es_declarante,
                    pagina_web=papelera_tercero.pagina_web,
                    naturaleza_juridica=papelera_tercero.naturaleza_juridica,
                    autorretenedor_en_compra=papelera_tercero.autorretenedor_en_compra,
                    agente_retenedor_en_venta=papelera_tercero.agente_retenedor_en_venta,
                    observaciones=papelera_tercero.observaciones,
                    direccion=papelera_tercero.direccion,
                    contacto=papelera_tercero.contacto,
                )

                # Restaurar etiquetas
                if papelera_tercero.etiquetas.exists():
                    tercero_restaurado.etiquetas.set(papelera_tercero.etiquetas.all())

                # Restaurar teléfonos
                for papelera_telefono in PapeleraTerceroTelefono.objects.filter(
                    tercero=papelera_tercero.tercero
                ):
                    TerceroTelefono.objects.create(
                        tercero=tercero_restaurado,
                        telefono=papelera_telefono.telefono,
                        etiqueta=papelera_telefono.etiqueta,
                        es_whatsapp=papelera_telefono.es_whatsapp,
                    )

                # Restaurar emails
                for papelera_email in PapeleraTerceroEmail.objects.filter(
                    tercero=papelera_tercero.tercero
                ):
                    TerceroEmail.objects.create(
                        tercero=tercero_restaurado,
                        email=papelera_email.email,
                        envio_informes=papelera_email.envio_informes,
                        envio_factura_electronica=papelera_email.envio_factura_electronica,
                        notificacion_resolucion=papelera_email.notificacion_resolucion,
                        notificacion_certificado_digital=papelera_email.notificacion_certificado_digital,
                        notificacion_folio=papelera_email.notificacion_folio,
                        notificacion_cartera=papelera_email.notificacion_cartera,
                    )

                # Restaurar direcciones
                for (
                    papelera_direccion
                ) in PapeleraTerceroDireccionDespacho.objects.filter(
                    tercero=papelera_tercero.tercero
                ):
                    TerceroDireccionDespacho.objects.create(
                        tercero=tercero_restaurado,
                        numero_direccion=papelera_direccion.numero_direccion,
                        ciudad=papelera_direccion.ciudad,
                        direccion=papelera_direccion.direccion,
                        telefono=papelera_direccion.telefono,
                    )

                # Restaurar datos adicionales
                for papelera_dato in PapeleraTerceroDato.objects.filter(
                    tercero=papelera_tercero.tercero
                ):
                    TerceroDato.objects.create(
                        tercero=tercero_restaurado,
                        dato=papelera_dato.dato,
                        valor_texto=papelera_dato.valor_texto,
                        valor_numerico=papelera_dato.valor_numerico,
                        valor_booleano=papelera_dato.valor_booleano,
                    )

                # Restaurar responsabilidades DIAN
                for papelera_resp in PapeleraTerceroResponsabilidadDian.objects.filter(
                    tercero=papelera_tercero.tercero
                ):
                    TerceroResponsabilidadDian.objects.create(
                        tercero=tercero_restaurado,
                        responsabilidad=papelera_resp.responsabilidad,
                    )

                # Restaurar tipos de impuesto DIAN
                for papelera_tipo in PapeleraTerceroTipoDeImpuestoDian.objects.filter(
                    tercero=papelera_tercero.tercero
                ):
                    TerceroTipoDeImpuestoDian.objects.create(
                        tercero=tercero_restaurado,
                        tipo_de_impuesto=papelera_tipo.tipo_de_impuesto,
                    )

                # Guardar el ID del tercero original antes de eliminar
                tercero_id_original = papelera_tercero.tercero

                # Eliminar todos los registros de papelera después de restaurar
                # Esto incluye el registro principal y todos los relacionados
                cls._eliminar_registros_papelera(tercero_id_original)

                # Asegurar que el registro principal de papelera también se elimine
                # (por si acaso no se eliminó en el método anterior)
                PapeleraTercero.objects.filter(id=papelera_tercero_id).delete()

                return {
                    "success": True,
                    "message": "Tercero restaurado exitosamente",
                    "tercero_id": tercero_restaurado.id,
                }

        except PapeleraTercero.DoesNotExist:
            return {
                "success": False,
                "message": "El registro de papelera no existe",
                "error": "TER_003",
            }
        except Exception as e:
            return {
                "success": False,
                "message": f"Error al restaurar tercero: {str(e)}",
                "error": "TER_006",
            }

    @classmethod
    def listar_papelera(cls, page=1, page_size=20):
        """
        Listar registros en papelera

        Args:
            page (int): Número de página
            page_size (int): Tamaño de página

        Returns:
            dict: Lista paginada de registros en papelera
        """
        try:
            from django.core.paginator import Paginator

            registros = PapeleraTercero.objects.all().order_by("-deleted_at")
            paginator = Paginator(registros, page_size)
            page_obj = paginator.get_page(page)

            return {
                "success": True,
                "data": {
                    "results": [
                        {
                            "id": registro.id,
                            "tercero_id": registro.tercero,
                            "identificacion": registro.identificacion,
                            "digito_verificacion": registro.digito_verificacion,
                            "nombre_1": registro.nombre_1,
                            "nombre_2": registro.nombre_2,
                            "apellido_1": registro.apellido_1,
                            "apellido_2": registro.apellido_2,
                            "nombre_completo": f"{registro.nombre_1} {registro.apellido_1}".strip(),
                            "deleted_at": registro.deleted_at,
                            "deleted_by": registro.deleted_by,
                        }
                        for registro in page_obj
                    ],
                    "count": paginator.count,
                    "num_pages": paginator.num_pages,
                    "current_page": page_obj.number,
                    "has_next": page_obj.has_next(),
                    "has_previous": page_obj.has_previous(),
                },
            }
        except Exception as e:
            return {
                "success": False,
                "message": f"Error al listar papelera: {str(e)}",
                "error": "TER_006",
            }

    @classmethod
    def obtener_detalle_papelera(cls, papelera_tercero_id):
        """
        Obtener detalle completo de un registro en papelera

        Args:
            papelera_tercero_id (int): ID del registro en papelera

        Returns:
            dict: Detalle del registro en papelera
        """
        try:
            papelera_tercero = PapeleraTercero.objects.get(id=papelera_tercero_id)

            # Obtener relaciones
            telefonos = PapeleraTerceroTelefono.objects.filter(
                tercero=papelera_tercero.tercero
            )
            emails = PapeleraTerceroEmail.objects.filter(
                tercero=papelera_tercero.tercero
            )
            direcciones = PapeleraTerceroDireccionDespacho.objects.filter(
                tercero=papelera_tercero.tercero
            )
            datos = PapeleraTerceroDato.objects.filter(tercero=papelera_tercero.tercero)
            responsabilidades = PapeleraTerceroResponsabilidadDian.objects.filter(
                tercero=papelera_tercero.tercero
            )
            tipos_impuesto = PapeleraTerceroTipoDeImpuestoDian.objects.filter(
                tercero=papelera_tercero.tercero
            )

            return {
                "success": True,
                "data": {
                    "tercero": {
                        "id": papelera_tercero.id,
                        "tercero_id": papelera_tercero.tercero,
                        "identificacion": papelera_tercero.identificacion,
                        "digito_verificacion": papelera_tercero.digito_verificacion,
                        "nombre_1": papelera_tercero.nombre_1,
                        "nombre_2": papelera_tercero.nombre_2,
                        "apellido_1": papelera_tercero.apellido_1,
                        "apellido_2": papelera_tercero.apellido_2,
                        "deleted_at": papelera_tercero.deleted_at,
                        "deleted_by": papelera_tercero.deleted_by,
                    },
                    "telefonos": [
                        {
                            "telefono": t.telefono,
                            "etiqueta": t.etiqueta,
                            "es_whatsapp": t.es_whatsapp,
                        }
                        for t in telefonos
                    ],
                    "emails": [
                        {
                            "email": e.email,
                            "envio_informes": e.envio_informes,
                            "envio_factura_electronica": e.envio_factura_electronica,
                        }
                        for e in emails
                    ],
                    "direcciones": [
                        {
                            "numero_direccion": d.numero_direccion,
                            "direccion": d.direccion,
                            "telefono": d.telefono,
                        }
                        for d in direcciones
                    ],
                    "datos": [
                        {
                            "dato": d.dato,
                            "valor_texto": d.valor_texto,
                            "valor_numerico": d.valor_numerico,
                            "valor_booleano": d.valor_booleano,
                        }
                        for d in datos
                    ],
                    "responsabilidades": [
                        {
                            "responsabilidad": r.responsabilidad,
                            "descripcion": r.descripcion,
                        }
                        for r in responsabilidades
                    ],
                    "tipos_impuesto": [
                        {
                            "tipo_de_impuesto": t.tipo_de_impuesto,
                            "descripcion": t.descripcion,
                        }
                        for t in tipos_impuesto
                    ],
                },
            }
        except PapeleraTercero.DoesNotExist:
            return {
                "success": False,
                "message": "El registro de papelera no existe",
                "error": "TER_003",
            }
        except Exception as e:
            return {
                "success": False,
                "message": f"Error al obtener detalle: {str(e)}",
                "error": "TER_006",
            }

    @classmethod
    def _eliminar_registros_papelera(cls, tercero_id):
        """
        Eliminar todos los registros de papelera para un tercero específico

        Args:
            tercero_id (int): ID del tercero en papelera
        """
        try:
            # Eliminar registros de papelera en orden inverso para evitar problemas de FK
            PapeleraTerceroTipoDeImpuestoDian.objects.filter(
                tercero=tercero_id
            ).delete()
            PapeleraTerceroResponsabilidadDian.objects.filter(
                tercero=tercero_id
            ).delete()
            PapeleraTerceroDato.objects.filter(tercero=tercero_id).delete()
            PapeleraTerceroDireccionDespacho.objects.filter(tercero=tercero_id).delete()
            PapeleraTerceroEmail.objects.filter(tercero=tercero_id).delete()
            PapeleraTerceroTelefono.objects.filter(tercero=tercero_id).delete()
            PapeleraTercero.objects.filter(tercero=tercero_id).delete()

        except Exception as e:
            # Log del error pero no fallar la restauración
            print(f"Error al eliminar registros de papelera: {str(e)}")
