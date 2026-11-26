# Inventario i18n (backend)

## Herramientas

- `python scripts/inventory_i18n_gaps.py` — muestra literales ES en Python/PDF sin `_()`.
- `pytest ewoa/common/tests/test_accept_language.py` — idioma desde `Accept-Language`.
- `pytest ewoa/users/tests/test_locale_en.py` — catálogo gettext de errores.

## PDF / email

- Títulos de impresión: `DocumentoImpresionService._titulo_documento_impresion` usa `gettext`.
- Correos: asuntos con `gettext` y `translation.override` cuando se pasa idioma.

## Mantenimiento

Tras añadir cadenas con `_()`:

```bash
django-admin makemessages -l en --ignore=venv
django-admin compilemessages
```

(En Docker: usar el servicio `django` del compose de testing.)
