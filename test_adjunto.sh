#!/bin/bash

# Script de prueba para adjuntar archivos a documentos
# Uso: ./test_adjunto.sh <BASE_URL> <TOKEN> <DOCUMENTO_ID> <ARCHIVO>

BASE_URL="${1:-http://localhost:8000}"
TOKEN="${2}"
DOCUMENTO_ID="${3}"
ARCHIVO="${4}"

if [ -z "$TOKEN" ] || [ -z "$DOCUMENTO_ID" ] || [ -z "$ARCHIVO" ]; then
    echo "Uso: $0 <BASE_URL> <TOKEN> <DOCUMENTO_ID> <ARCHIVO>"
    echo ""
    echo "Ejemplo:"
    echo "  $0 http://localhost:8000 'tu-token-aqui' 123 /ruta/al/archivo.pdf"
    exit 1
fi

if [ ! -f "$ARCHIVO" ]; then
    echo "Error: El archivo $ARCHIVO no existe"
    exit 1
fi

echo "Probando adjuntar archivo..."
echo "URL: ${BASE_URL}/api/inventario/documentos-inv/adjunto"
echo "Documento ID: $DOCUMENTO_ID"
echo "Archivo: $ARCHIVO"
echo ""

curl -X POST \
  "${BASE_URL}/api/inventario/documentos-inv/adjunto" \
  -H "Authorization: Token ${TOKEN}" \
  -H "Content-Type: multipart/form-data" \
  -F "documento=${DOCUMENTO_ID}" \
  -F "observaciones=Archivo de prueba" \
  -F "archivo=@${ARCHIVO}" \
  -v

echo ""
echo "Prueba completada"
