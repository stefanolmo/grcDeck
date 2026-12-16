from django.contrib.auth.backends import ModelBackend

from .models import AuthSource, User


class EmailBackend(ModelBackend):
    """Login locale con email (case-insensitive). Solo per utenti con sorgente 'local'."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        email = (username or kwargs.get("email") or "").strip().lower()
        if not email or not password:
            return None
        user = User.objects.filter(email__iexact=email, auth_source=AuthSource.LOCAL).first()
        if user is None:
            User().set_password(password)  # tempo costante: nessun user-enumeration via timing
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
