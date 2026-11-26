"""Operaciones atómicas sobre la caché compartida."""

from __future__ import annotations

from django.core.cache import cache

_LUA_GETDEL = """
local value = redis.call('GET', KEYS[1])
if value then
    redis.call('DEL', KEYS[1])
end
return value
"""


def cache_pop(clave: str):
    """Lee y borra una clave en una sola operación (GETDEL / Lua en Redis)."""
    try:
        cliente = cache.client.get_client(write=True)
        clave_completa = cache.make_key(clave)
        if hasattr(cliente, "getdel"):
            valor_crudo = cliente.getdel(clave_completa)
        else:
            valor_crudo = cliente.eval(_LUA_GETDEL, 1, clave_completa)
    except Exception:
        valor = cache.get(clave)
        if valor is None:
            return None
        cache.delete(clave)
        return valor

    if valor_crudo is None:
        return None

    return cache.client.decode(valor_crudo)
