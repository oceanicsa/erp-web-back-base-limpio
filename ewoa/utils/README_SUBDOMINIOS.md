# Servicio de Subdominios - AWS Route53

Este servicio permite crear subdominios automáticamente cuando se crea un nuevo suscriptor en el sistema ERP, usando AWS Route53.

## Configuración

### 1. Variables de Entorno

Asegúrate de tener las siguientes variables en tu archivo `.envs/.local/.postgres`:

```bash
# AWS Route53 Configuration
AWS_ACCESS_KEY_ID=tu_access_key_id_aqui
AWS_SECRET_ACCESS_KEY=tu_secret_access_key_aqui
AWS_REGION=us-east-1
AWS_HOSTED_ZONE_ID=tu_hosted_zone_id_aqui
DOMAIN_NAME=pymesoftware.co
DEFAULT_IP_DESTINO=3.140.167.13
```

### 2. Instalar Dependencias

```bash
pip install boto3
```

### 3. Configurar Settings

Añade las siguientes configuraciones en tu `settings.py`:

```python
# AWS Configuration
AWS_ACCESS_KEY_ID = os.getenv('AWS_ACCESS_KEY_ID')
AWS_SECRET_ACCESS_KEY = os.getenv('AWS_SECRET_ACCESS_KEY')
AWS_REGION = os.getenv('AWS_REGION', 'us-east-1')
AWS_HOSTED_ZONE_ID = os.getenv('AWS_HOSTED_ZONE_ID')
DOMAIN_NAME = os.getenv('DOMAIN_NAME', 'pymesoftware.co')
DEFAULT_IP_DESTINO = os.getenv('DEFAULT_IP_DESTINO', '3.140.167.13')
```

## Funcionamiento Automático

### Integración con Modelo Suscriptor

El sistema está integrado con el modelo `Suscriptor` de Django. Cuando se crea un nuevo suscriptor:

1. **Se asigna automáticamente** el subdominio usando la identificación del suscriptor
2. **Se crea el registro DNS** en AWS Route53 automáticamente
3. **El cliente puede acceder** inmediatamente a su ERP personalizado

### Ejemplo de Flujo

```python
# Crear un nuevo suscriptor
suscriptor = Suscriptor.objects.create(
    identificacion="900123456-7",
    nombre="Empresa ABC",
    email="contacto@empresaabc.com",
    # ... otros campos
)

# Automáticamente se crea:
# - Subdominio: 900123456-7.pymesoftware.co
# - Registro DNS en AWS Route53
# - El cliente puede acceder en: https://900123456-7.pymesoftware.co
```

## Uso Manual del Servicio

### Uso Básico en Python

```python
from ewoa.utils.subdomain_service import SubdomainService

# Inicializar el servicio
service = SubdomainService()

# Crear un subdominio manualmente
resultado = service.crear_subdominio('cliente1')
if resultado['success']:
    print(f"Subdominio creado: {resultado['full_domain']}")
else:
    print(f"Error: {resultado['message']}")

# Listar todos los subdominios
subdominios = service.listar_subdominios()
if subdominios['success']:
    for sub in subdominios['subdominios']:
        print(f"{sub['full_domain']} → {sub['ip_destino']}")

# Obtener información de un subdominio específico
info = service.obtener_subdominio('cliente1')
if info['success']:
    print(f"IP destino: {info['ip_destino']}")

# Actualizar un subdominio
resultado = service.actualizar_subdominio('cliente1', '192.168.1.100')

# Eliminar un subdominio
resultado = service.eliminar_subdominio('cliente1')
```

## Validación de Subdominios

El servicio valida automáticamente los nombres de subdominios:

- ✅ Solo permite letras, números y guiones
- ✅ No puede empezar ni terminar con guión
- ✅ Máximo 63 caracteres
- ✅ No puede estar vacío

## Pruebas

### Prueba del Servicio Básico
```bash
python ewoa/utils/test_subdomain.py
```

### Prueba de Integración con Suscriptor
```bash
python ewoa/utils/test_suscriptor_subdomain.py
```

### Ejemplos Prácticos
```bash
python ewoa/utils/ejemplo_uso_subdominios.py
```

## Estructura de Archivos

```
ewoa/utils/
├── subdomain_service.py           # Servicio principal
├── test_subdomain.py              # Pruebas del servicio
├── test_suscriptor_subdomain.py   # Pruebas de integración
├── ejemplo_uso_subdominios.py     # Ejemplos prácticos
└── README_SUBDOMINIOS.md          # Este archivo
```

## Permisos Requeridos

El usuario de AWS debe tener permisos para:

- `route53:ChangeResourceRecordSets`
- `route53:ListResourceRecordSets`
- `route53:GetChange`

## Ejemplo de Política IAM

```json
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Action": [
                "route53:ChangeResourceRecordSets",
                "route53:ListResourceRecordSets",
                "route53:GetChange"
            ],
            "Resource": [
                "arn:aws:route53:::hostedzone/YOUR_HOSTED_ZONE_ID",
                "arn:aws:route53:::change/*"
            ]
        }
    ]
}
```

## Casos de Uso

### 1. Creación Automática de Suscriptor
```python
# Cuando se crea un suscriptor, automáticamente se crea su subdominio
suscriptor = Suscriptor.objects.create(
    identificacion="12345678",
    nombre="Mi Empresa",
    email="contacto@miempresa.com"
)
# Resultado: 12345678.pymesoftware.co se crea automáticamente
```

### 2. Gestión Manual de Subdominios
```python
# Para casos especiales, puedes gestionar subdominios manualmente
service = SubdomainService()
service.crear_subdominio('empresa-especial')
service.actualizar_subdominio('empresa-especial', '192.168.1.100')
service.eliminar_subdominio('empresa-especial')
```

### 3. Listado de Clientes Activos
```python
# Ver todos los subdominios activos
service = SubdomainService()
subdominios = service.listar_subdominios()
for sub in subdominios['subdominios']:
    print(f"Cliente: {sub['full_domain']} → {sub['ip_destino']}")
```

## Notas Importantes

1. **Propagación DNS**: Los cambios pueden tardar unos minutos en propagarse globalmente.
2. **TTL**: El tiempo de vida por defecto es 300 segundos (5 minutos).
3. **Logs**: Todas las operaciones se registran en los logs de Django.
4. **Manejo de Errores**: Si falla la creación del subdominio, el suscriptor se crea igual pero se registra el error en los logs.

## Solución de Problemas

### Error: "No se pudo importar SubdomainService"
- Verifica que el archivo `subdomain_service.py` existe
- Asegúrate de que boto3 esté instalado

### Error: "Hosted Zone ID no encontrado"
- Verifica que el `AWS_HOSTED_ZONE_ID` sea correcto
- Asegúrate de que el dominio tenga una zona hospedada en Route53

### Error: "Subdominio ya existe"
- El subdominio ya está creado en Route53
- Usa `actualizar_subdominio()` en lugar de `crear_subdominio()`

### Error: "Credenciales de AWS inválidas"
- Verifica que `AWS_ACCESS_KEY_ID` y `AWS_SECRET_ACCESS_KEY` sean correctos
- Asegúrate de que las credenciales tengan permisos para Route53

## Beneficios

- ✅ **Creación automática** de subdominios al crear suscriptores
- ✅ **Sin intervención manual** requerida
- ✅ **Escalabilidad** para múltiples clientes
- ✅ **Integración perfecta** con el modelo Suscriptor
- ✅ **Logs detallados** para auditoría
- ✅ **Manejo robusto de errores** 