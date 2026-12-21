"""Connettore GLPI (§10.2): GRaCe interroga GLPI (pull), API v2 «High-level» con OAuth client credentials.

⚠ I nomi di endpoint e campi vanno verificati sulla documentazione auto-generata dell'istanza (`/api.php/doc`): per questo la
mappatura è configurabile da Amministrazione (``GlpiSettings.mapping``) e i valori di ``DEFAULT_MAPPING`` sono solo di partenza.
Nessun campo «di GRaCe» viene mai sovrascritto; titolo, descrizione, stato, categoria, richiedente, chiusura e date (salvo quelle
ritoccate a mano) sì, a ogni sincronizzazione.
"""

from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from typing import Any

from django.utils import timezone

from apps.accounts import crypto
from apps.core.exceptions import ApiError

from .models import GlpiSettings

DEFAULT_MAPPING: dict[str, Any] = {
    "token_path": "/api.php/token",
    "list_path": "/api.php/v2.0/Assistance/Ticket",
    "date_filter_field": "date_mod",
    "page_size": 100,
    "max_pages": 20,
    # percorsi (con punti) nel JSON di ogni ticket
    "id": "id",
    "title": "name",
    "description": "content",
    "status": "status.name",
    "category": "category.name",
    "requester": "team.0.display_name",
    "occurred_at": "date_creation",
    "detected_at": "date_creation",
    "closed_at": "date_solve",
    "modified_at": "date_mod",
    "url": "",  # vuoto = {base}/front/ticket.form.php?id={id}
}


def mapping(cfg: GlpiSettings) -> dict[str, Any]:
    return {**DEFAULT_MAPPING, **(cfg.mapping or {})}


