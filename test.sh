#!/bin/bash
# Script corto para ejecutar todas las pruebas
echo "🧪 Ejecutando todas las pruebas unitarias..."
docker exec -it erp_web_django python manage.py test --verbosity=2 --settings=config.settings.test
