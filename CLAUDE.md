# GRaCe (repo grcDeck) — note per lo sviluppo

Piattaforma GRC interna (clone funzionale di Formalize), single tenant, on-prem, it/en. Sviluppo modulare per fasi:
vedi `docs/ARCHITECTURE.md` (roadmap) e `README.md` (comandi).

- Backend: `cd backend && . .venv/bin/activate && export GRC_DEBUG=1`; test `pytest` (richiede PostgreSQL locale, utente `grc`); lint `ruff check . && ruff format .`.
- Frontend: `cd frontend`; `npm run build` (tsc + vite) deve passare.
- Errori API: sempre `{"code": ...}`; aggiungere la traduzione in `frontend/src/i18n/{it,en}.json` (`errors.<code>`).
- Nuovo modulo: vedi "Modularità" in `docs/ARCHITECTURE.md`. Ogni stringa UI va in entrambe le lingue.
- Non copiare testi, loghi o asset di Formalize: si replica il modello funzionale, non l'identità.
- Contenuti normativi (controlli, policy): bozze da validare con consulente legale/compliance; non inventare riferimenti.
- Nuove entità: estendi `EntityBase` + `register_entity` (vedi «Motore di entità» in `docs/ARCHITECTURE.md`); scrivi sempre tramite `apps/entities/services.py`.
- Permessi: usa `user.can(risorsa, azione)`; non confrontare ruoli (`user.role == ...`). Test dei client: `api` e `auth_client` sono lo stesso oggetto, per più utenti in un test crea `APIClient()` separati.
- Dopo modifiche ai modelli: `makemigrations` e controlla `makemigrations --check`. I test girano senza `--reuse-db`.

## Brand
Prodotto: **GRaCe** — *Governance · Risk · Compliance*. Asset in `frontend/public/brand` (marchio, logo completo) e favicon in
`frontend/public`; palette e tema Mantine in `frontend/src/brand.ts` (navy `#1c3860`, blu `#2f63f7`, teal `#14948a`; font titoli Outfit, self-hosted).
Il logo originale è pensato per **sfondi chiari**; per il tema scuro esistono le varianti `*-dark.png`, generate **solo** da `frontend/scripts/make_dark_logos.py`
(wordmark schiarito, scudo schiarito verso blu chiaro; il disegno non cambia). Non ridisegnarlo né ricolorarlo a mano. Header = marchio + testo `GRaCe`;
logo completo solo nella schermata di login. Usa i colori da `brand.ts`/tema (`color="grace"`), non esadecimali sparsi.

## Tema chiaro/scuro e accessibilità
Pulsante in header e nel login (`ColorSchemeToggle`); default = tema del sistema; la scelta è in `localStorage` (`mantine-color-scheme-value`) e uno script in `index.html`
la applica prima del primo paint. Neutri e sfondo scuro sono scale blu inchiostro in `brand.ts` (`gray`, `dark`): non usare grigi o hex a mano.
Per colori dipendenti dal tema usa `light-dark(...)` (CSS) o `c="light-dark(...)"`, mai `opacity` per attenuare il testo. I gradienti per tema vanno in `global.css`.
Ogni schermata nuova deve restare **senza violazioni WCAG 2 AA** in entrambi i temi (axe: contrasto ≥4,5:1, controlli con nome accessibile, azioni raggiungibili da tastiera).
Modal e Drawer: sempre `closeButtonProps={{ 'aria-label': t('common.close') }}`. Font self-hosted (Inter, Outfit): non dichiarare font che non sono nel bundle.

## Deploy / HTTPS
`web` = Caddy (`frontend/Caddyfile`, `frontend/docker-entrypoint.sh`); modalità TLS `off|letsencrypt|internal|custom` via `GRC_TLS` + `GRC_SITE_ADDRESS`.
Provare la config senza Docker: installa `caddy`, `GRC_WEB_ROOT=<cartella dist>`, `GRC_CERT_DIR=<cartella certificati>`, aggiungi `backend`/hostname a `/etc/hosts`
e fai bypassare il proxy di rete del sandbox (`NO_PROXY`). Il backend in compose ha sempre `GRC_BEHIND_PROXY=1`.
