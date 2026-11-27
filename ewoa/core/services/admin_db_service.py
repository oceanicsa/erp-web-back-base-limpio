"""On-prem: sin conexión separada a BD admin."""


class AdminDbService:
    ADMIN_DB_NAME = "default"

    @classmethod
    def _ensure_admin_connection(cls) -> None:
        return