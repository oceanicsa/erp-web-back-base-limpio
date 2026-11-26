"""
Configuración de credenciales AWS para Route53
Este archivo debe ser agregado al .gitignore para no subir credenciales al repositorio
"""

import os
from pathlib import Path

from dotenv import load_dotenv


# Buscar credenciales en diferentes ubicaciones
def get_aws_credentials():
    """
    Obtiene las credenciales AWS en orden de prioridad:
    1. Variables de entorno del sistema
    2. Archivo .env en la raíz del proyecto
    3. Archivo .envs/.local/.postgres (solo para desarrollo)
    """

    # Variables de entorno del sistema (más seguro para producción)
    aws_access_key = os.getenv("AWS_ACCESS_KEY_ID")
    aws_secret_key = os.getenv("AWS_SECRET_ACCESS_KEY")
    aws_region = os.getenv("AWS_REGION", "")
    hosted_zone_id = os.getenv("AWS_HOSTED_ZONE_ID")
    domain_name = os.getenv("DOMAIN_NAME", "")
    default_ip = os.getenv("DEFAULT_IP_DESTINO", "")

    # Si no están en variables de entorno, buscar en archivo .env
    if not aws_access_key or not aws_secret_key:
        env_file = Path(__file__).parent.parent.parent / ".env"
        if env_file.exists():

            load_dotenv(env_file)

            aws_access_key = os.getenv("AWS_ACCESS_KEY_ID") or aws_access_key
            aws_secret_key = os.getenv("AWS_SECRET_ACCESS_KEY") or aws_secret_key
            aws_region = os.getenv("AWS_REGION", aws_region)
            hosted_zone_id = os.getenv("AWS_HOSTED_ZONE_ID") or hosted_zone_id
            domain_name = os.getenv("DOMAIN_NAME", domain_name)
            default_ip = os.getenv("DEFAULT_IP_DESTINO", default_ip)

    return {
        "AWS_ACCESS_KEY_ID": aws_access_key,
        "AWS_SECRET_ACCESS_KEY": aws_secret_key,
        "AWS_REGION": aws_region,
        "AWS_HOSTED_ZONE_ID": hosted_zone_id,
        "DOMAIN_NAME": domain_name,
        "DEFAULT_IP_DESTINO": default_ip,
    }


# Configuración por defecto (solo para desarrollo)
DEFAULT_AWS_CONFIG = {
    "AWS_ACCESS_KEY_ID": "tu_access_key_id_aqui",
    "AWS_SECRET_ACCESS_KEY": "tu_secret_access_key_aqui",
    "AWS_REGION": "us-east-1",
    "AWS_HOSTED_ZONE_ID": "tu_hosted_zone_id_aqui",
    "DOMAIN_NAME": "oceanicunno.com",
    "DEFAULT_IP_DESTINO": "",
}
