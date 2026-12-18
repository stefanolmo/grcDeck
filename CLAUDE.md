# GRaCe (repo grcDeck) — note per lo sviluppo

Piattaforma GRC interna (clone funzionale di Formalize), single tenant, on-prem, it/en. Sviluppo modulare per fasi:
vedi `docs/ARCHITECTURE.md` (roadmap) e `README.md` (comandi).

- **Riferimento funzionale permanente**: `docs/spec/SPEC_GRaCe_Fase3.md` (specifica approvata, Fase 3 in poi; dati iniziali in `docs/spec/seed/`, estratti della procedura in `docs/spec/riferimenti/`). Si sviluppa un blocco alla volta nell'ordine della sezione 19; dove la specifica è ambigua si chiede, non si inventa.
- Backend: `cd backend && . .venv/bin/activate && export GRC_DEBUG=1`; test `pytest` (richiede PostgreSQL locale, utente `grc`); lint `ruff check . && ruff format .`.
- Frontend: `cd frontend`; `npm run build` (tsc + vite) deve passare.
- Errori API: sempre `{"code": ...}`; aggiungere la traduzione in `frontend/src/i18n/{it,en}.json` (`errors.<code>`).
- Nuovo modulo: vedi "Modularità" in `docs/ARCHITECTURE.md`. Ogni stringa UI va in entrambe le lingue.
- Non copiare testi, loghi o asset di Formalize: si replica il modello funzionale, non l'identità.
- Contenuti normativi (controlli, policy): bozze da validare con consulente legale/compliance; non inventare riferimenti.
- **Fase 3 – convenzioni del motore** (dettagli in `docs/ARCHITECTURE.md`, «Blocco 3.0»): campi tipizzati con `register_entity(fields=[FieldSpec…], prefix=…)`; valori di business nei **cataloghi**
  (`apps/catalogs`, letti con `catalogs.queries`), mai cablati; stati con `apps/core/statemachine.py` + `services.transition` (mai scrivere `status` a mano); calcoli derivati con `@on_write`/`@on_connection`
  (`entities/hooks.py`) e `services.set_computed`; permessi con `user.can(risorsa, azione)` (azioni `import/export/transition/approve`) e ambito dati in `entities/scoping.py` (usa `restrict()` per ogni nuova lista/ricerca);
  job con `@job` in `apps/jobs`, notifiche con `notifications.services.notify` (testi `{it,en}`); import/export: profili generati dai metadati. Test: entità fittizia `Widget` in `tests/testapp` (solo con pytest).
- Nuove entità: estendi `EntityBase` + `register_entity` (vedi «Motore di entità» in `docs/ARCHITECTURE.md`); scrivi sempre tramite `apps/entities/services.py`.
- Permessi: usa `user.can(risorsa, azione)`; non confrontare ruoli (`user.role == ...`). Test dei client: `api` e `auth_client` sono lo stesso oggetto, per più utenti in un test crea `APIClient()` separati.
- Dopo modifiche ai modelli: `makemigrations` e controlla `makemigrations --check`. I test girano senza `--reuse-db`.

## Brand
Prodotto: **GRaCe** — *Governance · Risk · Compliance*. Asset in `frontend/public/brand` (marchio, logo completo) e favicon in
`frontend/public`; palette e tema Mantine in `frontend/src/brand.ts` (navy `#1c3860`, blu `#2f63f7`, teal `#14948a`; font titoli Outfit, self-hosted).
Il logo originale è pensato per **sfondi chiari**; per il tema scuro esistono le varianti `*-dark.png`, generate **solo** da `frontend/scripts/make_dark_logos.py`
(wordmark schiarito, scudo schiarito verso blu chiaro; il disegno non cambia). Non ridisegnarlo né ricolorarlo a mano. Header = marchio + testo `GRaCe`;
logo completo solo nella schermata di login. Usa i colori da `brand.ts`/tema (`color="grace"`), non esadecimali sparsi.

## Verificare sul pacchetto di PRODUZIONE (non solo su `npm run dev`)
Il CSS compilato è diverso da quello del server di sviluppo (Lightning CSS). Un guasto già successo: `light-dark()` nei file CSS veniva riscritta in
modo invalido con lo schema di colore di Mantine e in produzione sparivano bordi e ombre, mentre in sviluppo andava tutto. Regole:
- **Nei file CSS non usare `light-dark()`**: usa le variabili per tema (`--grace-*`, `--tone-*`) definite in `:root` e `:root[data-mantine-color-scheme='dark']`.
- `npm run build` esegue `scripts/check-css.mjs` e fallisce se trova residui (`--lightningcss-*`).
- Per ogni modifica visiva: `npm run build && npm run preview` (porta 4173; per il login dal backend aggiungi `GRC_CSRF_TRUSTED_ORIGINS=http://localhost:4173`)
  e controlla lì gli stili calcolati o confronta le schermate con `dev`.

