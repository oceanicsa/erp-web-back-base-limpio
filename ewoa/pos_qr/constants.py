"""Constantes del módulo pedidos QR."""

# Tabla configuracion (ConfiguracionGeneral), por BD empresa
CONFIG_POS_QR_PEDIDOS_HABILITADOS = "pos_qr_pedidos_habilitados"
# Si True: el pedido QR no llega al Touch hasta confirmación de pago (HU-01).
CONFIG_POS_QR_PAGO_OBLIGATORIO = "pos_qr_pago_obligatorio"

# Ventana máxima del carrito / pedido pendiente de pago (minutos).
QR_CARRITO_EXPIRACION_MINUTOS = 60

# Tras N intentos fallidos Wompi se sugiere pagar en caja (Plan B).
QR_PAGO_MAX_INTENTOS_FALLIDOS = 3
