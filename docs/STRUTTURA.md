# GRaCe — struttura attuale del software

Piattaforma GRC interna (single tenant, on-prem, IT/EN). Stato: Fase 2 completata + Inventario ristrutturato.

## Stack
- Backend: Python 3.13, Django 5.2, Django REST Framework, PostgreSQL 16 (JSONB), gunicorn
- Frontend: React 19, TypeScript, Vite, Mantine 9, TanStack Query, i18next, react-router
- Deploy: Docker Compose (`db`, `backend`, `web` = Caddy con TLS `off|letsencrypt|internal|custom`)
- Autenticazione: locale (email + password) e Microsoft Entra ID (SSO), configurabile da interfaccia web

## Cartelle
```
grcDeck/
├── CLAUDE.md, README.md, .env.example
├── docs/ARCHITECTURE.md            roadmap e architettura
├── deploy/docker-compose.yml       db + backend + web (Caddy); certs/ per il certificato custom
├── backend/
│   ├── config/                     settings, urls, wsgi/asgi
│   ├── apps/
│   │   ├── core/                   moduli (modules.py), permessi, middleware, errori JSON {"code"}
│   │   ├── accounts/               User, AccessRole/RolePermission (rbac.py), AuthSettings (Entra, segreti cifrati),
│   │   │                           AuthEvent (audit login), entra.py, authconfig.py, crypto.py
│   │   ├── entities/               MOTORE DI ENTITÀ: EntityBase, registry, services (unico punto di scrittura),
│   │   │                           campi personalizzati, collegamenti (Connection), Revision (storico),
│   │   │                           FileEntry, Counter, defaults.py (collegamenti e campi di base)
│   │   ├── inventory/              le 10 schede dell'Inventario (modelli + 2 migrazioni)
│   │   ├── catalogs/               cataloghi di Amministrazione (CatalogItem, definizioni, seed)
│   │   ├── importexport/           profili e flusso di import/export (anteprima → conferma)
│   │   ├── jobs/                   coda di job su PostgreSQL, pianificazioni, comando run_worker
│   │   ├── notifications/          SMTP, notifiche in-app/email/riepilogo, preferenze
│   │   ├── tasks/                  entità Azione (stati, ricorrenza, diario, promemoria)
│   │   ├── audit/                  programma, audit, checklist, rilievi (con azioni di rimedio), richieste dell'ispettore
│   │   ├── workflows/              builder dei cicli di vita: override delle transizioni, etichette degli stati, storico, import/export
│   │   ├── privacy/                trattamenti, DPIA (rischi, questionario), violazioni di dati (da incidenti), richieste degli interessati
│   │   ├── dashboard/              aggregazioni di sola lettura per la Dashboard (scadenze, rischi, conformità)
│   │   ├── incidents/              incidenti, regimi di notifica con countdown, connettore GLPI (pull)
│   │   ├── portal/                 portale fornitori (token, codice monouso, sessione, file, registro accessi)
│   │   ├── questionnaires/         motore questionari (§8): template, versioni, risposte, engine puro, import/export JSON
│   │   ├── suppliers/              assessment di terze parti (regole, istanze, solleciti, esito sulla fornitura)
│   │   ├── policies/               Documento/Versione (cicli di approvazione, estrazione testo, confronto, diffusione, prese visione)
│   │   └── bcm/                    Continuità operativa: calcoli puri (RTO, criticità, rilevanza), aggregati, API «come è calcolata»
│   └── tests/                      pytest (auth, entra, entità, utenti, migrazione inventario)
└── frontend/
    ├── Caddyfile, docker-entrypoint.sh, Dockerfile
    ├── scripts/                    check-css.mjs, check_tone_contrast.py, make_dark_logos.py
    └── src/
        ├── App.tsx, main.tsx, api.ts, auth.tsx, brand.ts, global.css, meta.ts, errors.ts
        ├── i18n/                   it.json, en.json
        ├── components/             Layout, GlobalSearch (Ctrl/⌘K), DateField, ColorSchemeToggle, ...
        │   ├── entity/             EntityPage, EntityDrawer, FieldInput, ConnectionSelect, RelationsPanel, RelationGraph
        │   └── ui/                 StatusChip, EmptyState, Risk, RiskMatrix
        └── pages/                  Login, Profile, ModulePage, Section, Administration, AdminUsers,
                                    admin/{AccessAdmin, ConnectionsAdmin, CustomFieldsAdmin, RolesAdmin}
```

## Sezioni dell'interfaccia
Dashboard · Rischi · Controlli e framework · Policy · Task · Gestione del rischio di terze parti · Incidenti · **Inventario** ·
Audit · Continuità operativa · Privacy · Workflow · Amministrazione.
Realmente funzionanti: Inventario e Amministrazione (utenti, ruoli e permessi, accesso/Entra, campi personalizzati, collegamenti).
Le altre sono segnaposto.

## Inventario (schede nell'ordine UI)
Hardware · Software · Reti · Persone · Sedi · Organizzazione (reparti, funzioni, fornitori via campo `kind`) ·
Processi · Contratti · Dati · Flussi. API: `/api/inventory/<hardware|software|networks|people|sites|organizations|processes|contracts|data|flows>/`.

Collegamenti di sistema: hardware-children, hardware-site, hardware-network, software-hardware, site-children, network-site,
organization-children, person-organization, process-children, process-organization, process-software, contract-organization,
contract-software, contract-hardware, data-software, data-process, flow-data, flow-source/destination-software,
flow-source/destination-organization.
Campi di base: organization.kind (obbligatorio), contract.start_date/end_date, data.classification, data.personal_data.

## Funzioni trasversali di ogni elemento
Campi personalizzati (testo, numero, data, casella, link, select con toni, multi-select, file) · collegamenti N:N (anche gerarchici,
senza cicli) · storico versioni con blocco ottimistico (409 `edit_conflict`) · file allegati · responsabili · ID incrementale per tipo ·
scheda con tab Dettagli/Relazioni/Storico e mappa delle relazioni · ricerca globale · permessi per risorsa e azione (view/create/edit/delete).

## API principali (prefisso `/api/`)
`auth/{config,login,logout,me,password,entra/login,entra/callback}` · `admin/auth-settings` (+ `/test`) · `users/` · `roles/` (+ `<key>/permissions/`) ·
`directory/users` · `modules` · `meta` · `search?q=` · `custom-fields/` · `connection-definitions/` · `files/` (+ `<id>/download`) ·
`<modulo>/<plurale>/` per ogni entità (+ `history/`, `relations/`).
Errori sempre `{"code": ...}`, tradotti in `frontend/src/i18n/*.json` (`errors.<code>`).

## Roadmap (da docs/ARCHITECTURE.md)
1. ✅ Base: auth locale + Entra, moduli, i18n
2. ✅ Motore entità + RBAC + Inventario
3. ⏳ Rischi · Controlli/Framework (NIS2 per primo) · Policy · Task · Gestione del rischio di terze parti · Incidenti
4. Audit · BCM · Privacy · Workflow builder
