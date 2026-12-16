"""Login Microsoft Entra ID (OIDC, authorization code flow con PKCE).

L'app è single-tenant: l'issuer è quello del tenant configurato e il claim ``tid``
viene verificato. Gli utenti vengono abbinati per ``oid`` (stabile) e, al primo
accesso, per email; con ``GRC_ENTRA_AUTO_PROVISION`` quelli sconosciuti vengono creati.
"""

from __future__ import annotations

import requests
from authlib.integrations.django_client import OAuth
from django.conf import settings
from django.db import transaction

from apps.core.exceptions import ApiError

from .authconfig import AuthConfig, get_config
from .models import AccessRole, AuthSource, Role, User

_clients: dict[tuple, object] = {}
AUTHORITY = "https://login.microsoftonline.com"


def _build(cfg: AuthConfig):
    oauth = OAuth()
    oauth.register(
        name="entra",
        client_id=cfg.client_id,
        client_secret=cfg.client_secret,
        server_metadata_url=f"{AUTHORITY}/{cfg.tenant_id}/v2.0/.well-known/openid-configuration",
        client_kwargs={"scope": "openid profile email", "code_challenge_method": "S256"},
    )
    return oauth.entra


def client():
    """Client OIDC per la configurazione corrente (ricostruito se l'admin la modifica)."""
    cfg = get_config()
    if not cfg.entra_ready:
        raise ApiError("entra_disabled", 404)
    key = (cfg.tenant_id, cfg.client_id, cfg.client_secret)
    if key not in _clients:
        _clients.clear()
        _clients[key] = _build(cfg)
    return _clients[key]


def redirect_uri() -> str:
    return f"{settings.PUBLIC_URL}/api/auth/entra/callback"


def verify_app(tenant_id: str, client_id: str, client_secret: str) -> None:
    """Prova reale delle credenziali: client-credentials grant contro Entra (nessun utente coinvolto).

    Un token valido dimostra che tenant, client ID e secret esistono e combaciano. Il token non viene
    usato né salvato. Solleva ApiError con un codice che dice cosa non va.
    """
    try:
        r = requests.post(
            f"{AUTHORITY}/{tenant_id}/oauth2/v2.0/token",
            data={
                "grant_type": "client_credentials",
                "client_id": client_id,
                "client_secret": client_secret,
                "scope": "https://graph.microsoft.com/.default",
            },
            timeout=10,
        )
    except requests.RequestException as exc:
        raise ApiError("entra_unreachable", 502) from exc
    if r.status_code == 200:
        return
    try:
        body = r.json()
    except ValueError:
        body = {}
    desc = str(body.get("error_description", ""))
    if "AADSTS90002" in desc or "AADSTS900023" in desc or "AADSTS50034" in desc:
        raise ApiError("entra_tenant_not_found", 400)
    if "AADSTS700016" in desc:
        raise ApiError("entra_app_not_found", 400)
    if "AADSTS7000215" in desc or "AADSTS7000222" in desc or body.get("error") == "invalid_client":
        raise ApiError("entra_invalid_secret", 400)
    raise ApiError("entra_verify_failed", 400, detail=desc.split("\r\n")[0][:200])


def resolve_user(claims: dict) -> User:
    """Trova (o crea) l'utente locale per i claim ricevuti da Entra. Solleva ApiError se negato."""
    cfg = get_config()
    if claims.get("tid") and claims["tid"] != cfg.tenant_id:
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
            if not cfg.auto_provision:
                raise ApiError("entra_user_not_provisioned", 403)
            role = cfg.default_role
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
