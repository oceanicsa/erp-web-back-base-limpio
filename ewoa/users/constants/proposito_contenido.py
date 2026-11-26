"""Banco fijo de contenido proposito Oceanic (tips y preguntas reflexivas)."""

TIPS_SEMANALES: dict[int, str] = {
    1: (
        "Responde a un cliente potencial en menos de 1 hora: la probabilidad de cerrar "
        "la venta baja un 80% después de las primeras 24 horas sin respuesta."
    ),
    2: (
        "Ofrece un solo producto o servicio 'estrella' en tu vitrina principal. "
        "Demasiadas opciones paralizan la decisión de compra."
    ),
    3: (
        "Pide 2 referidos a cada cliente satisfecho. Es más barato conseguir clientes "
        "por recomendación que por publicidad paga."
    ),
    4: (
        "Registra el motivo cuando un cliente NO te compra. "
        "Ese dato vale tanto como una venta ganada."
    ),
    5: (
        "Revisa tu margen real, no solo tus ingresos. "
        "Vender mucho no siempre significa ganar más."
    ),
    6: (
        "Automatiza el mensaje de bienvenida a nuevos clientes: "
        "genera confianza desde el primer segundo."
    ),
    7: (
        "Define un horario fijo semanal solo para revisar números. "
        "Lo que no se mide, no mejora."
    ),
    8: (
        "Ofrece un pequeño beneficio (no descuento) por pronto pago. "
        "Protege tu flujo de caja sin devaluar tu marca."
    ),
    9: (
        "Publica el mismo contenido en 2 formatos distintos (texto + imagen). "
        "Cada cliente consume información diferente."
    ),
    10: (
        "Haz seguimiento a los clientes inactivos hace más de 60 días con un mensaje "
        "simple: 'Te extrañamos'."
    ),
    11: (
        "No compitas por precio, compite por experiencia. "
        "Es más fácil de sostener en el tiempo."
    ),
    12: (
        "Guarda las fechas importantes de tus clientes frecuentes "
        "(cumpleaños, aniversario de compra) y salúdalos."
    ),
    13: (
        "Antes de bajar precios, prueba subir el valor percibido: "
        "mejor empaque, mejor atención, mejor tiempo de entrega."
    ),
    14: (
        "Cada semana, elige tu producto con menor rotación "
        "y dale una razón nueva para venderlo."
    ),
    15: (
        "Convierte tus quejas más frecuentes en tu próxima mejora de producto o servicio."
    ),
    16: (
        "Un cliente que paga a tiempo merece un trato preferencial visible. "
        "Refuerza el comportamiento que quieres repetir."
    ),
    17: (
        "Define tu 'no negociable': algo que nunca sacrificarás aunque un cliente insista "
        "(calidad, plazos, ética)."
    ),
    18: (
        "Revisa tus gastos fijos cada trimestre. "
        "Los negocios no quiebran por vender poco, quiebran por gastar de más."
    ),
    19: (
        "Pide feedback justo después de la entrega, cuando la experiencia está fresca "
        "en la memoria del cliente."
    ),
    20: (
        "Celebra tus pequeñas victorias esta semana, aunque no se vean en la caja. "
        "El ánimo también es parte del negocio."
    ),
}

PREGUNTAS_REFLEXIVAS: dict[int, str] = {
    1: "¿Cuál fue la venta de la que te sentiste más orgulloso la semana pasada y por qué?",
    2: "Si esta semana solo pudieras enfocarte en una cosa para crecer tu negocio, ¿cuál sería?",
    3: "¿Qué cliente merece un mensaje de agradecimiento hoy?",
    4: "¿Qué tarea has postergado por semanas y qué pasaría si la haces hoy?",
    5: "¿Cuál fue tu mayor aprendizaje de un error reciente en tu negocio?",
    6: "¿Qué parte de tu operación te quita más tiempo del que debería?",
    7: "¿Si tuvieras que explicarle tu negocio a alguien en 10 segundos, qué dirías?",
    8: "¿Qué producto o servicio deberías dejar de ofrecer porque ya no te representa?",
    9: "¿Cuándo fue la última vez que hablaste directamente con uno de tus clientes más fieles?",
    10: "¿Qué meta pequeña puedes lograr esta semana que te acerque a la grande?",
    11: "¿Qué estás haciendo por costumbre que ya no tiene sentido en tu negocio?",
    12: "¿Cómo describirías el ánimo de tu negocio esta semana en una palabra?",
    13: "¿Qué necesitas delegar para poder enfocarte en lo que solo tú puedes hacer?",
    14: "¿Cuál fue la mejor idea que escuchaste esta semana y aún no has aplicado?",
    15: "¿Qué le dirías a la versión de ti que empezó este negocio?",
    16: "¿Qué número de tu negocio no revisas hace tiempo y deberías mirar hoy?",
    17: "¿Qué cliente difícil de esta semana te enseñó algo valioso?",
    18: "¿Qué hábito nuevo, por pequeño que sea, podrías empezar hoy en tu negocio?",
    19: "¿Estás cobrando a tus clientes lo que realmente vale tu trabajo?",
    20: "¿Qué necesitas soltar esta semana para avanzar más liviano?",
}

TIP_TITULO = "Tip de la semana 💡"
TIP_CIERRE = "Aplícalo esta semana y cuéntanos cómo te fue."

PREGUNTA_TITULO = "Para pensar esta semana 🌱"
PREGUNTA_CAMPO_LABEL = "Escribe tu respuesta (solo tú la puedes ver)"

TODOS_TIP_IDS = list(TIPS_SEMANALES.keys())
TODOS_PREGUNTA_IDS = list(PREGUNTAS_REFLEXIVAS.keys())
