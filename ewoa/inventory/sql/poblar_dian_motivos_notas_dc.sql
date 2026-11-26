-- Script SQL para poblar la tabla ttp_dian_motivos_notas_dc con datos maestros
-- Datos maestros de Motivos de Notas Débito/Crédito DIAN Colombia
-- Ejecutar después de las migraciones

-- Insertar datos de motivos de notas débito y crédito DIAN
-- Motivos de Nota de Crédito
insert into ttp_dian_motivos_notas_dc (
   tipo_nota,
   codigo,
   descripcion
)
   select 'C',
          '1',
          'Devolución parcial de los bienes y/o no aceptación parcial del servicio'
    where not exists (
      select 1
        from ttp_dian_motivos_notas_dc
       where tipo_nota = 'C'
         and codigo = '1'
   );

insert into ttp_dian_motivos_notas_dc (
   tipo_nota,
   codigo,
   descripcion
)
   select 'C',
          '2',
          'Anulación de factura electrónica'
    where not exists (
      select 1
        from ttp_dian_motivos_notas_dc
       where tipo_nota = 'C'
         and codigo = '2'
   );

insert into ttp_dian_motivos_notas_dc (
   tipo_nota,
   codigo,
   descripcion
)
   select 'C',
          '3',
          'Rebaja o descuento parcial o total'
    where not exists (
      select 1
        from ttp_dian_motivos_notas_dc
       where tipo_nota = 'C'
         and codigo = '3'
   );

insert into ttp_dian_motivos_notas_dc (
   tipo_nota,
   codigo,
   descripcion
)
   select 'C',
          '4',
          'Ajuste de precio'
    where not exists (
      select 1
        from ttp_dian_motivos_notas_dc
       where tipo_nota = 'C'
         and codigo = '4'
   );

insert into ttp_dian_motivos_notas_dc (
   tipo_nota,
   codigo,
   descripcion
)
   select 'C',
          '5',
          'Descuento comercial por pronto pago'
    where not exists (
      select 1
        from ttp_dian_motivos_notas_dc
       where tipo_nota = 'C'
         and codigo = '5'
   );

insert into ttp_dian_motivos_notas_dc (
   tipo_nota,
   codigo,
   descripcion
)
   select 'C',
          '6',
          'Descuento comercial por volumen de ventas'
    where not exists (
      select 1
        from ttp_dian_motivos_notas_dc
       where tipo_nota = 'C'
         and codigo = '6'
   );

-- Motivos de Nota de Débito
insert into ttp_dian_motivos_notas_dc (
   tipo_nota,
   codigo,
   descripcion
)
   select 'D',
          '1',
          'Intereses'
    where not exists (
      select 1
        from ttp_dian_motivos_notas_dc
       where tipo_nota = 'D'
         and codigo = '1'
   );

insert into ttp_dian_motivos_notas_dc (
   tipo_nota,
   codigo,
   descripcion
)
   select 'D',
          '2',
          'Gastos por cobrar'
    where not exists (
      select 1
        from ttp_dian_motivos_notas_dc
       where tipo_nota = 'D'
         and codigo = '2'
   );

insert into ttp_dian_motivos_notas_dc (
   tipo_nota,
   codigo,
   descripcion
)
   select 'D',
          '3',
          'Cambio del valor'
    where not exists (
      select 1
        from ttp_dian_motivos_notas_dc
       where tipo_nota = 'D'
         and codigo = '3'
   );

insert into ttp_dian_motivos_notas_dc (
   tipo_nota,
   codigo,
   descripcion
)
   select 'D',
          '4',
          'Otros'
    where not exists (
      select 1
        from ttp_dian_motivos_notas_dc
       where tipo_nota = 'D'
         and codigo = '4'
   );