Especificaciones de BackEnd: Tipos de Comprobantes
Entidad:

ctp_tipo_comprobante
Campo	Tipo	Ancho	Vr x Defecto	Restricción	Observación
id	Numérico			Llave Primaria	
codigo	Texto	20		único, requerido, índice	
descripcion	Texto	250		único, requerido	
activo	Booleano		TRUE	requerido	
created_at	timestamptz				(Asignado por sistema)
updated_at	timestamptz				(Asignado por sistema)
Codigos de error:

TIPCOMP_001: No tiene permiso
TIPCOMP_002: Tipo de comprobante existente
TIPCOMP_003: Tipo de comprobante no existe
TIPCOMP_004: Dato requerido
TIPCOMP_005: Tipo de comprobante en uso
TIPCOMP_006: Datos no válidos
TIPCOMP_007: Tipo de comprobante inactivo
☁️ URL: api / contabilidad / tipos-comprobantes
➕ Adicionar: POST
Request

{
  "codigo": "requerido. Texto (20 caracteres máximo)",
  "descripcion": "requerido. Texto (250 caracteres máximo)",
  "activo": "requerido. booleano"
}

Response: 201
{
  "message": "Tipo de comprobante registrada exitosamente",
  "data": {
    "id": "número",
    "codigo": "Texto",
    "descripcion": "Texto",
    "activo": "Booleano",
    "created_at": "timestamp",
    "updated_at": "timestamp"
  }
}
Datos Requeridos: (TIPCOMP_004 - Dato requerido)
descripcion
Reglas de negocio
Permiso para adicionar tipos de comprobantes: (TIPCOMP_001 - No tiene permiso).
codigo:
Si no se proporciona código, el sistema lo asigna automáticamente como número de tres digitos (ej 001) basado el último registrado.
Si se proporciona, convertir a mayúscula.
Debe ser único. (TIPCOMP_002 - Tipo de comprobante existente)
Si se da un codigo de longitud mayor, generar excepción: TIPCOMP_006 - Ancho del código mayor al permitido
descripción:
Si se da una descripción de longitud mayor, generar excepción: TIPCOMP_006 - Ancho de la descripción mayor al permitido
Debe ser único. (TIPCOMP_002 - Tipo de comprobante existente)
Al adicionar siempre debe quedar en estado activo.
Procesamiento
Validar datos requeridos.
Validar reglas de negocio.
Asignar código si no se provee.
Crear registro ctp_tipo_comprobante.
Registrar log.
Retornar respuesta.
Pruebas Unitarias
Casos exitosos
Cuando se envían codigo, descripcion y activo válidos, entonces se crea el tipo de comprobante y responde 201 con el mensaje de éxito.

Cuando se envía un codigo en minúsculas, entonces el sistema lo convierte a mayúsculas antes de guardar.

Cuando no se envía codigo y existe un último código registrado 000, entonces el sistema asigna automáticamente el código 001.

Cuando no se envía codigo y existe un último código registrado 009, entonces el sistema asigna automáticamente el código 010.

Cuando se envía activo = false, entonces el registro se guarda en estado activo = true.

Cuando la descripción es válida y única, entonces el registro se crea con created_at y updated_at asignados por el sistema.

Cuando el usuario tiene permiso para adicionar, entonces el proceso continúa normalmente y registra el log de creación.

Validaciones de permisos
Cuando el usuario no tiene permiso para adicionar tipos de comprobantes, entonces se rechaza la operación con TIPCOMP_001.
Validaciones de datos requeridos
Cuando no se envía descripcion, entonces se rechaza la operación con TIPCOMP_004.

Cuando se envía descripcion vacía o solo espacios, entonces se rechaza la operación con TIPCOMP_004.

Validaciones de longitud
Cuando se envía un codigo con más de 20 caracteres, entonces se rechaza la operación con TIPCOMP_006.

Cuando se envía una descripcion con más de 250 caracteres, entonces se rechaza la operación con TIPCOMP_006.

Validaciones de unicidad
Cuando se intenta crear un comprobante con un codigo que ya existe, entonces se rechaza la operación con TIPCOMP_002.