## Tema chiaro/scuro e accessibilità
Pulsante in header e nel login (`ColorSchemeToggle`); default = tema del sistema; la scelta è in `localStorage` (`mantine-color-scheme-value`) e uno script in `index.html`
la applica prima del primo paint. Neutri e sfondo scuro sono scale blu inchiostro in `brand.ts` (`gray`, `dark`): non usare grigi o hex a mano.
Per colori dipendenti dal tema usa le variabili per tema (vedi sopra), mai `light-dark()` né `opacity` per attenuare il testo. I gradienti per tema vanno in `global.css`.
Ogni schermata nuova deve restare **senza violazioni WCAG 2 AA** in entrambi i temi (axe: contrasto ≥4,5:1, controlli con nome accessibile, azioni raggiungibili da tastiera).
Modal e Drawer: sempre `closeButtonProps={{ 'aria-label': t('common.close') }}`. Font self-hosted (Inter, Outfit): non dichiarare font che non sono nel bundle.

## Deploy / HTTPS
`web` = Caddy (`frontend/Caddyfile`, `frontend/docker-entrypoint.sh`); modalità TLS `off|letsencrypt|internal|custom` via `GRC_TLS` + `GRC_SITE_ADDRESS`.
Provare la config senza Docker: installa `caddy`, `GRC_WEB_ROOT=<cartella dist>`, `GRC_CERT_DIR=<cartella certificati>`, aggiungi `backend`/hostname a `/etc/hosts`
e fai bypassare il proxy di rete del sandbox (`NO_PROXY`). Il backend in compose ha sempre `GRC_BEHIND_PROXY=1`.

## Sistema visivo: stati, rischio, relazioni, ricerca
- **Colori di stato**: token `--tone-*` in `frontend/src/global.css` (blu = azione/info, teal = conforme, ambra = attenzione, arancio = alto, cremisi = critico, neutro).
  Usa `StatusChip`/`ToneDot` (`components/ui/StatusChip.tsx`), mai hex locali. Il colore non basta mai da solo: sempre testo; per il rischio `RiskLevelChip` aggiunge le barre.
  Se tocchi i token: `python3 frontend/scripts/check_tone_contrast.py` (testo ≥4,5:1, pallino ≥3:1, in entrambi i temi).
- Le opzioni dei campi `select` hanno un `tone` opzionale (validato dal backend, scelto in Amministrazione → Campi personalizzati); i select lo mostrano come pallino.
- **Stati vuoti**: `EmptyState` (cosa manca + cosa fare); mai solo «Nessun elemento».
- **Scheda elemento** (`EntityDrawer`): sezioni Informazioni / Campi / Collegamenti, piè fisso, avviso «modifiche non salvate» con conferma prima di scartare, schede Dettagli / Relazioni / Storico.
  La scheda aperta è nell'URL (`?open=<id>|new`): link condivisibili, «Indietro» la chiude.
- **Relazioni**: `GET <entità>/<id>/relations/` (nomi solo per i tipi che l'utente può vedere; per gli altri solo il conteggio). `RelationGraph` = mappa SVG 1-hop (max 14 nodi, nomi tagliati al centro); l'elenco sotto ha sempre tutti i dati.
- **Ricerca globale**: `GET /api/search?q=` (≥2 caratteri, max 5 per tipo, solo tipi visibili all'utente) + Ctrl/⌘ K (`GlobalSearch`, `@mantine/spotlight`).
  In header è un riquadro al centro (`SearchField`, griglia a 3 colonne `.grace-header`: marchio | ricerca | comandi); sotto 48em diventa un pulsante (`SearchIconButton`).
  Se automatizzi test: dopo Ctrl+K aspetta che il focus sia nel dialogo prima di digitare.
- **Date**: sempre `DateField` (calendario e formato nella lingua dell'interfaccia, valore ISO); non usare `<input type="date">`.
- `/styleguide` (solo `npm run dev`) mostra tutti i componenti nei due temi: aggiornalo quando aggiungi un componente di base.
- Dopo aver aperto una finestra di conferma da un handler di tasti (Esc), apri con `setTimeout(…, 0)`: lo stesso evento verrebbe letto dalla finestra appena montata.
