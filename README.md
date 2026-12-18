# GRaCe — Governance · Risk · Compliance

(repository: `grcDeck`) Piattaforma GRC interna (Governance, Risk & Compliance): single tenant, on-prem, italiano/inglese.

**Stato: Fase 2** — autenticazione locale e Microsoft Entra ID, ruoli e permessi granulari, motore di entità
(custom fields, collegamenti, storico, file) e modulo Inventario. Le altre sezioni (Rischi, Controlli, Policy,
Task, Gestione del rischio di terze parti, Incidenti, Audit, BCM, Privacy, Workflow) sono segnaposto: arrivano per moduli.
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

## Produzione (Docker Compose) e HTTPS

```bash
cp .env.example deploy/.env      # compilare (vedi sotto)
cd deploy && docker compose up -d --build
```

`web` è Caddy: serve il frontend, inoltra `/api` al backend, gestisce HTTPS (redirect 80→443, HTTP/2). Il backend non è esposto.
In `deploy/.env` servono: `GRC_PUBLIC_URL` (l'indirizzo che gli utenti scrivono nel browser), `GRC_ALLOWED_HOSTS`,
`GRC_SITE_ADDRESS` (hostname, oppure `:80` per il solo HTTP) e `GRC_TLS`:

| `GRC_TLS` | Quando | Cosa serve |
|---|---|---|
| `internal` | prova / rete interna | niente: Caddy genera una CA propria. I browser avvisano finché non installi la CA (sotto). |
| `custom` | certificato aziendale | `deploy/certs/fullchain.pem` (certificato + catena) e `deploy/certs/privkey.pem` |
| `letsencrypt` | server raggiungibile da Internet | nome DNS pubblico che punta al server, porte 80 e 443 aperte da Internet |
| `off` | già dietro un reverse proxy aziendale con TLS | `GRC_SITE_ADDRESS=:80`; il proxy deve inoltrare `Host` e `X-Forwarded-Proto` |

Il nome host deve risolvere sui client (DNS interno o file `hosts`). Il container si rifiuta di partire se `GRC_SITE_ADDRESS` e `GRC_TLS`
sono incoerenti (es. hostname con `off`, o `custom` senza certificati) e dice perché.

**CA interna (`internal`)**: per evitare l'avviso del browser, esporta la CA e installala sui client (GPO / archivio «Autorità radice attendibili»):

```bash
docker compose cp web:/data/caddy/pki/authorities/local/root.crt ./grace-root-ca.crt
```

Non cancellare il volume `caddy_data` (contiene certificati e CA). Cambiando `GRC_PUBLIC_URL`, i cookie e le sessioni esistenti decadono: gli utenti rifanno il login.
Con HTTPS stabile puoi attivare HSTS con `GRC_HSTS_SECONDS` (prima prova con un valore basso, es. 300).

### Rete: cosa deve poter raggiungere il server
In uscita (porta 443 salvo dove indicato): `github.com` (codice), `registry-1.docker.io`, `auth.docker.io`, `production.cloudflare.docker.com` (immagini Docker),
`registry.npmjs.org` (build frontend), `pypi.org` e `files.pythonhosted.org` (build backend), `login.microsoftonline.com` (accesso Microsoft),
e per l'orario `*.canonical.com` (TCP 4460 + UDP 123) oppure un server NTP interno. Dietro un proxy aziendale configura `~/.docker/config.json` (chiave `proxies`).

> Le immagini Docker non sono state costruite/testate in questo ambiente; la configurazione di Caddy è stata invece provata
> in esecuzione (TLS interno e certificato proprio, redirect, HTTP/2, login e CSRF via HTTPS).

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

## Worker (job in background)
In Docker parte da solo (servizio `worker`). In sviluppo, in un secondo terminale: `cd backend && . .venv/bin/activate && python manage.py run_worker`
(`--once` esegue un solo ciclo). Senza worker non partono email, riepiloghi e job pianificati; lo stato è in Amministrazione → «Email e job».
Dati iniziali (cataloghi): `python manage.py load_initial_grc_data` (idempotente; `--update` riallinea le voci esistenti).
