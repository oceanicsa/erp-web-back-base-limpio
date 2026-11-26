"""
Servicio para gestionar subdominios usando AWS Route53
"""

import logging
from typing import Dict, Optional

import boto3
from django.conf import settings

from .subdomain_utils import validar_nombre_subdominio

logger = logging.getLogger(__name__)


class SubdomainService:
    """
    Servicio para crear y gestionar subdominios en AWS Route53
    """

    def __init__(self):
        """Inicializa el cliente de Route53"""
        try:
            # Validar configuraciones requeridas
            if not getattr(settings, "AWS_ACCESS_KEY_ID", ""):
                raise ValueError("AWS_ACCESS_KEY_ID no está configurado")
            if not getattr(settings, "AWS_SECRET_ACCESS_KEY", ""):
                raise ValueError("AWS_SECRET_ACCESS_KEY no está configurado")
            if not getattr(settings, "AWS_HOSTED_ZONE_ID", ""):
                raise ValueError("AWS_HOSTED_ZONE_ID no está configurado")

            self.client = self.get_route53_client()
            self.hosted_zone_id = settings.AWS_HOSTED_ZONE_ID
            self.domain_name = getattr(
                settings, "DOMAIN_NAME", ""
            )  # env("DOMAIN_NAME")
            self.default_ip = getattr(
                settings, "DEFAULT_IP_DESTINO", ""
            )  # env("DEFAULT_IP_DESTINO")

            # Validar configuraciones opcionales pero importantes
            if not self.domain_name:
                logger.warning("DOMAIN_NAME no está configurado")
            if not self.default_ip:
                logger.warning("DEFAULT_IP_DESTINO no está configurado")

        except Exception as e:
            logger.error(f"Error inicializando SubdomainService: {e}")
            raise

    @staticmethod
    def get_route53_client():
        """
        Obtiene el cliente de Route53 configurado

        Returns:
            Cliente de Route53 configurado
        """
        return boto3.client(
            "route53",
            aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
            aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
            region_name=getattr(settings, "AWS_REGION", ""),  # env("AWS_REGION")
        )

    def crear_subdominio(
        self, subdominio: str, ip_destino: Optional[str] = None, ttl: int = 300
    ) -> Dict:
        """
        Crea un subdominio en AWS Route53

        Args:
            subdominio: Nombre del subdominio (sin el dominio principal)
            ip_destino: IP a la que apuntará el subdominio
            ttl: Tiempo de vida del registro DNS en segundos

        Returns:
            Dict con el resultado de la operación
        """
        if ip_destino is None:
            ip_destino = self.default_ip

        # Validar el subdominio
        if not self._validar_subdominio(subdominio):
            return {
                "success": False,
                "message": "Nombre de subdominio no válido. Solo se permiten letras, números y guiones.",
                "subdominio": subdominio,
            }

        # Verificar si el subdominio ya existe
        if self.subdominio_existe(subdominio):
            return {
                "success": False,
                "message": f"El subdominio {subdominio}.{self.domain_name} ya existe.",
                "subdominio": subdominio,
            }

        try:
            response = self.client.change_resource_record_sets(
                HostedZoneId=self.hosted_zone_id,
                ChangeBatch={
                    "Changes": [
                        {
                            "Action": "CREATE",
                            "ResourceRecordSet": {
                                "Name": f"{subdominio}.{self.domain_name}",
                                "Type": "A",
                                "TTL": ttl,
                                "ResourceRecords": [{"Value": ip_destino}],
                            },
                        }
                    ]
                },
            )

            logger.info(
                f"Subdominio {subdominio}.{self.domain_name} creado exitosamente"
            )

            return {
                "success": True,
                "message": f"Subdominio {subdominio}.{self.domain_name} creado exitosamente",
                "subdominio": subdominio,
                "full_domain": f"{subdominio}.{self.domain_name}",
                "ip_destino": ip_destino,
                "response": response,
            }

        except Exception as e:
            logger.error(f"Error creando subdominio {subdominio}: {e}")
            return {
                "success": False,
                "message": f"Error al crear subdominio: {str(e)}",
                "subdominio": subdominio,
                "error": str(e),
            }

    def actualizar_subdominio(
        self, subdominio: str, ip_destino: str, ttl: int = 300
    ) -> Dict:
        """
        Actualiza la IP de destino de un subdominio existente

        Args:
            subdominio: Nombre del subdominio
            ip_destino: Nueva IP de destino
            ttl: Tiempo de vida del registro DNS

        Returns:
            Dict con el resultado de la operación
        """
        try:
            response = self.client.change_resource_record_sets(
                HostedZoneId=self.hosted_zone_id,
                ChangeBatch={
                    "Changes": [
                        {
                            "Action": "UPSERT",
                            "ResourceRecordSet": {
                                "Name": f"{subdominio}.{self.domain_name}",
                                "Type": "A",
                                "TTL": ttl,
                                "ResourceRecords": [{"Value": ip_destino}],
                            },
                        }
                    ]
                },
            )

            logger.info(
                f"Subdominio {subdominio}.{self.domain_name} actualizado exitosamente"
            )

            return {
                "success": True,
                "message": f"Subdominio {subdominio}.{self.domain_name} actualizado exitosamente",
                "subdominio": subdominio,
                "ip_destino": ip_destino,
                "response": response,
            }

        except Exception as e:
            logger.error(f"Error actualizando subdominio {subdominio}: {e}")
            return {
                "success": False,
                "message": f"Error al actualizar subdominio: {str(e)}",
                "subdominio": subdominio,
                "error": str(e),
            }

    def eliminar_subdominio(self, subdominio: str) -> Dict:
        """
        Elimina un subdominio de AWS Route53

        Args:
            subdominio: Nombre del subdominio a eliminar

        Returns:
            Dict con el resultado de la operación
        """
        try:
            # Usar paginación para encontrar el registro exacto
            paginator = self.client.get_paginator("list_resource_record_sets")
            page_iterator = paginator.paginate(
                HostedZoneId=self.hosted_zone_id,
                StartRecordName=f"{subdominio}.{self.domain_name}",
                StartRecordType="A",
            )

            record = None
            target_name = f"{subdominio}.{self.domain_name}."

            for page in page_iterator:
                for r in page["ResourceRecordSets"]:
                    if r["Name"] == target_name and r["Type"] == "A":
                        record = r
                        break
                if record:
                    break

            if not record:
                return {
                    "success": False,
                    "message": f"El subdominio {subdominio}.{self.domain_name} no existe.",
                    "subdominio": subdominio,
                }

            delete_response = self.client.change_resource_record_sets(
                HostedZoneId=self.hosted_zone_id,
                ChangeBatch={
                    "Changes": [{"Action": "DELETE", "ResourceRecordSet": record}]
                },
            )

            logger.info(
                f"Subdominio {subdominio}.{self.domain_name} eliminado exitosamente"
            )

            return {
                "success": True,
                "message": f"Subdominio {subdominio}.{self.domain_name} eliminado exitosamente",
                "subdominio": subdominio,
                "response": delete_response,
            }

        except Exception as e:
            logger.error(f"Error eliminando subdominio {subdominio}: {e}")
            return {
                "success": False,
                "message": f"Error al eliminar subdominio: {str(e)}",
                "subdominio": subdominio,
                "error": str(e),
            }

    def obtener_subdominio(self, subdominio: str) -> Dict:
        """
        Obtiene información de un subdominio específico

        Args:
            subdominio: Nombre del subdominio

        Returns:
            Dict con la información del subdominio
        """
        try:
            # Usar paginación para encontrar el registro exacto
            paginator = self.client.get_paginator("list_resource_record_sets")
            page_iterator = paginator.paginate(
                HostedZoneId=self.hosted_zone_id,
                StartRecordName=f"{subdominio}.{self.domain_name}",
                StartRecordType="A",
            )

            record = None
            target_name = f"{subdominio}.{self.domain_name}."

            for page in page_iterator:
                for r in page["ResourceRecordSets"]:
                    if r["Name"] == target_name and r["Type"] == "A":
                        record = r
                        break
                if record:
                    break

            if not record:
                return {
                    "success": False,
                    "message": f"El subdominio {subdominio}.{self.domain_name} no existe.",
                    "subdominio": subdominio,
                }

            return {
                "success": True,
                "subdominio": subdominio,
                "full_domain": record["Name"],
                "ip_destino": record["ResourceRecords"][0]["Value"],
                "ttl": record["TTL"],
                "record": record,
            }

        except Exception as e:
            logger.error(f"Error obteniendo subdominio {subdominio}: {e}")
            return {
                "success": False,
                "message": f"Error al obtener subdominio: {str(e)}",
                "subdominio": subdominio,
                "error": str(e),
            }

    def listar_subdominios(self) -> Dict:
        """
        Lista todos los subdominios del dominio principal

        Returns:
            Dict con la lista de subdominios
        """
        try:
            response = self.client.list_resource_record_sets(
                HostedZoneId=self.hosted_zone_id
            )

            subdominios = []
            for record in response["ResourceRecordSets"]:
                if (
                    record["Type"] == "A"
                    and record["Name"].endswith(f".{self.domain_name}.")
                    and record["Name"] != f"{self.domain_name}."
                ):

                    # Extraer solo el nombre del subdominio
                    subdominio = record["Name"].replace(f".{self.domain_name}.", "")
                    subdominios.append(
                        {
                            "subdominio": subdominio,
                            "full_domain": record["Name"].rstrip("."),
                            "ip_destino": record["ResourceRecords"][0]["Value"],
                            "ttl": record["TTL"],
                        }
                    )

            return {
                "success": True,
                "subdominios": subdominios,
                "total": len(subdominios),
            }

        except Exception as e:
            logger.error(f"Error listando subdominios: {e}")
            return {
                "success": False,
                "message": f"Error al listar subdominios: {str(e)}",
                "error": str(e),
            }

    def _validar_subdominio(self, subdominio: str) -> bool:
        """
        Valida que el nombre del subdominio sea válido

        Args:
            subdominio: Nombre del subdominio a validar

        Returns:
            True si es válido, False en caso contrario
        """
        es_valido, _ = validar_nombre_subdominio(subdominio)
        return es_valido

    def subdominio_existe(self, subdominio: str) -> bool:
        """
        Verifica si un subdominio ya existe usando consulta específica

        Args:
            subdominio: Nombre del subdominio

        Returns:
            True si existe, False en caso contrario
        """
        try:
            # Consulta específica usando StartRecordName y StartRecordType
            response = self.client.list_resource_record_sets(
                HostedZoneId=self.hosted_zone_id,
                StartRecordName=f"{subdominio}.{self.domain_name}",
                StartRecordType="A",
                MaxItems="1",
            )

            # Verificar si el primer registro coincide exactamente
            if response["ResourceRecordSets"]:
                record = response["ResourceRecordSets"][0]
                target_name = f"{subdominio}.{self.domain_name}."
                return record["Type"] == "A" and record["Name"] == target_name

            return False

        except Exception as e:
            logger.warning(
                f"Error verificando existencia de subdominio {subdominio}: {e}"
            )
            return False
