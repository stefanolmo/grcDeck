"""Configurazione di accesso effettiva (database, con seed iniziale dalle variabili d'ambiente)."""

from __future__ import annotations

from dataclasses import dataclass

from django.conf import settings

from . import crypto
from .models import AuthSettings


@dataclass(frozen=True)
class AuthConfig:
    entra_enabled: bool
    tenant_id: str
    client_id: str
    client_secret: str
    auto_provision: bool
    default_role: str
    local_login_enabled: bool

    @property
    def entra_ready(self) -> bool:
        return bool(self.entra_enabled and self.tenant_id and self.client_id and self.client_secret)


def load_row() -> AuthSettings:
    """La riga unica; al primo accesso viene creata partendo dalle variabili d'ambiente."""
    row = AuthSettings.objects.filter(pk=1).first()
    if row is not None:
        return row
    seeded = AuthSettings(
        pk=1,
        entra_enabled=bool(
            settings.ENTRA_TENANT_ID and settings.ENTRA_CLIENT_ID and settings.ENTRA_CLIENT_SECRET
        ),
        tenant_id=settings.ENTRA_TENANT_ID or "",
        client_id=settings.ENTRA_CLIENT_ID or "",
        client_secret_enc=crypto.encrypt(settings.ENTRA_CLIENT_SECRET or ""),
        auto_provision=settings.ENTRA_AUTO_PROVISION,
        default_role=settings.ENTRA_DEFAULT_ROLE or "viewer",
        local_login_enabled=settings.AUTH_LOCAL_ENABLED,
    )
    seeded.save(force_insert=False)
    return seeded


def get_config() -> AuthConfig:
    row = load_row()
    return AuthConfig(
        entra_enabled=row.entra_enabled,
        tenant_id=row.tenant_id,
        client_id=row.client_id,
        client_secret=crypto.decrypt(row.client_secret_enc),
        auto_provision=row.auto_provision,
        default_role=row.default_role,
        local_login_enabled=row.local_login_enabled,
    )
