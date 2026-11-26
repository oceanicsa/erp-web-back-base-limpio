#!/bin/bash

# Script para probar el sistema de colas Faclatam
# Uso: ./test_faclatam.sh

BASE_URL="http://localhost:8000"
API_BASE="${BASE_URL}/api"

# Colores para output
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}  PRUEBA SISTEMA FACLATAM COLAS SQS${NC}"
echo -e "${BLUE}========================================${NC}"
echo ""

# Paso 1: Login (necesitas ajustar usuario y contraseña)
echo -e "${YELLOW}Paso 1: Haciendo login...${NC}"
echo "Por favor, ajusta USERNAME y PASSWORD en el script"
echo ""

# Descomenta y ajusta estas líneas con tus credenciales:
# LOGIN_RESPONSE=$(curl -s -X POST "${API_BASE}/auth/login/" \
#   -H "Content-Type: application/json" \
#   -d '{
#     "username": "tu_usuario",
#     "password": "tu_contraseña"
#   }')
# 
# TOKEN=$(echo $LOGIN_RESPONSE | grep -o '"token":"[^"]*' | cut -d'"' -f4)
# 
# if [ -z "$TOKEN" ]; then
#   echo -e "${RED}Error: No se pudo obtener el token. Verifica las credenciales.${NC}"
#   exit 1
# fi
# 
# echo -e "${GREEN}✓ Token obtenido${NC}"
# echo ""

# O usa un token directamente si ya lo tienes:
echo -e "${YELLOW}Ingresa tu token de autenticación (o presiona Enter para usar 'test-token'):${NC}"
read -r TOKEN
TOKEN=${TOKEN:-test-token}

echo ""
echo -e "${BLUE}========================================${NC}"
echo -e "${YELLOW}Paso 2: Enviando petición a Faclatam...${NC}"
echo -e "${BLUE}========================================${NC}"
echo ""

# Paso 2: Enviar petición
ENVIAR_RESPONSE=$(curl -s -X POST "${API_BASE}/inventario/faclatam/enviar/" \
  -H "Content-Type: application/json" \
  -H "Authorization: Token ${TOKEN}" \
  -d '{
    "documento_id": 25,
    "payload": {
      "test": "data",
      "numero": 123,
      "mensaje": "Prueba de colas SQS"
    }
  }')

echo "Respuesta del servidor:"
echo "$ENVIAR_RESPONSE" | python3 -m json.tool 2>/dev/null || echo "$ENVIAR_RESPONSE"
echo ""

# Extraer ID de la petición
PETICION_ID=$(echo "$ENVIAR_RESPONSE" | grep -o '"id":[0-9]*' | cut -d':' -f2)

if [ -z "$PETICION_ID" ]; then
  echo -e "${RED}Error: No se pudo obtener el ID de la petición${NC}"
  echo "Verifica que el servidor esté corriendo y que el token sea válido"
  exit 1
fi

echo -e "${GREEN}✓ Petición creada con ID: ${PETICION_ID}${NC}"
echo ""

# Paso 3: Consultar estado inicial
echo -e "${BLUE}========================================${NC}"
echo -e "${YELLOW}Paso 3: Consultando estado inicial...${NC}"
echo -e "${BLUE}========================================${NC}"
echo ""

sleep 2

ESTADO_RESPONSE=$(curl -s -X GET "${API_BASE}/inventario/faclatam/${PETICION_ID}/estado/" \
  -H "Authorization: Token ${TOKEN}")

echo "Estado actual:"
echo "$ESTADO_RESPONSE" | python3 -m json.tool 2>/dev/null || echo "$ESTADO_RESPONSE"
echo ""

# Paso 4: Instrucciones para el worker
echo -e "${BLUE}========================================${NC}"
echo -e "${YELLOW}Paso 4: Procesar mensajes${NC}"
echo -e "${BLUE}========================================${NC}"
echo ""
echo -e "Ahora ejecuta el worker en otra terminal:"
echo -e "${GREEN}python manage.py process_faclatam_sqs${NC}"
echo ""
echo "El worker procesará el mensaje de SQS y actualizará el estado."
echo ""
echo -e "Para consultar el estado nuevamente, ejecuta:"
echo -e "${GREEN}curl -X GET \"${API_BASE}/inventario/faclatam/${PETICION_ID}/estado/\" \\"
echo -e "  -H \"Authorization: Token ${TOKEN}\"${NC}"
echo ""

# Paso 5: Verificar en SQS (opcional)
echo -e "${BLUE}========================================${NC}"
echo -e "${YELLOW}Paso 5: Verificar en AWS SQS${NC}"
echo -e "${BLUE}========================================${NC}"
echo ""
echo "Puedes verificar en la consola de AWS que el mensaje llegó a la cola:"
echo "https://us-east-2.console.aws.amazon.com/sqs/v2/home?region=us-east-2#/queues"
echo ""
echo "O desde la terminal:"
echo -e "${GREEN}aws sqs get-queue-attributes \\"
echo -e "  --queue-url https://sqs.us-east-2.amazonaws.com/420469969498/faclatam-request-queue \\"
echo -e "  --attribute-names ApproximateNumberOfMessages \\"
echo -e "  --region us-east-2${NC}"
echo ""

echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}  PRUEBA COMPLETADA${NC}"
echo -e "${GREEN}========================================${NC}"

