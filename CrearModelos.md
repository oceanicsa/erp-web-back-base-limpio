1. Modelo
- Para core, crear en ewoa/importer/models/core.py
- Debe tener display_name, str, registrar logs (decorador), reusar Abstracts si aplica (CodigoDescripcion, Activo)
- Si voy a usar frecuentemente FKs, redefino queryset_related
- Incluir este model en el models.init
  ViewSet
- Creo serializador para definir campos disponibles en el API
- Creo serializador de solo lectura (ReadSerializer) para incluir info de FK, si es necesario.
- Creo viewsets para ambos, pendiente revisar permisos
  Urls:
- api_router incluir viewset

Pruebas:

- Crear factory en el factories de la aplicación.
- Crear fixture en conftest.

Front

- Servicio: vinculando cada operación con el back: get, post, getForView, delete, etc...
- Router: configurar listar, crear, ver, adicionar
- Componentes: Creo un componente para cada uno, importando DynamicForm correspondiente: crear, ver, adicionar
- Creo componente para listar
