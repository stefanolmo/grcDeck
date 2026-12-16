# GRaCe — Governance · Risk · Compliance

(repository: `grcDeck`) Piattaforma GRC interna (Governance, Risk & Compliance): single tenant, on-prem, italiano/inglese.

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

## Configurare Microsoft Entra ID (da interfaccia)

Amministrazione → **Accesso (SSO)**: ID tenant, ID applicazione, client secret, creazione automatica degli utenti,
ruolo di default, interruttore dell'accesso con password. Il pulsante **Verifica connessione** prova le credenziali
presso Microsoft (messaggi distinti per tenant, applicazione o secret errati). Il secret è cifrato nel database e non
viene mai restituito dall'API. La pagina mostra il Redirect URI da registrare nell'app Entra (`<GRC_PUBLIC_URL>/api/auth/entra/callback`,
HTTPS obbligatorio tranne localhost) e le istruzioni passo-passo.

- Gli utenti si abbinano per email al primo accesso, poi per `oid`. Senza creazione automatica devono esistere in grcDeck
  (Utenti → Nuovo utente → *Microsoft Entra ID*).
- La password si può disattivare solo se almeno un amministratore è già entrato con Microsoft (altrimenti il salvataggio è rifiutato).
- **Recupero accessi** se resti fuori: `docker compose exec backend python manage.py enable_local_login --disable-entra`.
- Le variabili `GRC_ENTRA_*` e `GRC_AUTH_LOCAL_ENABLED` servono solo a pre-compilare le impostazioni al primo avvio.
  Se cambi `GRC_SECRET_KEY` il secret salvato non è più decifrabile: va reinserito dall'interfaccia.
