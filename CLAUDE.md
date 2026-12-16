# grcDeck — note per lo sviluppo

Piattaforma GRC interna (clone funzionale di Formalize), single tenant, on-prem, it/en. Sviluppo modulare per fasi:
vedi `docs/ARCHITECTURE.md` (roadmap) e `README.md` (comandi).

- Backend: `cd backend && . .venv/bin/activate && export GRC_DEBUG=1`; test `pytest` (richiede PostgreSQL locale, utente `grc`); lint `ruff check . && ruff format .`.
- Frontend: `cd frontend`; `npm run build` (tsc + vite) deve passare.
- Errori API: sempre `{"code": ...}`; aggiungere la traduzione in `frontend/src/i18n/{it,en}.json` (`errors.<code>`).
- Nuovo modulo: vedi "Modularità" in `docs/ARCHITECTURE.md`. Ogni stringa UI va in entrambe le lingue.
- Non copiare testi, loghi o asset di Formalize: si replica il modello funzionale, non l'identità.
- Contenuti normativi (controlli, policy): bozze da validare con consulente legale/compliance; non inventare riferimenti.
