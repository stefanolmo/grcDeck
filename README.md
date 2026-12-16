# grcDeck

Piattaforma GRC interna (Governance, Risk & Compliance): single tenant, on-prem, italiano/inglese.

**Stato: Fase 2** — autenticazione locale e Microsoft Entra ID, ruoli e permessi granulari, motore di entità
(custom fields, collegamenti, storico, file) e modulo Inventario. Le altre sezioni (Rischi, Controlli, Policy,
Task, Fornitori, Incidenti, Audit, BCM, Privacy, Workflow) sono segnaposto: arrivano per moduli.
Vedi [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Sviluppo

Requisiti: Python 3.12+, Node 22+, PostgreSQL 16.

```bash
# database (una tantum)
sudo -u postgres psql -c "CREATE USER grc WITH PASSWORD 'grc' CREATEDB;" -c "CREATE DATABASE grcdeck OWNER grc;"

# backend  → http://localhost:8000
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
export GRC_DEBUG=1
python manage.py migrate
python manage.py createsuperuser        # primo amministratore (accesso locale)
python manage.py runserver

# frontend → http://localhost:5173 (proxy su /api verso il backend)
cd frontend && npm install && npm run dev
```

Test e lint: `cd backend && GRC_DEBUG=1 pytest && ruff check .` — `cd frontend && npm run build`.

## Produzione (Docker Compose)

```bash
cp .env.example deploy/.env      # compilare i valori obbligatori
cd deploy && docker compose up -d --build
```

Davanti allo stack serve un reverse proxy con TLS (imposta `GRC_BEHIND_PROXY=1` e `GRC_PUBLIC_URL`).
> Le immagini Docker non sono ancora state costruite/testate in questo ambiente.

## Configurare Microsoft Entra ID

1. Entra admin center → *App registrations* → *New registration* (single tenant).
2. *Redirect URI* (tipo Web): `<GRC_PUBLIC_URL>/api/auth/entra/callback`.
3. *Certificates & secrets* → nuovo client secret.
4. Imposta `GRC_ENTRA_TENANT_ID`, `GRC_ENTRA_CLIENT_ID`, `GRC_ENTRA_CLIENT_SECRET`.
5. Gli utenti devono esistere in grcDeck (Amministrazione → Nuovo utente → *Microsoft Entra ID*),
   oppure imposta `GRC_ENTRA_AUTO_PROVISION=1` (nuovi utenti con ruolo `GRC_ENTRA_DEFAULT_ROLE`).
   L'abbinamento avviene per email al primo accesso, poi per `oid` Entra.
6. Per accesso solo SSO: `GRC_AUTH_LOCAL_ENABLED=0` (tieni almeno un admin raggiungibile via Entra).