def pick(obj: Any, path: str) -> Any:
    """Valore a un percorso con punti (``status.name``, ``team.0.display_name``); None se manca."""
    cur = obj
    for part in (path or "").split("."):
        if part == "":
            return None
        if isinstance(cur, list):
            try:
                cur = cur[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
        if cur is None:
            return None
    return cur


def parse_dt(v: Any) -> datetime | None:
    if not v:
        return None
    try:
        dt = datetime.fromisoformat(str(v).strip().replace("Z", "+00:00").replace(" ", "T", 1))
    except ValueError:
        return None
    return timezone.make_aware(dt) if timezone.is_naive(dt) else dt


def normalize(raw: dict, cfg: GlpiSettings) -> dict:
    """Ticket GLPI → dizionario di campi di GRaCe (stringhe e datetime), secondo la mappatura."""
    m = mapping(cfg)
    gid = pick(raw, m["id"])
    if gid is None or str(gid) == "":
        raise ValueError("ticket senza identificativo")
    url = m.get("url") or f"{cfg.base_url.rstrip('/')}/front/ticket.form.php?id={{id}}"
    return {
        "glpi_id": str(gid),
        "name": str(pick(raw, m["title"]) or f"Ticket GLPI {gid}")[:255],
        "description": str(pick(raw, m["description"]) or ""),
        "glpi_status": str(pick(raw, m["status"]) or "")[:120],
        "glpi_category": str(pick(raw, m["category"]) or "")[:200],
        "glpi_requester": str(pick(raw, m["requester"]) or "")[:200],
        "glpi_url": url.replace("{id}", str(gid))[:500],
        "occurred_at": parse_dt(pick(raw, m["occurred_at"])),
        "detected_at": parse_dt(pick(raw, m["detected_at"])),
        "closed_at": parse_dt(pick(raw, m["closed_at"])),
        "modified_at": parse_dt(pick(raw, m["modified_at"])),
    }


class GlpiError(Exception):
    def __init__(self, code: str, detail: str = ""):
        self.code, self.detail = code, detail
        super().__init__(f"{code}: {detail}")


class GlpiClient:
    """Client HTTP minimale (urllib): token OAuth, poi elenco dei ticket a pagine."""

    def __init__(self, cfg: GlpiSettings):
        self.cfg = cfg
        self.m = mapping(cfg)
        self._token: str | None = None
        self._ctx = ssl.create_default_context()
        if not cfg.verify_certificate:
            self._ctx.check_hostname = False
            self._ctx.verify_mode = ssl.CERT_NONE

    def _call(self, req: urllib.request.Request) -> tuple[Any, dict]:
        try:
            with urllib.request.urlopen(req, timeout=30, context=self._ctx) as r:  # noqa: S310 — URL scelto dall'amministratore
                body = r.read(20_000_000)
                return (json.loads(body) if body else None), dict(r.headers)
        except urllib.error.HTTPError as exc:
            raise GlpiError(f"http_{exc.code}", exc.read(300).decode("utf-8", "replace")) from exc
        except (urllib.error.URLError, TimeoutError, ssl.SSLError, OSError) as exc:
            raise GlpiError("connection_failed", f"{type(exc).__name__}: {exc}"[:300]) from exc
        except ValueError as exc:
            raise GlpiError("invalid_response", str(exc)[:200]) from exc

    def token(self) -> str:
        if self._token:
            return self._token
        data = urllib.parse.urlencode(
            {
                "grant_type": "password",
                "client_id": crypto.decrypt(self.cfg.client_id_enc),
                "client_secret": crypto.decrypt(self.cfg.client_secret_enc),
                "username": crypto.decrypt(self.cfg.username_enc),
                "password": crypto.decrypt(self.cfg.password_enc),
                "scope": self.cfg.scope,
            }
        ).encode()
        req = urllib.request.Request(  # noqa: S310
            self.cfg.base_url.rstrip("/") + self.m["token_path"],
            data=data,
            method="POST",
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            },
        )
        body, _ = self._call(req)
        tok = (body or {}).get("access_token") if isinstance(body, dict) else None
        if not tok:
            raise GlpiError("no_token", "la risposta non contiene access_token")
        self._token = tok
        return tok

    def list_tickets(self, since: datetime | None, limit: int | None = None):
        """Generatore di ticket (dict grezzi), dal meno al più recente modificato dopo ``since``."""
        size, pages = int(self.m["page_size"]), int(self.m["max_pages"])
        flt = [f"({self.cfg.filter})"] if self.cfg.filter.strip() else []
        if since is not None:
            flt.append(
                f"{self.m['date_filter_field']}=ge={since.astimezone(UTC).strftime('%Y-%m-%dT%H:%M:%S')}"
            )
        got = 0
        for page in range(pages):
            q = {"start": page * size, "limit": size, "sort": f"{self.m['date_filter_field']}:asc"}
            if flt:
                q["filter"] = ";".join(flt)
            req = urllib.request.Request(  # noqa: S310
                self.cfg.base_url.rstrip("/")
                + self.m["list_path"]
                + "?"
                + urllib.parse.urlencode(q),
                headers={"Authorization": f"Bearer {self.token()}", "Accept": "application/json"},
            )
            body, _ = self._call(req)
            rows = (
                body
                if isinstance(body, list)
                else (body or {}).get("data")
                if isinstance(body, dict)
                else None
            )
            if rows is None:
                raise GlpiError("invalid_response", "elenco dei ticket non riconosciuto")
            for r in rows:
                yield r
                got += 1
                if limit and got >= limit:
                    return
            if len(rows) < size:
                return


def get_client(cfg: GlpiSettings) -> GlpiClient:
    """Punto unico di creazione del client (i test lo sostituiscono con uno finto)."""
    return GlpiClient(cfg)


def require_ready(cfg: GlpiSettings) -> None:
    if not (
        cfg.base_url.strip()
        and cfg.client_id_enc
        and cfg.client_secret_enc
        and cfg.username_enc
        and cfg.password_enc
    ):
        raise ApiError("glpi_not_configured", 409)
