import uuid


def nuevo_token_reserva() -> str:
    return uuid.uuid4().hex
