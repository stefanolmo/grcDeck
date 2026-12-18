# Architettura di GRaCe

## Stack
Web/TLS: Caddy (immagine `frontend/Dockerfile`: build del frontend + `Caddyfile`); app: gunicorn; DB: PostgreSQL.
Django 5.2 + DRF · PostgreSQL 16 · React 19 + TypeScript (Vite, Mantine, TanStack Query, i18next).
Sessioni Django con cookie + CSRF (stesso origin; in dev il proxy di Vite). Nessun JWT.

## Struttura
```
backend/config/        settings (tutto da env GRC_*), urls
backend/apps/core/     registro moduli, permessi, errori API, /health
backend/apps/accounts/ utenti, login locale, Entra ID, registro accessi
backend/apps/entities/ motore di entità: custom fields, connections, storico, file
backend/apps/<modulo>/ una app per sezione (inventory ha le prime entità; le altre sono vuote)
frontend/src/          api.ts, auth.tsx, i18n/, components/, pages/
deploy/                docker-compose
```

## Modularità
`apps/core/modules.py` è l'elenco delle sezioni (chiave, icona, ruolo minimo, gruppo).
- Il frontend costruisce menu e route da `GET /api/modules` (filtrato per ruolo): backend e UI non divergono.
- Una sezione si spegne con `GRC_DISABLED_MODULES=bcm,privacy`.
- Un modulo che ha `apps/<m>/urls.py` viene montato automaticamente su `/api/<m>/`.
- **Nuovo modulo**: crea `apps/<m>/` (+ `apps.py`), aggiungi la `ModuleSpec`, aggiungi le chiavi i18n `modules.<m>`.

## Autenticazione
- **Locale**: email+password, min. 12 caratteri, blocco dopo 5 falliti in 15 min (per email, da `AuthEvent`),
  throttle per IP, risposta identica per utente inesistente/password errata.
- **Impostazioni di accesso** (`AuthSettings`, riga unica): modificabili dall'admin da UI; le env `GRC_ENTRA_*` fanno solo da seed.
  Il client secret è cifrato a riposo (Fernet, chiave derivata da `SECRET_KEY`) e non esce mai dall'API.
  Salvataggi in `AuthEvent` (`settings_change`, senza valori). Guardie: non si spegne la password senza un admin già entrato
  via Entra; deve restare un metodo attivo. Recupero: `manage.py enable_local_login`.
- **Entra ID**: OIDC authorization code + PKCE (Authlib), single tenant (verifica `tid`). Un utente SSO non ha
  password usabile e non può usare il login locale. Utenti abbinati per `oid`, al primo accesso per email.
- **Ruoli e permessi**: vedi «Permessi (RBAC)».
- Errori API = `{"code": "..."}` stabile; il frontend traduce (`errors.<code>`).
- Ogni login/logout/cambio password è in `AuthEvent` (visibile da Django admin `/django-admin/`). Anche le azioni degli admin sugli utenti
  (`user_change`: creato, disattivato/riattivato, cambio ruolo, eliminato), con l'email del bersaglio.
- **Gestione utenti**: si disattivano (la sessione aperta decade) o si eliminano (storico e registro conservano l'email, i legami
  «responsabile» spariscono). Protezioni: non ci si può disattivare/eliminare da soli; deve restare almeno un admin attivo.

## Motore di entità (`apps/entities`)
Ogni tipo di contenuto (hardware, rischio, policy…) è un modello che estende `EntityBase` e si registra:

```python
class Hardware(EntityBase): ...
register_entity(Hardware, key="hardware", module="inventory", plural="hardware")   # → /api/inventory/hardware/
```
Gratis per ogni entità registrata: CRUD con ricerca/filtri/paginazione, custom fields, connections, storico,
permessi, optimistic locking, UI generica (lista + drawer + storico). Dopo aver aggiunto il modello:
`makemigrations`, chiavi i18n `entities.<key>` / `entityOne.<key>`, eventuali connessioni di sistema in
`apps/entities/defaults.py`. **Tutta la scrittura passa da `services.create/update/delete`** (versioni, storico,
validazione): non scrivere direttamente sui modelli.

- **Custom fields** (`CustomFieldDefinition`): per tipo di entità; valori in `entity.custom_fields` (JSONB, indice GIN).
  Tipi: text, long_text, number, date, checkbox, link (solo http/https), select, multi_select, file.
  Nome interno generato e immutabile; tipo immutabile; si *disattivano* (valori conservati), non si cancellano.
  Etichette `{it,en}`. Obbligatori/default applicati in creazione; in update solo per le chiavi inviate.
