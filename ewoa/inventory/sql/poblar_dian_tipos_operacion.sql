-- Script SQL para poblar la tabla ttp_dian_tipos_de_operacion con datos maestros
-- Datos maestros de Tipos de Operación DIAN Colombia
-- Ejecutar después de las migraciones

-- Insertar datos de tipos de operación DIAN
insert into ttp_dian_tipos_de_operacion (
   codigo,
   descripcion,
   faclatam_id
)
   select '01',
          'Combustibles',
          13
    where not exists (
      select 1
        from ttp_dian_tipos_de_operacion
       where codigo = '01'
   );

insert into ttp_dian_tipos_de_operacion (
   codigo,
   descripcion,
   faclatam_id
)
   select '02',
          'Emisor es Autorretenedor',
          14
    where not exists (
      select 1
        from ttp_dian_tipos_de_operacion
       where codigo = '02'
   );

insert into ttp_dian_tipos_de_operacion (
   codigo,
   descripcion,
   faclatam_id
)
   select '03',
          'Excluidos y Exentos',
          15
    where not exists (
      select 1
        from ttp_dian_tipos_de_operacion
       where codigo = '03'
   );

insert into ttp_dian_tipos_de_operacion (
   codigo,
   descripcion,
   faclatam_id
)
   select '04',
          'Exportacion',
          16
    where not exists (
      select 1
        from ttp_dian_tipos_de_operacion
       where codigo = '04'
   );

insert into ttp_dian_tipos_de_operacion (
   codigo,
   descripcion,
   faclatam_id
)
   select '05',
          'Generica',
          17
    where not exists (
      select 1
        from ttp_dian_tipos_de_operacion
       where codigo = '05'
   );

insert into ttp_dian_tipos_de_operacion (
   codigo,
   descripcion,
   faclatam_id
)
   select '06',
          'Generica con pago anticipado',
          18
    where not exists (
      select 1
        from ttp_dian_tipos_de_operacion
       where codigo = '06'
   );

insert into ttp_dian_tipos_de_operacion (
   codigo,
   descripcion,
   faclatam_id
)
   select '07',
          'Generica con periodo de facturacion',
          19
    where not exists (
      select 1
        from ttp_dian_tipos_de_operacion
       where codigo = '07'
   );

insert into ttp_dian_tipos_de_operacion (
   codigo,
   descripcion,
   faclatam_id
)
   select '08',
          'Consorcio',
          20
    where not exists (
      select 1
        from ttp_dian_tipos_de_operacion
       where codigo = '08'
   );

insert into ttp_dian_tipos_de_operacion (
   codigo,
   descripcion,
   faclatam_id
)
   select '09',
          'Servicios AIU',
          9
    where not exists (
      select 1
        from ttp_dian_tipos_de_operacion
       where codigo = '09'
   );

insert into ttp_dian_tipos_de_operacion (
   codigo,
   descripcion,
   faclatam_id
)
   select '10',
          'Estandar',
          10
    where not exists (
      select 1
        from ttp_dian_tipos_de_operacion
       where codigo = '10'
   );

insert into ttp_dian_tipos_de_operacion (
   codigo,
   descripcion,
   faclatam_id
)
   select '11',
          'Mandatos bienes',
          11
    where not exists (
      select 1
        from ttp_dian_tipos_de_operacion
       where codigo = '11'
   );

insert into ttp_dian_tipos_de_operacion (
   codigo,
   descripcion,
   faclatam_id
)
   select '12',
          'Transporte',
          21
    where not exists (
      select 1
        from ttp_dian_tipos_de_operacion
       where codigo = '12'
   );