"""
Servicio para manejar la lógica de operadores crediticios.
"""

from django.db import transaction

from ewoa.common.models.tercero import TerceroOperadorCrediticio


class OperadorCrediticioService:
    """
    Servicio para manejar operadores crediticios.
    """

    @staticmethod
    def validar_operador_predeterminado(tercero_id=None, es_predeterminado=False):
        """Validar si se puede establecer un tercero como operador crediticio
        predeterminado.

        Args:
            tercero_id (int): ID del tercero a validar
            es_predeterminado (bool): Si se quiere establecer como predeterminado

        Returns:
            dict: Resultado de la validación
        """
        if not es_predeterminado:
            return {
                "valid": True,
                "message": "No se requiere validación para operador no predeterminado",
            }

        # Buscar si ya existe un operador crediticio predeterminado
        operador_existente = TerceroOperadorCrediticio.objects.filter(
            es_operador_crediticio_predeterminado=True
        ).first()

        if not operador_existente:
            return {
                "valid": True,
                "message": "Puede establecer este tercero como operador crediticio predeterminado",
            }

        # Si existe un operador predeterminado
        if tercero_id and operador_existente.tercero.id == tercero_id:
            return {
                "valid": True,
                "message": "Este tercero ya es el operador crediticio predeterminado",
            }

        # Hay conflicto - existe otro operador predeterminado
        return {
            "valid": False,
            "message": "Ya existe un operador crediticio predeterminado",
            "operador_existente": {
                "id": operador_existente.tercero.id,
                "nit": operador_existente.tercero.identificacion,
                "nombre": operador_existente.tercero.nombre_persona_o_empresa,
                "descripcion": operador_existente.tercero.descripcion,
                "es_operador_crediticio_predeterminado": True,
            },
            "accion_requerida": "Al confirmar, el operador existente será desmarcado como predeterminado automáticamente",
        }

    @staticmethod
    @transaction.atomic
    def establecer_operador_predeterminado(tercero, es_predeterminado=True):
        """Establecer un tercero como operador crediticio predeterminado.

        Si ya existe otro predeterminado, lo desmarca automáticamente.

        Args:
            tercero: Instancia del modelo Tercero
            es_predeterminado (bool): Si establecer como predeterminado

        Returns:
            dict: Resultado de la operación
        """
        try:
            # Si no se quiere establecer como predeterminado, no hacer nada
            if not es_predeterminado:
                return {
                    "success": True,
                    "message": "No se requiere cambio de operador predeterminado",
                }

            # Buscar y desmarcar el operador predeterminado actual
            operador_actual = TerceroOperadorCrediticio.objects.filter(
                es_operador_crediticio_predeterminado=True
            ).first()

            if operador_actual:
                operador_actual.es_operador_crediticio_predeterminado = False
                operador_actual.save()

            # Obtener o crear el operador crediticio del tercero
            operador_tercero, created = TerceroOperadorCrediticio.objects.get_or_create(
                tercero=tercero,
                defaults={
                    "es_operador_crediticio": True,
                    "es_operador_crediticio_predeterminado": True,
                    "operador_crediticio_asociado_al_tercero": None,
                },
            )

            # Si ya existía, actualizar sus campos
            if not created:
                operador_tercero.es_operador_crediticio = True
                operador_tercero.es_operador_crediticio_predeterminado = True
                operador_tercero.operador_crediticio_asociado_al_tercero = None
                operador_tercero.save()

            return {
                "success": True,
                "message": "Operador crediticio predeterminado establecido correctamente",
                "operador_anterior_desmarcado": (
                    operador_actual.tercero.id if operador_actual else None
                ),
            }

        except Exception as e:
            return {
                "success": False,
                "message": f"Error al establecer operador predeterminado: {str(e)}",
            }

    @staticmethod
    def establecer_operador_asociado(tercero, operador_asociado_id):
        """Establecer un operador crediticio asociado para un tercero.

        Args:
            tercero: Instancia del modelo Tercero
            operador_asociado_id (int): ID del operador crediticio asociado

        Returns:
            dict: Resultado de la operación
        """
        try:
            # Obtener el operador crediticio asociado
            operador_asociado = TerceroOperadorCrediticio.objects.filter(
                tercero_id=operador_asociado_id, es_operador_crediticio=True
            ).first()

            if not operador_asociado:
                return {
                    "success": False,
                    "message": "El operador crediticio asociado no existe o no es válido",
                }

            # Obtener o crear el operador crediticio del tercero
            operador_tercero, created = TerceroOperadorCrediticio.objects.get_or_create(
                tercero=tercero,
                defaults={
                    "es_operador_crediticio": False,
                    "es_operador_crediticio_predeterminado": False,
                    "operador_crediticio_asociado_al_tercero": operador_asociado.tercero,
                },
            )

            # Si ya existía, actualizar sus campos
            if not created:
                operador_tercero.es_operador_crediticio = False
                operador_tercero.es_operador_crediticio_predeterminado = False
                operador_tercero.operador_crediticio_asociado_al_tercero = (
                    operador_asociado.tercero
                )
                operador_tercero.save()

            return {
                "success": True,
                "message": "Operador crediticio asociado establecido correctamente",
                "operador_asociado": {
                    "id": operador_asociado.tercero.id,
                    "nit": operador_asociado.tercero.identificacion,
                    "nombre": operador_asociado.tercero.nombre_persona_o_empresa,
                },
            }

        except Exception as e:
            return {
                "success": False,
                "message": f"Error al establecer operador asociado: {str(e)}",
            }

    @staticmethod
    def limpiar_operador_crediticio(tercero):
        """Limpiar la configuración de operador crediticio de un tercero.

        Args:
            tercero: Instancia del modelo Tercero

        Returns:
            dict: Resultado de la operación
        """
        try:
            # Eliminar el registro de operador crediticio si existe
            operador_tercero = TerceroOperadorCrediticio.objects.filter(
                tercero=tercero
            ).first()

            if operador_tercero:
                operador_tercero.delete()

            return {
                "success": True,
                "message": "Configuración de operador crediticio eliminada correctamente",
            }

        except Exception as e:
            return {
                "success": False,
                "message": f"Error al limpiar operador crediticio: {str(e)}",
            }

    @staticmethod
    @transaction.atomic
    def actualizar_predeterminado_por_tercero_id(
        tercero_id: int, es_predeterminado: bool
    ):
        """Actualiza el estado predeterminado de un operador crediticio.

        Regla: solo puede existir un operador crediticio predeterminado en True.
        """
        try:
            operador = (
                TerceroOperadorCrediticio.objects.select_related("tercero")
                .filter(tercero_id=tercero_id, es_operador_crediticio=True)
                .first()
            )
            if not operador:
                return {
                    "success": False,
                    "message": "El tercero no existe o no está registrado como operador crediticio",
                }

            if es_predeterminado:
                # Desmarcar cualquier otro predeterminado antes de marcar el actual.
                TerceroOperadorCrediticio.objects.filter(
                    es_operador_crediticio=True,
                    es_operador_crediticio_predeterminado=True,
                ).exclude(tercero_id=tercero_id).update(
                    es_operador_crediticio_predeterminado=False
                )
                operador.es_operador_crediticio_predeterminado = True
                operador.save(update_fields=["es_operador_crediticio_predeterminado"])
            else:
                operador.es_operador_crediticio_predeterminado = False
                operador.save(update_fields=["es_operador_crediticio_predeterminado"])

            return {
                "success": True,
                "message": "Estado de operador predeterminado actualizado correctamente",
                "tercero_id": tercero_id,
                "es_operador_crediticio_predeterminado": bool(
                    operador.es_operador_crediticio_predeterminado
                ),
            }
        except Exception as e:
            return {
                "success": False,
                "message": f"Error al actualizar operador predeterminado: {str(e)}",
            }

    @staticmethod
    @transaction.atomic
    def marcar_tercero_como_operador(tercero) -> dict:
        """
        Marca un tercero existente como operador crediticio (idempotente).
        """
        op, _created = TerceroOperadorCrediticio.objects.get_or_create(
            tercero=tercero,
            defaults={
                "es_operador_crediticio": True,
                "es_operador_crediticio_predeterminado": False,
                "operador_crediticio_asociado_al_tercero": None,
            },
        )
        cambios = []
        if not op.es_operador_crediticio:
            op.es_operador_crediticio = True
            cambios.append("es_operador_crediticio")
        if op.operador_crediticio_asociado_al_tercero_id is not None:
            op.operador_crediticio_asociado_al_tercero = None
            cambios.append("operador_crediticio_asociado_al_tercero")
        if cambios:
            op.save(update_fields=cambios + ["updated_at"])

        return {
            "success": True,
            "message": "Operador crediticio registrado correctamente",
            "tercero_id": tercero.id,
            "reutilizado_tercero": True,
        }
