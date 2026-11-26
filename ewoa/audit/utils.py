from .models import LogEntry


def get_ip_address_from_request(request):
    ip_x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if ip_x_forwarded_for:
        return ip_x_forwarded_for.split(",")[0]
    return request.META.get("REMOTE_ADDR")


def create_log_manual(request, action_description, **kwargs):
    user = request.user
    additional_data = dict(kwargs.get("additional_data") or {})

    # Guardar username/email en additional_data sin prefijo de empresa para auditoría
    if user and user.is_authenticated:
        if "username" in additional_data and getattr(
            user, "username_sin_prefijo", None
        ):
            additional_data["username"] = user.username_sin_prefijo
        if "email" in additional_data and getattr(user, "email_sin_prefijo", None):
            additional_data["email"] = user.email_sin_prefijo

    actor = None
    if user and user.is_authenticated:
        actor = user

    LogEntry.objects.create(
        action=LogEntry.ACTIONS.custom,
        changes=action_description,
        actor=actor,
        remote_addr=None,
        additional_data=additional_data,
    )