Cuando se intenta crear un comprobante con una descripcion que ya existe, entonces se rechaza la operación con TIPCOMP_002.

Cuando el sistema asigna automáticamente un código y ese código ya existe por concurrencia o inconsistencia, entonces se rechaza la operación con TIPCOMP_002.

Validaciones de formato / normalización
Cuando se envía codigo con espacios al inicio o al final, entonces el sistema los recorta antes de validar y guardar.

Cuando se envía descripcion con espacios al inicio o al final, entonces el sistema los recorta antes de validar y guardar.

Cuando se envía un codigo válido con caracteres permitidos, entonces se almacena exactamente en su versión normalizada.

Casos de persistencia y auditoría
Cuando la creación es exitosa, entonces se inserta el registro en ctp_tipo_comprobante.

Cuando la creación es exitosa, entonces se registra el log de auditoría correspondiente.

Cuando la creación falla por validación, entonces no se guarda ningún registro en base de datos.

Cuando la creación falla por validación, entonces no se registra log de creación.

[ Pruebas unitarias de campos descripcion: (EWO: Manual Técnico Desarrollo) https://docs.google.com/document/d/1NUjtR5AQwWeH5GRGtgRuNq_wQMriv9hZ-bn0BIZFYDA/edit ]
░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░
✏️ Modificar: PUT {id}
Request

{
  "codigo": "requerido. Texto (20 caracteres máximo)",
  "descripcion": "requerido. Texto (250 caracteres máximo)",
  "activo": "opcional. booleano"
}

Response: 200
Idem a response de adicionar.
Datos Requeridos: (TIPCOMP_004 - Dato requerido)
codigo
descripcion
Reglas de negocio
Idem a adicionar
Permiso para modificar tipos de comprobantes: (TIPCOMP_001 - No tiene permiso).
codigo:
Si se modifica, el código debe ser también válido y no debe existir.
Si no se indica activo, debe mantener el valor de esta propiedad.
Procesamiento
Validar datos requeridos.
Validar reglas de negocio.
Modificar registro ctp_tipo_comprobante.
Registrar log.
Retornar respuesta.
Pruebas Unitarias
Casos exitosos
Cuando se envían codigo, descripcion y activo válidos para un registro existente, entonces el tipo de comprobante se modifica exitosamente y responde 200.

Cuando se modifica codigo por un valor válido y único, entonces el sistema guarda el nuevo código correctamente.

Cuando se modifica descripcion por un valor válido y único, entonces el sistema guarda la nueva descripción correctamente.

Cuando se modifica activo con un valor booleano válido, entonces el sistema actualiza el estado del registro.

Cuando no se envía activo, entonces el sistema conserva el valor actual de esa propiedad.

Cuando se envía codigo en minúsculas, entonces el sistema lo normaliza a mayúsculas antes de guardar.

Cuando el usuario tiene permiso para modificar tipos de comprobantes, entonces la operación continúa normalmente.

Cuando la modificación es exitosa, entonces se registra el log de auditoría correspondiente.

Validaciones de permisos
Cuando el usuario no tiene permiso para modificar tipos de comprobantes, entonces se rechaza la operación con TIPCOMP_001.
Validaciones de existencia del registro
Cuando se intenta modificar un id que no existe, entonces se rechaza la operación con TIPCOMP_003.

Cuando se intenta modificar un registro inexistente y además los datos enviados son válidos, entonces se responde con TIPCOMP_003.

Validaciones de datos requeridos
Cuando no se envía codigo, entonces se rechaza la operación con TIPCOMP_004.

Cuando no se envía descripcion, entonces se rechaza la operación con TIPCOMP_004.

Cuando se envía codigo vacío o solo con espacios, entonces se rechaza la operación con TIPCOMP_004.

Cuando se envía descripcion vacía o solo con espacios, entonces se rechaza la operación con TIPCOMP_004.

Validaciones de longitud
Cuando se envía un codigo con más de 20 caracteres, entonces se rechaza la operación con TIPCOMP_006.

Cuando se envía una descripcion con más de 250 caracteres, entonces se rechaza la operación con TIPCOMP_006.

Validaciones de unicidad
Cuando se modifica el codigo por uno que ya existe en otro registro, entonces se rechaza la operación con TIPCOMP_002.

Cuando se modifica la descripcion por una que ya existe en otro registro, entonces se rechaza la operación con TIPCOMP_002.

Cuando se modifica codigo y el valor propuesto coincide con el mismo registro actual, entonces la operación debe permitir la actualización sin error de unicidad.

Cuando se modifica descripcion y el valor propuesto coincide con el mismo registro actual, entonces la operación debe permitir la actualización sin error de unicidad.

Validaciones de formato / normalización
Cuando se envía codigo con espacios al inicio o al final, entonces el sistema los recorta antes de validar y guardar.

Cuando se envía descripcion con espacios al inicio o al final, entonces el sistema los recorta antes de validar y guardar.

Cuando se envía codigo con caracteres no válidos según la validación interna, entonces se rechaza la operación con TIPCOMP_006.

Reglas de negocio adicionales
Cuando se envía activo = false, entonces el sistema actualiza el estado a inactivo.

Cuando se envía activo = true, entonces el sistema actualiza el estado a activo.

Persistencia e integridad
Cuando la modificación es exitosa, entonces el registro ctp_tipo_comprobante queda actualizado en base de datos.

Cuando la modificación falla por validación, entonces no se actualiza el registro en base de datos.

Cuando la modificación falla por validación, entonces no se registra log de modificación.

Cuando la modificación es exitosa, entonces los campos de auditoría del sistema se actualizan conforme corresponda.

░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░
⛔ Eliminar: DELETE {id}
Request

Response: 200
Idem a response de adicionar.
Reglas de negocio
No se puede eliminar el tipo de comprobante si hay registros de movimientos asociados: (TIPCOMP_005 - Tipo de comprobante en uso).
Procesamiento
Validar reglas de negocio.
Eliminar registro ctp_tipo_comprobante.
Registrar log.
Retornar respuesta.
Pruebas Unitarias
Casos exitosos
Cuando se elimina un tipo de comprobante existente que no tiene movimientos asociados, entonces el sistema elimina el registro exitosamente y responde 200.

Cuando el usuario tiene permiso para eliminar tipos de comprobantes, entonces la operación continúa normalmente.

Cuando la eliminación es exitosa, entonces el registro desaparece de la tabla ctp_tipo_comprobante.

Cuando la eliminación es exitosa, entonces el sistema registra el log de auditoría correspondiente.

Cuando la eliminación es exitosa, entonces la respuesta retorna la información del registro eliminado.

Validaciones de permisos
Cuando el usuario no tiene permiso para eliminar tipos de comprobantes, entonces se rechaza la operación con TIPCOMP_001.
Validaciones de existencia
Cuando se intenta eliminar un tipo de comprobante que no existe, entonces se rechaza la operación con TIPCOMP_003.

Cuando se intenta eliminar un registro previamente eliminado, entonces se rechaza la operación con TIPCOMP_003.

Validaciones de integridad / uso
Cuando el tipo de comprobante tiene movimientos asociados, entonces se rechaza la operación con TIPCOMP_005.
Persistencia e integridad
Cuando la eliminación falla por estar el tipo de comprobante en uso, entonces el registro permanece en base de datos sin modificaciones.

Cuando la eliminación falla por validación de permisos, entonces el registro permanece en base de datos sin modificaciones.

Cuando la eliminación falla por validaciones de negocio, entonces no se registra log de eliminación.

░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░
⛔ Eliminar masivamente: POST: / delete-all
Response: 200

{
  "message": "Tipos comprobantes eliminados exitosamente",
  "data": {
    "eliminados": "número",
    "no_eliminados": "número"
  }
}
Reglas de negocio
Idem a eliminar, aplicar individualmente
Pruebas Unitarias
Cuando se elimina masivamente tipos comprobantes, entonces no quedan registrados tipos comprobantes.
Cuando se elimina masivamente tipos comprobantes y una está en uso, entonces elimina todos los tipos comprobantes excepto el que está en uso.
Cuando se elimina masivamente tipos comprobantes y no hay tipos comprobantes, entonces retorna respuesta indicando cero tipos comprobantes eliminados.
Cuando se elimina masivamente tipos comprobantes por usuario que no tiene permiso, entonces genera error TIPCOMP_001.
░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░
📚 Mostrar: GET
Request

Response: 200
{
  "message": "Tipos de comprobantes",
  "data": [
    {
      "id": "número",
      "codigo": "Texto",
      "descripcion": "Texto",
      "activo": "Booleano",
      "created_at": "timestamp",
      "updated_at": "timestamp"
    }
  ]
}
Reglas de negocio
Retornar lista de las tipos de comprobantes.
Pruebas Unitarias
░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░
👓 Ver Tipo Comprobante: GET {id}
Response: 200

{
  "message": "Tipo de comprobante",
  "data": {
    "id": "número",
    "codigo": "Texto",
    "descripcion": "Texto",
    "activo": "Booleano",
    "created_at": "timestamp",
    "updated_at": "timestamp"
  }
}
Reglas de negocio
Si no existe la cuenta contable, retornar error TIPCOMP_003 - Tipo comprobante no existe.
Pruebas Unitarias
░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░
⏬ Exportar: GET
Response: 200
Excel
🖨️ Imprimir: GET
Response: 200
PDF
Registro de Log
Origen: Tipos de Comprobantes
░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░
Especificaciones de BackEnd: Consecutivos Tipos de Comprobantes
Entidad:

ctp_tipo_comprobante_consecutivo
Campo	Tipo	Ancho	Vr x Defecto	Restricción	Observación
id	Numérico			Llave Primaria	
tipo_comprobante_id	F.Key	ctp_tipo_comprobante		requerido, ON DELETE CASCADE, índice	
bodega_id	F.Key	inp_bodega		requerido, ON DELETE RESTRICT	
consecutivo	Numérico	int	0	requerido	Valor 0 o mayor, sin decimales
created_at	timestamptz				(Asignado por sistema)
updated_at	timestamptz				(Asignado por sistema)
Llave única por:

tipo_comprobante_id + bodega_id
☁️ URL: api / contabilidad / consecutivos-tipos-comprobantes
➕ Adicionar: POST
Request

{
  "tipo_comprobante": "requerido. F.Key ctp_tipo_comprobante",
  "bodega": "requerido. F.Key inp_bodega",
  "consecutivo": "requerido. Numérico"
}

Response: 201
{
  "message": "Consecutivo creado exitosamente",
  "data": {
    "id": "número",
    "tipo_comprobante": "F.Key",
    "tipo_comprobante_cod": "Texto",
    "tipo_comprobante_desc": "Texto",
    "bodega": "F.Key",
    "bodega_desc": "Texto",
    "consecutivo": "Numérico",
    "created_at": "timestamp",
    "updated_at": "timestamp"
  }
}
Datos Requeridos (TPCPCON_004):
tipo_comprobante
bodega
consecutivo
Reglas de negocio
Permiso para adicionar consecutivo: (TPCPCON_ - No tiene permiso).
La bodega debe existir (BOD_003 - Bodega no existe).
La bodega debe estar activa (BOD_007 - Bodega inactiva).
El tipo de comprobante debe existir (TIPCOMP_003 - Tipo de comprobante no existe).
El tipo de comprobante debe estar activo (TIPCOMP_007 - Tipo de comprobante inactivo).
El consecutivo debe ser un valor numérico entero, mayor o igual a 0. (TPCPCON_006)
No pueden existir dos registros para el mismo tipo de comprobante y bodega. (TPCPCON_002 - Tipo de comporobante y bodega ya registra Consecutivo)
Procesamiento
Validar datos requeridos.
Validar reglas de negocio.
Crear registro ctp_tipo_comprobante_consecutivo.
Registrar log.
Retornar respuesta
Pruebas Unitarias
Cuando se envían tipo_comprobante, bodega y consecutivo válidos, y no existe un registro previo con esa misma combinación, entonces se crea el consecutivo y se retorna 201 Created.

Cuando no se envía tipo_comprobante, entonces se rechaza la solicitud por dato requerido faltante: TPCPCON_004.

Cuando no se envía bodega, entonces se rechaza la solicitud por dato requerido faltante: TPCPCON_004.

Cuando no se envía consecutivo, entonces se rechaza la solicitud por dato requerido faltante: TPCPCON_004.

Cuando el tipo_comprobante enviado no existe, entonces se rechaza la solicitud con la regla TIPCOMP_003 - Tipo de comprobante no existe.

Cuando el tipo_comprobante enviado existe pero está inactivo, entonces se rechaza la solicitud con la regla TIPCOMP_007 - Tipo de comprobante inactivo.

Cuando la bodega enviada no existe, entonces se rechaza la solicitud con la regla BOD_003 - Bodega no existe.

Cuando la bodega enviada existe pero está inactiva, entonces se rechaza la solicitud con la regla BOD_007 - Bodega inactiva.

Cuando el consecutivo enviado es un número entero igual a 0, entonces se acepta la solicitud y se crea el registro.

Cuando el consecutivo enviado es un número entero mayor a 0, entonces se acepta la solicitud y se crea el registro.

Cuando el consecutivo enviado es un valor negativo, entonces se rechaza la solicitud con la regla TPCPCON_006.

Cuando el consecutivo enviado tiene decimales, entonces se rechaza la solicitud con la regla TPCPCON_006.

Cuando el consecutivo enviado no es numérico, entonces se rechaza la solicitud con la regla TPCPCON_006.

Cuando ya existe un registro para el mismo tipo_comprobante y la misma bodega, entonces se rechaza la solicitud con la regla TPCPCON_002 - Tipo de comprobante y bodega ya registra Consecutivo.

Cuando el registro se crea correctamente, entonces debe registrarse el log de auditoría del evento de adición.

Cuando falla cualquier validación de negocio, entonces no debe crearse ningún registro en ctp_tipo_comprobante_consecutivo.

Cuando falla cualquier validación de negocio, entonces no debe registrarse el log de creación.

░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░
✏️ Modificar: PUT {id}
Request

{
  "consecutivo": "Numérico"
}

Response: 200
Idem a response de adicionar.
Datos Requeridos:
Consecutivo
Reglas de negocio
Permiso para modificar consecutivo: (TPCPCON_001 - No tiene permiso).
El consecutivo debe ser un valor numérico entero, mayor o igual a 0. (TPCPCON_006)
Procesamiento
Validar datos requeridos.
Validar reglas de negocio.
Modificar registro ctp_tipo_comprobante_consecutivo.
Registrar log.
Retornar respuesta.
Pruebas Unitarias
Cuando se envía un id existente y un consecutivo válido, y el usuario tiene permiso, entonces se actualiza el registro y se retorna 200 OK con la respuesta equivalente a la de adicionar.

Cuando no se envía consecutivo, entonces se rechaza la solicitud por dato requerido faltante.

Cuando el usuario no tiene permiso para modificar consecutivo, entonces se rechaza la solicitud con la regla TPCPCON_001 - No tiene permiso.

Cuando el consecutivo enviado es 0, entonces se acepta la modificación y se actualiza el registro.

Cuando el consecutivo enviado es un número entero mayor que 0, entonces se acepta la modificación y se actualiza el registro.

Cuando el consecutivo enviado es un número negativo, entonces se rechaza la solicitud con la regla TPCPCON_006.

Cuando el consecutivo enviado contiene decimales, entonces se rechaza la solicitud con la regla TPCPCON_006.

Cuando el consecutivo enviado no es numérico, entonces se rechaza la solicitud con la regla TPCPCON_006.

Cuando la solicitud es válida, entonces el sistema modifica únicamente el campo consecutivo del registro ctp_tipo_comprobante_consecutivo.

Cuando la solicitud es válida y se realiza la modificación, entonces se registra el log de auditoría del evento de modificación.

Cuando la validación de permisos falla, entonces no se modifica ningún registro.

Cuando la validación de datos del consecutivo falla, entonces no se modifica ningún registro.

Cuando se envía un valor de consecutivo válido distinto al anterior, entonces el sistema debe persistir el nuevo valor correctamente.

Cuando se modifica un consecutivo que no existe, entonces genera error: TPCPCON_003 - Consecutivo no existe.

░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░
⛔ Eliminar: DELETE {id}
Response: 200

Idem a response de adicionar.
Reglas de negocio
Permiso para eliminar consecutivo: (TPCPCON_001 - No tiene permiso).
Procesamiento
Validar reglas de negocio.
Eliminar registro.
Registrar log.
Retornar respuesta.
Pruebas Unitarias
Cuando se modifica un consecutivo que no existe, entonces genera error: TPCPCON_003 - Consecutivo no existe.
Cuando se envía un id existente y el usuario tiene permiso para eliminar, entonces se elimina el registro y se retorna 200 OK.

Cuando el usuario no tiene permiso para eliminar consecutivo, entonces se rechaza la solicitud con la regla TPCPCON_001 - No tiene permiso.

Cuando la eliminación es exitosa, entonces el registro debe desaparecer de ctp_tipo_comprobante_consecutivo.

Cuando la eliminación es exitosa, entonces debe registrarse el log de auditoría del evento de eliminación.

Cuando falla la validación de permisos, entonces no debe eliminarse ningún registro.

Cuando falla la validación de permisos, entonces no debe registrarse log de eliminación.

Cuando se elimina correctamente un consecutivo, entonces no deben afectarse otros registros de consecutivos existentes.

Cuando un usuario autorizado elimina un consecutivo, entonces el sistema debe retornar la información correspondiente al registro eliminado.

Cuando se elimina un consecutivo que no existe, entonces genera error: TPCPCON_003 - Consecutivo no existe.

░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░
⛔ Eliminar masivamente: POST: / delete-all
Response: 200

{
  "message": "Consecutivos eliminadas exitosamente",
  "data": {
    "eliminados": "número",
    "no_eliminados": "número"
  }
}
Reglas de negocio
Idem a eliminar, aplicar individualmente
Procesamiento
Validar reglas de negocio.
Eliminar registros.
Registrar log.
Retornar respuesta.
Pruebas Unitarias
Cuando se elimina masivamente consecutivos, entonces no quedan registrados.
Cuando se elimina masivamente consecutivos por usuario que no tiene permiso, entonces genera error: TPCPCON_001 - No tiene permiso.
░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░
📚 Mostrar: GET
Request


Response: 200
{
  "message": "Consecutivos Tipos de Comprobantes",
  "data": [
    {
      "id": "número",
      "tipo_comprobante": "F.Key",
      "tipo_comprobante_cod": "Texto",
      "tipo_comprobante_desc": "Texto",
      "bodega": "F.Key",
      "bodega_desc": "Texto",
      "consecutivo": "Numérico",
      "created_at": "timestamp",
      "updated_at": "timestamp"
    }
  ]
}
Reglas de negocio
Permiso para ver consecutivo: (TPCPCON_001 - No tiene permiso).
Retornar lista de las consecutivos.
Pruebas Unitarias
░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░
👓 Ver consecutivo: GET {id}
Response: 200

{
  "message": "Consecutivo Tipos de Comprobante",
  "data": {
    "id": "número",
    "tipo_comprobante": "F.Key",
    "tipo_comprobante_cod": "Texto",
    "tipo_comprobante_desc": "Texto",
    "bodega": "F.Key",
    "bodega_desc": "Texto",
    "consecutivo": "Numérico",
    "created_at": "timestamp",
    "updated_at": "timestamp"
  }
}
Reglas de negocio
Permiso para ver consecutivo: (TPCPCON_001 - No tiene permiso).
Pruebas Unitarias
░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░
⏬ Exportar: GET
Response: 200
Excel
🖨️ Imprimir: GET
Response: 200
PDF
Registro de Log
Origen: Consecutivo Tipos de Comprobante
