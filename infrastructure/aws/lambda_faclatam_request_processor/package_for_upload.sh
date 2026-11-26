#!/usr/bin/env bash
# Empaqueta lambda_function.py en un ZIP para subir a AWS Lambda.
# Uso: desde este directorio ejecutar: ./package_for_upload.sh
# Luego en AWS: Lambda -> Code -> Upload from -> .zip file -> elegir faclatam_request_processor.zip

set -e
cd "$(dirname "$0")"
zip -q -j faclatam_request_processor.zip lambda_function.py
echo "Creado: $(pwd)/faclatam_request_processor.zip"
echo "Sube este archivo en AWS Lambda: Code -> Upload from -> .zip file"
