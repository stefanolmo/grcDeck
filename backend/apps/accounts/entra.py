"""Login Microsoft Entra ID (OIDC, authorization code flow con PKCE).

L'app è single-tenant: l'issuer è quello del tenant configurato e il claim ``tid``
viene verificato. Gli utenti vengono abbinati per ``oid`` (stabile) e, al primo
accesso, per email; con ``GRC_ENTRA_AUTO_PROVISION`` quelli sconosciuti vengono creati.
"""

from __future__ import annotations

from functools import lru_cache

from authlib.integrations.django_client import OAuth
from django.conf import settings
from django.db import transaction

from apps.core.exceptions import ApiError

from .models import AccessRole, AuthSource, Role, User


@lru_cache(maxsize=1)
def _oauth() -> OAuth:
    oauth = OAuth()
    oauth.register(
        name="entra",
        client_id=settings.ENTRA_CLIENT_ID,
        client_secret=settings.ENTRA_CLIENT_SECRET,
        server_metadata_url=(
            f"https://login.microsoftonline.com/{settings.ENTRA_TENANT_ID}"
            "/v2.0/.well-known/openid-configuration"
        ),
        client_kwargs={"scope": "openid profile email", "code_challenge_method": "S256"},
    )
    return oauth


def client():
    if not settings.ENTRA_ENABLED:
        raise ApiError("entra_disabled", 404)
    return _oauth().entra


def redirect_uri() -> str:
    return f"{settings.PUBLIC_URL}/api/auth/entra/callback"


def resolve_user(claims: dict) -> User:
    """Trova (o crea) l'utente locale per i claim ricevuti da Entra. Solleva ApiError se negato."""
    if claims.get("tid") and claims["tid"] != settings.ENTRA_TENANT_ID:
        raise ApiError("entra_wrong_tenant", 403)
    oid = claims.get("oid") or claims.get("sub")
    email = (claims.get("email") or claims.get("preferred_username") or "").strip().lower()
    if not oid or not email:
        raise ApiError("entra_missing_claims", 400)

    with transaction.atomic():
        user = User.objects.select_for_update().filter(entra_oid=oid).first()
        if user is None:
            user = User.objects.select_for_update().filter(email__iexact=email).first()
            if user is not None:
                if user.entra_oid and user.entra_oid != oid:
                    raise ApiError("entra_identity_conflict", 403)
                user.entra_oid, user.auth_source = oid, AuthSource.ENTRA
                user.set_unusable_password()
        if user is None:
            if not settings.ENTRA_AUTO_PROVISION:
                raise ApiError("entra_user_not_provisioned", 403)
            role = settings.ENTRA_DEFAULT_ROLE
            user = User(
                email=email,
                entra_oid=oid,
                auth_source=AuthSource.ENTRA,
                role=role if AccessRole.objects.filter(key=role).exists() else Role.VIEWER,
            )
            user.set_unusable_password()
        # nome da Entra solo se non già impostato in app
        if not user.first_name and claims.get("given_name"):
            user.first_name = claims["given_name"]
        if not user.last_name and claims.get("family_name"):
            user.last_name = claims["family_name"]
        if not user.first_name and not user.last_name and claims.get("name"):
            user.first_name = claims["name"]
        user.save()
    if not user.is_active:
        raise ApiError("account_disabled", 403)
    return user
