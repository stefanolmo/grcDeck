# Architettura

## Stack
Django 5.2 + DRF · PostgreSQL 16 · React 19 + TypeScript (Vite, Mantine, TanStack Query, i18next).
Sessioni Django con cookie + CSRF (stesso origin; in dev il proxy di Vite). Nessun JWT.

## Struttura
```
backend/config/        settings (tutto da env GRC_*), urls
backend/apps/core/     registro moduli, permessi, errori API, /health
backend/apps/accounts/ utenti, login locale, Entra ID, registro accessi
backend/apps/<modulo>/ una app per sezione (oggi vuote)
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
- **Entra ID**: OIDC authorization code + PKCE (Authlib), single tenant (verifica `tid`). Un utente SSO non ha
  password usabile e non può usare il login locale. Utenti abbinati per `oid`, al primo accesso per email.
- **Ruoli** (provvisori, lineari): viewer < contributor < manager < admin. Verranno sostituiti da permessi
  per entità/unità organizzativa quando arriverà il motore di entità.
- Errori API = `{"code": "..."}` stabile; il frontend traduce (`errors.<code>`).
- Ogni login/logout/cambio password è in `AuthEvent` (visibile da Django admin `/django-admin/`).

## Decisioni da rivedere con il motore di entità (Fase 2)
- Custom fields in `JSONB` + tabella `Connection` generica per le relazioni N:N configurabili.
- Storico/versioni (rischi, policy) con `django-pghistory`.
- Job asincroni (task ricorrenti, scadenze, workflow): Celery+Redis o Procrastinate. Non introdotti finora.
- MFA (TOTP) per gli utenti locali: non ancora implementata.

## Roadmap
1. ✅ Struttura, auth locale + Entra, ruoli, i18n
2. Motore entità (custom fields, connections, storico, file) + RBAC granulare
3. Rischi · Controlli/Framework (NIS2 per primo) · Policy · Task · Fornitori · Incidenti · Inventario
4. Dashboard/report · notifiche
5. Workflow builder · Audit · BCM · Privacy
6. Pacchetti normativi: NIS2, PSNC, GDPR, CER, Network Code Cyber, AI Act (dati, non codice)
7. AI (rimandato)