- **Connections** (`ConnectionDefinition` + `Connection`): relazioni N:N tra tipi di entità, create dall'admin
  senza codice. Payload `connections: {nome: [id]}` con semantica *sostituisci l'insieme* (chiavi omesse invariate).
  Lato inverso: stesso nome se i tipi differiscono, `nome__rev` se from==to. Le definizioni `hierarchical`
  (padre/figli) vietano cicli e autoriferimenti. Cancellare un'entità ne rimuove le connessioni.
- **Storico** (`Revision`): istantanea completa (campi, custom fields, connessioni, responsabili) a ogni modifica
  reale; nessuna nuova versione se non cambia nulla. Sopravvive alla cancellazione dell'entità.
  `version` nel payload di PATCH attiva il controllo di concorrenza (409 `edit_conflict`).
- **File** (`FileEntry`): upload multipart su `MEDIA_ROOT` (nome su disco = UUID), limite `GRC_MAX_UPLOAD_MB`,
  download solo autenticato, `Content-Disposition: attachment` + CSP restrittiva. Si collegano con un custom field `file`.
- **Meta** (`GET /api/meta`): tutto ciò che serve alla UI generica, già filtrato per i permessi dell'utente.
- **Relazioni** (`GET <entità>/<id>/relations/`) e **ricerca globale** (`GET /api/search`): rispettano i permessi per tipo (nomi nascosti dove non si può vedere).

## Permessi (RBAC)
Permessi `risorsa × azione (view/create/edit/delete)`; risorsa = tipo di entità, o chiave modulo per le sezioni senza entità.
Ruoli di sistema (viewer, contributor, manager, admin) con default calcolati in `accounts/rbac.py`; l'admin può
sovrascriverli per risorsa e creare ruoli personalizzati (nessun default: valgono solo i permessi espliciti).
`admin` ha sempre tutto. Una sezione è visibile se l'utente può *vedere* almeno una sua risorsa.
Le nuove entità ereditano i default dei ruoli di sistema senza migrazioni.

## Decisioni aperte
- **Ambito dei dati** (permessi per unità organizzativa/reparto, «entity-based access» di Formalize): non implementato.
  I permessi oggi valgono su *tutti* gli elementi di un tipo. I responsabili (`responsible_users`) sono informativi.
- Descrizioni e campi `long_text` sono testo semplice: niente rich text (richiederebbe sanitizzazione HTML).
- Cartelle (`Folder`) per raggruppare elementi: non implementate.
- Job asincroni (task ricorrenti, scadenze, workflow): Celery+Redis o Procrastinate. Non ancora introdotti.
- MFA (TOTP) per gli utenti locali: non ancora implementata.

## Roadmap
1. ✅ Struttura, auth locale + Entra, ruoli, i18n
2. ✅ Motore entità (custom fields, connections, storico, file) + RBAC granulare + Inventario (hardware, software, reti, persone, sedi, organizzazione, processi, contratti, dati, flussi)
3. Rischi · Controlli/Framework (NIS2 per primo) · Policy · Task · Gestione del rischio di terze parti · Incidenti
4. Dashboard/report · notifiche
5. Workflow builder · Audit · BCM · Privacy
6. Pacchetti normativi: NIS2, PSNC, GDPR, CER, Network Code Cyber, AI Act (dati, non codice)
7. AI (rimandato)

## Inventario
Schede (ordine di registrazione = ordine in UI): Hardware, Software, Reti, Persone, Sedi, Organizzazione, Processi, Contratti, Dati, Flussi.
«Organizzazione» contiene reparti, funzioni e fornitori (campo `kind`); i fornitori legati ai contratti vivono qui. La sezione
`suppliers` (nome interno invariato) si chiama «Gestione del rischio di terze parti».
Collegamenti e campi di base sono in `apps/entities/defaults.py` (`DEFAULT_CONNECTIONS`, `DEFAULT_FIELDS`), applicati a ogni `migrate`:
i collegamenti di sistema non sono cancellabili; i campi si creano solo se mancano e l'admin può modificarli o disattivarli.
La migrazione `inventory.0002` porta i vecchi Asset→Hardware, Sistemi→Software, Reparti/Funzioni→Organizzazione (con `kind`), rimappando chiavi, contatori, permessi, collegamenti e storico.
