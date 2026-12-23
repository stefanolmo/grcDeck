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
`makemigrations`, chiavi i18n `entities.<key>` / `entityNew.<key>`, eventuali connessioni di sistema in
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
- Descrizioni e campi `long_text` sono testo semplice: niente rich text (richiederebbe sanitizzazione HTML).
- Cartelle (`Folder`) per raggruppare elementi: non implementate.
- MFA (TOTP) per gli utenti locali: non ancora implementata.

## Roadmap
1. ✅ Struttura, auth locale + Entra, ruoli, i18n
2. ✅ Motore entità (custom fields, connections, storico, file) + RBAC granulare + Inventario (hardware, software, reti, persone, sedi, organizzazione, processi, contratti, dati, flussi)
3. Fase 3 (specifica `docs/spec/SPEC_GRaCe_Fase3.md`, blocchi in §19): ✅ 3.0 fondamenta · ✅ 3.1 Inventario/Sistemi · ✅ 3.2 Azioni · ✅ 3.3 Controlli · ✅ 3.4 Rischi · ✅ 3.5 Policy · ✅ 3.6 Questionari · ✅ 3.7 Terze parti · ✅ 3.8 Incidenti/GLPI · ✅ 3.9 Dashboard
   Fase 4: ✅ 4.1 Audit · ✅ 4.2 Continuità (spec 1.1: 4.2a Attività e sistemi · 4.2b Campagne BIA · 4.2c Piani e test · 4.2d Incidenti oltre RTO) · ✅ 4.3 Privacy · ✅ 4.4 Workflow builder
4. Dashboard/report
5. Workflow builder · Audit · BCM · Privacy
6. Pacchetti normativi: NIS2, PSNC, GDPR, CER, Network Code Cyber, AI Act (dati, non codice)
7. AI (rimandato)

## Inventario
Schede (ordine di registrazione = ordine in UI): Sistemi, Hardware, Software, Reti, Persone, Sedi, Organizzazione, Processi, Contratti, Dati, Flussi.
«Organizzazione» contiene reparti, funzioni e fornitori (campo `kind`); i fornitori legati ai contratti vivono qui. La sezione
`suppliers` (nome interno invariato) si chiama «Gestione del rischio di terze parti».
Collegamenti e campi di base sono in `apps/entities/defaults.py` (`DEFAULT_CONNECTIONS`, `DEFAULT_FIELDS`), applicati a ogni `migrate`:
i collegamenti di sistema non sono cancellabili; i campi si creano solo se mancano e l'admin può modificarli o disattivarli.
La migrazione `inventory.0002` porta i vecchi Asset→Hardware, Sistemi→Software, Reparti/Funzioni→Organizzazione (con `kind`), rimappando chiavi, contatori, permessi, collegamenti e storico.

## Blocco 3.0 — Fondamenta trasversali (specifica Fase 3)

### Campi di modello tipizzati (`entities/modelfields.py`)
Oltre ai custom fields (JSONB, definiti dall'admin) un'entità può dichiarare **campi di modello**: colonne vere sul modello,
descritte con `FieldSpec` in `register_entity(..., fields=[...])`. Tipi: `text, long_text, number, date, bool, select, multi_select`
(opzioni statiche), `catalog, multi_catalog` (codici di un catalogo), `user` (FK). Passano da `services` (`fields={...}`), entrano in snapshot/storico
(`fields.<nome>`), filtri (`?f.<nome>=`), `/api/meta` e UI generica. `editable=False` = calcolato: la API risponde `field_readonly`, si scrive solo con
`services.set_computed` (storico con utente `system:<nota>`, **incrementa `version`**, quindi un editor aperto può avere un `edit_conflict`: accettato per coerenza).
`register_entity(prefix=, code_digits=)` dà il **codice visibile** (`SYS-001`, derivato da `incremental_id`; ricerca anche per codice).
**Hook post-scrittura** (`entities/hooks.py`): `@on_write(chiave)` e `@on_connection(nome)` per ricalcolare campi derivati nella stessa transazione.
Scelta: solo le entità «di primo livello» sono `EntityBase`; righe figlie con molti record (valutazioni, righe di piano…) saranno modelli normali.

### Cataloghi (`apps/catalogs`)
Un solo modello `CatalogItem` (catalogo, codice immutabile, etichette it/en, ordine, attivo, `data` JSONB) + `CatalogSpec` che dichiara lo schema dei campi e il seed
(`definitions.py`). Un catalogo nuovo non richiede migrazioni. Voci create dal seed solo se mancano (a ogni `migrate`; `load_initial_grc_data --update` riallinea).
Si disattiva, non si cancella. Validazioni per catalogo (fasce senza sovrapposizioni, un solo gruppo residuale, valori di scala unici). Storico in `Revision`
(`entity_type="catalog:<chiave>"`). Il codice di business legge via `catalogs.queries`. Lettura per tutti gli autenticati, scrittura solo admin.
Nel 3.0 ci sono i cataloghi con schema e seed chiari (§18.2); la scala BIA, la mappatura BIA→impatto, le regole di assessment, i regimi di notifica e le categorie di incidente
arrivano con i rispettivi blocchi. Da fare nel blocco Rischi: includere gruppi, fattori e mappatura nello snapshot della campagna.

### Macchine a stati (`apps/core/statemachine.py`)
Registro dichiarativo (stati, iniziale, transizioni con `permission` `transition`|`approve`, `guard`, `effects`). Lo stato è un campo `status` con `editable=False`;
si cambia solo con `services.transition` (`POST …/<id>/transition/ {to, note}`, `GET …/transitions/`), che registra in `Revision` l'azione `transition` con la nota.
Sta in `core` e non in `workflows` perché quel modulo è spegnibile. `get_machine()` restituisce la macchina **effettiva** (codice + personalizzazioni del builder, vedi «Blocco 4.4»); `get_base_machine()` quella in codice.

### RBAC esteso e ambito dati
Azioni: `view, create, edit, delete, import, export, transition, approve`. `transition`/`approve` esistono solo per risorse con macchina a stati (`rbac.resource_actions`).
**Ambito** per `view` e `edit`: `all | unit | assigned` (`RolePermission.scopes`), applicato centralmente da `entities/scoping.py` a liste, ricerca, relazioni (conteggio nascosti), storico;
`edit` fuori ambito → 403. `assigned` = `responsible_users`. `unit` = articolazioni dell'utente (Utente → Persona → `person-organization`, più le subordinate via
`organization-children`); vale solo per i tipi che dichiarano `unit_connection`/`unit_self` (oggi Persona, Organizzazione, Processo): per gli altri equivale a «tutti» e la matrice lo segnala.
Ruoli seed della specifica (ciso, risk_analyst, owner, tech_referent, board, auditor): creati una volta (modificabili/eliminabili); i **permessi di default sono nel codice**
(`rbac.SEED_RULES`), così le nuove risorse li ereditano senza migrazioni; l'admin li sovrascrive con righe `RolePermission`. I cataloghi sono admin-only: nessuna azione `manage_catalogs`.

### Import/export (`apps/importexport`)
Profili generati dai metadati: `entity:<chiave>` (colonne `codice, nome, descrizione, responsabili, campo:<nome>, cf:<nome>, link:<chiave>`) e `catalog:<chiave>`.
Flusso: anteprima = esecuzione reale dentro una transazione **annullata** (stessi `services`, quindi stessa validazione e permessi) → conferma = stessa esecuzione committata; un errore per riga non
blocca le altre (savepoint); con errori la conferma richiede `skip_errors`. Colonna assente = dato invariato; presente e vuota = svuota. Mai cancellazioni. Chiave di upsert = `codice` (vuoto = crea).
Un file può collegare a elementi creati *prima* nello stesso file. CSV (UTF-8) e Excel; export nello stesso formato (round-trip verificato: reimport = «invariato»). Permessi `import`/`export`.

### Worker, SMTP, notifiche (`apps/jobs`, `apps/notifications`)
**Scelta del worker**: tabella di job su PostgreSQL + comando `run_worker`, senza dipendenze nuove (niente Redis/Celery e nemmeno `django-q2`/Procrastinate): i job sono pochi, idempotenti e a granularità
da minuti a giorni; il claim usa `SELECT … FOR UPDATE SKIP LOCKED` (più worker senza doppioni), retry con backoff esponenziale (30 s, 60 s…), errori `PermanentJobError` non ritentati, job «running»
orfani rimessi in coda dopo 15 min, `Schedule` (ogni N secondi / giornaliera / settimanale nel fuso `GRC_TIME_ZONE`) con default creati da `register_schedule`. Nei test si esegue `run_due(now)` con orologio finto.
Servizio `worker` nel compose (stessa immagine, stesso volume `media`, non esegue `migrate`: attende `migrate --check`; healthcheck `worker_health` sul battito).
SMTP singleton in DB (password cifrata con `crypto.py`, mai restituita) con «email di prova». Notifiche: in-app (campanella), email immediata (job), riepilogo periodico (job orario; utente: nessuno/giornaliero/settimanale;
giorno e ora in Amministrazione); i tipi si registrano in `notifications/kinds.py`; quelli `mandatory` (incidenti, escalation) non si disattivano. Testi sempre `{it, en}`, email nella lingua dell'utente.

## Blocco 3.1 — Inventario: scheda Sistemi
- **`System`** (`/api/inventory/systems/`, `SYS-001`, prima scheda) con campi tipizzati e cataloghi: tipologia (obbligatoria), stato (default «in esercizio»), qualificazioni regolamentari,
  fattori di contesto, tipi di operazione, note. Lista con colonne e filtri dichiarati nella registrazione (`list_fields`, `filter_fields`: valgono per ogni entità). Definizione normativa nell'help della scheda (`entityHelp.system`).
- **Collegamenti di sistema** nuovi: `system-process|hardware|software|network|data|organization` e `contract-system` (`entities/defaults.py`). Ambito «articolazione» via `system-organization`.
- **Criticità BIA calcolata** (`inventory/calculations.py`, funzione pura; `inventory/derived.py`, hook): massimo, secondo l'ordine della scala `bia_scale`, delle criticità dei processi collegati con `system-process`;
  senza processi con criticità vale il valore manuale (`bia_criticality_manual`, conservato anche quando poi si collegano processi). `bia_criticality` e `bia_criticality_source` sono sola lettura.
  Ricalcolo a: modifica del processo, collegamento/scollegamento (da entrambi i lati), cancellazione del processo, salvataggio del sistema, modifica della scala (segnale `catalog_changed`);
  comando `recompute_inventory` per riallinearli a mano. Ogni cambio ha la sua voce di storico (`system:bia`) e incrementa `version`.
- **Scala BIA provvisoria** (`bia_scale`, stesse 5 etichette dell'impatto, da sostituire con la metodologia BIA) e catalogo `nis_categorization` **vuoto** finché non è definito.
  Processo ha `bia_criticality` e `nis_categorization` manuali (dal modulo BIA, §12, diventeranno calcolati).
- **Persona ↔ utente**: `Person.email` e `Person.user`; abbinamento automatico per email (senza distinzione di maiuscole, solo utenti attivi) alla creazione della persona, quando cambia l'email e alla creazione dell'utente;
  mai dopo uno scollegamento manuale.
- **Correzioni al motore emerse in questo blocco**: gli hook dei collegamenti ora girano *dopo* il salvataggio dell'entità (prima potevano scrivere sull'entità prima che `update` la salvasse e sovrascriverla / duplicare la versione);
  un valore di catalogo già salvato e rimandato invariato resta valido anche se la voce è stata disattivata (altrimenti non si poteva più salvare l'elemento).

## Blocco 3.2 — Task: entità Azione
- **`Action`** (`/api/tasks/actions/`, `AZ-0001`): tipo (catalogo `action_types`), assegnatario, priorità (catalogo `action_priorities`, alta/media/bassa con tono), inizio/scadenza, avanzamento 0–100, evidenze (allegati),
  ricorrenza, origine, requisiti (`action-requirement`, attivo col 3.3) e articolazione responsabile (`action-organization`, usata per l'ambito «mia articolazione»). «Assegnati a me» include l'assegnatario (`assigned_fields`).
- **Stati**: aperta → in corso → completata → verificata, più sospesa e annullata. Completare richiede evidenza o nota (e porta avanzamento a 100); il verificatore non può essere l'assegnatario.
  **Verificata e annullata sono bloccate** (`Machine.locked_states` → 409 `entity_locked`, vale per ogni macchina): si riaprono solo con motivazione obbligatoria e permesso `approve`
  (verificata → in corso, annullata → aperta). Il diario resta scrivibile. I valori calcolati dal passaggio (`completed_at`, `verified_by`…) si impostano con `Transition.prepare`, nella stessa versione/revisione dello stato.
- **Ricorrenza** (`recurrence_months`, anche «annuale» = 12): al completamento nasce l'occorrenza successiva con scadenza = precedente + N mesi (giorno ridotto nei mesi corti; se già passata si avanza al primo futuro),
  stessi tipo/assegnatario/priorità/articolazione/requisiti/origine, stato aperta, senza evidenze; senza scadenza non si genera.
- **Origine** = riferimento generico (`origin_type`, `origin_id`, `origin_label` calcolati, in sola lettura), non un collegamento: `entities/origins.py` (`register_origin` per i tipi che non sono entità, es. righe di piano) e
  `register_relation_provider` per mostrare relazioni strutturali nel tab Relazioni/mappa. Gli altri moduli creano azioni con `tasks.actions.create_from_origin(...)`; `set_inherited_priority` serve alla priorità ereditata dal piano (3.4).
- **Diario** (`ActionUpdate`, `…/actions/<id>/updates/`): lo possono scrivere chi può modificare e l'assegnatario/responsabili anche senza permesso di modifica; con un avanzamento aggiorna il campo (se l'azione non è bloccata).
- **Promemoria** (job giornaliero `tasks.deadlines` alle 07:00): «in scadenza» entro `default_reminder_days` e «scaduta», **una sola volta** ciascuno (date di invio nelle colonne `due_notified_at`/`overdue_notified_at`, fuori dallo storico).
  Notifiche anche per assegnazione e cambio di stato (non all'autore).
- **Motore**: campi `files` e limiti numerici (`min_value`/`max_value`); filtri `f.<campo>__gte|lte|in|isnull`, `assigned_to=me`, `unit=mine`; `/api/meta` espone la macchina a stati (`machine`).
- **UI**: elenco, kanban (trascinamento + menu da tastiera; le transizioni con nota aprono la finestra della nota), calendario mensile delle scadenze, «le mie» / «della mia articolazione», scheda con barra di stato, diario e origine.
  Limite noto: kanban e calendario caricano al massimo 200 azioni per filtro.

## Blocco 3.3 — Controlli e framework
- **Entità** (modulo `compliance`): `Framework` (`name` = NIS/PSNC; versione normativa in `framework_version`: `version` è riservato al motore), `Requirement` (`name` = codice `PR.AA-03.3`, `description` = testo;
  funzione/categoria/misura/punto **derivati dal codice** in `before_save`; ambito ereditato dal framework e modificabile per requisito; chiave di business `(framework, nome)`), `RequirementStatus`
  (una riga per requisito, creata alla prima valutazione; nome derivato; chiave `requirement`). Un requisito senza stato è «non valutato»: **non entra nella %** e si conta a parte.
  `RiskScenario` (modulo `risk`, `/api/risk/scenarios/`, chiave di business `code` R01…; i fattori di applicabilità del seed hanno `factors_to_verify` finché qualcuno salva a mano lo scenario).
  Modelli normali: `RequirementException` (gruppo omogeneo o sistema, figlia dello stato), `RiskRequirementLink` (diretto/supporto). Eccezioni e mappatura registrano comunque una versione nello storico dell'entità.
  `compliance` dipende da `risk` (settings: `risk` non si spegne finché `compliance` è attivo).
- **Classificazione** Diretto / Supporto / Diretto+Supporto: ricalcolata a ogni modifica della mappatura (da requisito, da scenario o da import); **Trasversale** e **Regola normativa** sono manuali e non vengono toccate.
  Verificato sui seed: il ricalcolo coincide con il file per tutti i 284 requisiti mappati.
- **Conformità** (`compliance/calculations.py`, funzioni pure): % = media pesata degli stati (pesi dal catalogo `requirement_status_weights`); «non applicabile» escluso; obsoleti esclusi; albero Funzione → Categoria → Misura → Punti
  (`GET /api/compliance/tree/`). Vista **Beni ICT** (`/ict-assets/`): requisiti con ambito «sistemi qualificati», eccezioni sui sistemi qualificati e copertura volontaria.
- **Azioni**: dalla scheda requisito si crea un'azione con origine il requisito (anche ricorrente per le regole normative). Un'azione **verificata** non cambia lo stato: compare come proposta nella scheda «Attuazione» e notifica
  (`requirement_proposal`) i responsabili dello stato.
- **Motore**: tipi di campo `ref` (riferimento a un'entità; in lettura `{id, name}`) e `text_list`; hook `before_save`; `business_key` (unicità + chiave di upsert dell'import); `search_fields`; `name_derived`; i nomi di campo riservati
  (`version`, `name`…) sono rifiutati alla registrazione. Import/export: profilo con chiave di business e profilo dedicato `links:risk_requirements` (`rischio, framework, requisito, tipo`).
- **Dati iniziali**: CSV in `compliance/data` (copia di `docs/spec/seed`); `load_initial_grc_data` crea framework, 323 requisiti, 45 scenari e 672 collegamenti (idempotente, non sovrascrive; `--update` riallinea).
  Il `CMD` del backend lo lancia dopo `migrate`. Etichette delle funzioni (Governo, Identificazione, Protezione, Rilevamento, Risposta, Ripristino) solo in interfaccia; categorie e misure si mostrano per codice.
  Versione e data di efficacia dei framework restano da compilare in Amministrazione (non inventate).

## Blocco 3.4 — Rischi: campagne, valutazioni, piano di trattamento
- **Tutto entità** (modulo `risk`): `RiskCampaign` (`RA-2027`, `-2` per più campagne nello stesso anno), `CampaignSystem`, `CampaignGroup`, `RiskAssessment`, `TreatmentPlan` (con revisioni), `TreatmentItem`; le figlie hanno `nav=false`
  (non sono schede del modulo: si usano nella pagina della campagna, `/risk/campaigns/<id>`, percorso a 7 passi). I riferimenti strutturali sono campi `ref`; misure e owner delle righe sono collegamenti (`treatment-item-action`, `treatment-item-organization`).
- **Snapshot** (`scale_snapshot`, al passaggio a «in corso»): scale, fasce, soglia, gruppi, fattori, scala BIA, mappatura BIA→impatto, opzioni di trattamento e priorità delle azioni. Tutti i calcoli leggono lo snapshot, mai i cataloghi correnti.
  `requirements_snapshot` congela lo stato dei requisiti all'invio del piano.
- **Calcoli** (`risk/calculations.py`, funzioni pure): punteggio = probabilità × impatto, impatto = massimo delle dimensioni R/I/D, fascia, soglia (`> soglia`), proposta di gruppo (priorità dei gruppi, residuale senza fattore),
  criticità di riferimento (massimo, per i trasversali il massimo tra i gruppi), impatto proposto dalla mappatura, applicabilità, priorità (residuo attuale ↓, inerente ↓, codice scenario), regole per opzione di trattamento.
  I valori «proposti» si salvano accanto agli effettivi; l'effettivo segue la proposta finché l'analista non lo cambia a mano (gruppo del sistema, applicabilità, impatti, criticità del gruppo, testo dei fattori).
- **Derivati nella stessa versione**: hook `before_save` (`risk/derived.py`). A monte → a valle: sistema → gruppi → valutazioni → righe del piano (`services.batch()` sospende la propagazione nelle operazioni massive).
  Il numero di priorità e la data proposta delle righe si aggiornano senza versionarle. Le **azioni ereditano la priorità** dalla fascia del residuo attuale (`risk_bands.action_priority`: rosso→alta, giallo→media, verde→bassa);
  se un'azione è collegata a più righe vale la più alta; la priorità scelta a mano non si tocca.
- **Stati** (`risk/machines.py`): campagna bozza → in corso → piano inviato → chiusa (avvio, invio e chiusura = `approve`; chiusura solo con piano approvato; chiusa = sola lettura per tutte le entità figlie);
  valutazione da valutare → valutato → rivisto (valutare richiede probabilità e impatti; alla prima valutazione il residuo attuale parte uguale all'inerente); piano bozza → in verifica → sottoposto agli Organi → approvato → superato.
  Il piano è modificabile in bozza e in verifica, bloccato da «sottoposto» in poi. L'invio controlla §5.8 (valutazioni applicabili tutte valutate, righe obbligatorie complete: `GET …/plans/<id>/checks/`),
  congela i requisiti e porta la campagna a «piano inviato». L'approvazione è la **registrazione della delibera** (data, estremi, verbale: `POST …/plans/<id>/register-approval/`); la revisione approvata rende «superate» le precedenti.
  Una nuova revisione (copia di righe, owner e misure) parte da un piano inviato/approvato, solo se non ce n'è già una in lavorazione e la campagna non è chiusa.
- **Altro**: gruppi senza più sistemi inclusi non contano come obbligatori; «copia da campagna precedente» (nuova campagna in corso con gruppi, applicabilità e valutazioni come valori di partenza «da rivedere», da rivalutare);
  «Riacquisisci» dall'Inventario e «riporta i fattori sul Sistema»; «Proponi misure» (requisiti diretti poi di supporto, non attuati o parziali, con l'eccezione del gruppo al posto dello stato GME) crea azioni con origine la riga;
  pannello di supporto della valutazione (minacce, sistemi, requisiti con stato ed eccezione del gruppo; i requisiti PSNC compaiono solo con un Bene ICT nel gruppo o copertura volontaria; privilegi e tipi di operazione se lo scenario ha il flag
  `show_operation_context`, attivo su R16 e R39 nel seed e non cablato nel codice); registro con heatmap (inerente, residuo attuale, atteso); export Excel per fase (`/api/risk/campaigns/<id>/export/<1-2|3|4|5|6|7>/`).
- **Cataloghi nuovi/estesi**: `bia_impact_map` (identità finché non c'è la metodologia BIA), `risk_bands.action_priority`. Il seed dei cataloghi ora aggiunge alle voci esistenti i campi introdotti dopo (senza toccare i valori).
- **Motore**: tipo di campo `json` (sola lettura), flag `nav`, hook `before_delete`, `services.transition(..., data=...)` per transizioni con dati (la delibera), validazione dei duplicati con chiave che include riferimenti nulli.

## Blocco 3.5 — Policy e documenti
- **Entità** (modulo `policies`): `Document` (codice per tipo `POL-001`, `PRO-001`… da contatore e prefisso del catalogo `document_types`; il tipo non si cambia dopo la creazione) e `DocumentVersion` (`nav=false`, chiave `documento + numero`, formato `maggiore.minore`).
  Collegamenti di sistema `document-requirement|process|system|scenario|owner-unit|target-unit` (le unità destinatarie determinano la diffusione).
- **Ciclo di vita sulla versione**: bozza → in revisione → in approvazione → pubblicata → sostituita/ritirata. Una sola versione in lavorazione per documento; il numero deve crescere; note di modifica obbligatorie; in approvazione/pubblicata la versione è bloccata (`entity_locked`).
  `Document.status` è lo specchio (`services.sync_document`): stato della versione in lavorazione, altrimenti «pubblicato»; «ritirato» si imposta sul documento (nota obbligatoria + `approve`) e ritira le versioni pubblicate.
  La versione in vigore (`current_version`) resta la precedente finché la nuova non è pubblicata; alla pubblicazione la precedente diventa «sostituita» e le sue prese visione pendenti sono annullate.
- **Approvazione**: tipo con approvatore «organi» → si **registra la delibera** (`POST /api/policies/versions/<id>/publish/`: data, estremi, verbale; permesso `approve`). Tipo con «responsabile di funzione» → approva in app solo l'utente designato
  (`Transition.allow`: concede la transizione senza il permesso RBAC se l'utente la vede; nessuno, CISO compreso, può sostituirlo). Rifiuto in approvazione → bozza con nota.
- **Testo e confronto**: estrazione asincrona (job `policies.extract_text`, docx con python-docx e pdf con pypdf, con limiti di dimensione/pagine; altri formati si allegano ma non si confrontano). Il testo non è esposto dall'API;
  `GET documents/<id>/compare/?a=&b=` restituisce blocchi uguale/aggiunto/rimosso/modificato (difflib per riga) con le note.
- **Diffusione e presa visione**: alla pubblicazione `distribute` registra la `Distribution` (unità, destinatari, persone non raggiungibili) e crea una `Acknowledgement` per ogni utente attivo delle unità destinatarie e subordinate (Persona → Organizzazione → utente, senza doppioni).
  Il destinatario apre il file da `acknowledgements/<id>/file/` (registra `opened_at`), solo dopo può confermare (`ack_not_opened`). `GET documents/<id>/distribution/` dà % per versione e per unità; `my-acknowledgements/` alimenta «Da leggere».
- **Promemoria** (job giornaliero 07:30): solleciti di presa visione ogni `NotificationSettings.ack_reminder_days` (default 7) finché non letto; revisione in scadenza/scaduta una sola volta per scadenza (riarmati quando la data cambia).
- **Interfaccia**: modulo Policy con schede Documenti e «Da leggere» (scheda virtuale `/policies/to-read`); nella scheda documento le tab Versioni (nuova versione con numero proposto, pubblica con delibera, confronto affiancato) e Diffusione.
- **Motore**: `Transition.allow`; dipendenze `python-docx`, `pypdf`.

## Blocco 3.6 — Motore questionari
- **App `questionnaires`** (infrastruttura, in `SYSTEM_APPS`, API `/api/questionnaires/…`, nessuna voce di menu): entità `questionnaire_template` (codice, uso dal catalogo `questionnaire_usages`), `questionnaire_version`
  (`nav=false`; bozza → pubblicata → ritirata) e `questionnaire_response` (`nav=false`). Seed: i 4 template vuoti di §9.1 (`load_initial_grc_data`, solo se mancano).
- **Struttura = JSON nella versione** (`engine.py`, funzioni pure): sezioni → domande (9 tipi), opzioni con punteggio, peso, `show_if` (`all`/`any` annidabili con `eq|in|contains|gt|lt`), regole di esito (`rules`, valutate per prime), fasce (`bands`) e
  `target` (campo dell'oggetto valutato). Una condizione cita solo domande che precedono; una domanda nascosta vale «senza risposta» anche per quelle successive. In bozza la struttura può essere incompleta; alla pubblicazione si controlla tutto
  (`structure_invalid` + elenco `errors` con percorso). Da «pubblicata» la versione è bloccata (`entity_locked`); una nuova bozza parte dalla struttura dell'ultima emessa, una sola bozza per template.
- **Stesso motore sui due lati**: `frontend/src/components/questionnaires/engine.ts` replica `engine.py`; i casi in `backend/tests/data/questionnaire_cases.json` girano in pytest e con `npm run test:engine` (da lanciare a mano: la build Docker del frontend non vede la cartella `backend`).
- **Risposte**: oggetto valutato generico (`subject_type`/`subject_id`, validato se indicato), risposte JSON validate per tipo anche in bozza (salvataggio automatico con controllo di versione), obbligatorietà solo all'invio e solo per le domande visibili;
  all'invio le risposte nascoste sono scartate e si calcolano punteggio (somma o pesata), massimo ed esito. Stati: in compilazione → inviata → in revisione → approvata | respinta (nota obbligatoria) → riapribile. Commenti del revisore per domanda solo in
  inviata/in revisione e con il permesso `approve`. `GET responses/<id>/form/` dà risposta + struttura (basta poter vedere la risposta: il referente non ha bisogno del permesso sui template).
- **Esito sul campo dell'oggetto**: `services.register_outcome_target(entity, field, fn)`; all'approvazione, se il template dichiara `outcome.target` ed esiste un gestore, l'esito viene scritto (`outcome.applied`). Nessun gestore è registrato nel 3.6: lo fa il 3.7 (Contratti).
- **Import/export JSON** dedicati (`templates/<id>/export/`, `import/` con `dry_run`): formato `grace-questionnaire-template/1`; l'import aggiunge sempre una bozza, non pubblica mai.
- **Interfaccia**: Amministrazione → Questionari (elenco, versioni, editor di sezioni/domande/condizioni a menu/esito con anteprima live, import/export) e pagina `/questionnaires/responses/<id>` con il componente unico `QuestionnaireForm`
  (riusato dal portale fornitori nel 3.7). I profili CSV generici ignorano i campi JSON.
- **Permessi**: risorse `questionnaire_template|version|response`; il CISO ha tutto, il referente tecnico vede/compila solo le proprie risposte (ambito `assigned`).

## Blocco 3.7 — Terze parti e portale fornitori
- **Fornitura = Contratto** (`inventory`): nuovi campi di modello `subject`, `technical_referent`, `supplier_contacts` (JSON validato: max 20, email, lingua it/en), `supply_status`, `supply_classification`, `supply_risk_level`, `next_review_date`, `offboarding_notes`.
  Inizio/fine contratto restano i campi personalizzati già presenti (`start_date`, `end_date`). Cataloghi: `supply_classification` e `supply_risk_level` (CRITICA/ALTA/MEDIA/BASSA, con tono), `assessment_rules`; `assessment_types.template` punta ai codici dei template (3.6).
- **`AssessmentInstance`** (`suppliers`, prefisso ASM, ambito «assegnati» = destinatario o referente tecnico della fornitura). Stati: programmato → inviato → in compilazione → compilato → in revisione → chiuso; respinto (→ in compilazione); annullato.
  **Dopo l'invio lo stato segue la `QuestionnaireResponse`** (`derived._sync` su `on_write`): invio del compilatore → compilato, avvio revisione → in revisione, approvazione con esito → chiuso, rifiuto → respinto. Le azioni dell'assessment pilotano la risposta
  (`machines.py`, transizioni di sistema sulla risposta). «Chiuso» richiede un esito (dalla risposta o scritto a mano). Un'istanza inviata non si elimina, si annulla (con nota).
- **Pianificazione** (`services.run_rules`, job giornaliero `suppliers.daily` alle 06:30: regole → invio dei programmati → solleciti): `on_contract_created` (anche subito alla creazione), `days_before_contract_end`, `periodic` (per classificazione),
  `after_assessment` (anche solo per certi esiti, all'evento di chiusura) e `manual`. Idempotenza con `period_key` (vincolo unico contratto+chiave). Fornitura cessata: nessuna istanza né invio. Senza referente tecnico (o template pubblicato, o destinatario) l'istanza resta «programmata»
  e si avvisa una volta al giorno (CISO e referente, tipo `assessment_blocked`). Solleciti: scadenza vicina e superata (una volta), promemoria ogni N giorni, escalation dopo N giorni al ruolo indicato (`escalation`, obbligatoria). Destinatario «ruolo»: notifica a tutti, la compilazione la prende chi apre per primo (`claim`).
- **Esito → fornitura**: `register_outcome_target('contract', 'supply_classification' | 'supply_risk_level')`; all'approvazione il codice di esito si scrive sul contratto solo se è una voce del catalogo (altrimenti 400 `outcome_value_invalid` e nulla cambia). La chiusura aggiorna `next_review_date`
  (chiusura + mesi della regola periodica che vale per la classificazione) e fa partire le regole `after_assessment`.
- **Viste**: `GET /api/suppliers/supply/` (elenco forniture), `contracts/<id>/overview/` (timeline, sistemi, rischi R24/R27–R30/R41, azioni), `organizations/<id>/summary/` (riepilogo del fornitore), `calendar/`, azioni dall'assessment (`assessments/<id>/actions/`, origine `assessment_instance`).
  Interfaccia: modulo con le schede Forniture · Assessment · Calendario · Fornitori (Organizzazioni di tipo fornitore) e tab «Fornitura», «Compilazione», «Forniture del fornitore» nelle schede dell'Inventario.
- **Portale** (`apps/portal`, API `/api/portal/…`, pagina `/portal/<token>`): isolato dal resto. Le view non usano mai la sessione interna (`authentication_classes = []`) e le API interne ignorano il cookie `grc_portal` (`HttpOnly`, `SameSite=Strict`, path `/api/portal/`).
  Token = 32 byte casuali, **salvato solo come hash**; il link in chiaro viaggia nel job di invio cifrato (`crypto`) e non si può rileggere: per un sollecito o un nuovo ciclo si emette un nuovo token e il precedente decade. Codice monouso a 6 cifre (hash, 10 minuti, 5 tentativi, nuovo invio dopo 60 s),
  sessione breve che scorre entro la scadenza del link (assessment + 7 giorni, configurabili), scritture solo con l'intestazione `X-GRC-Portal`, limitazione di frequenza per IP e per link, registro di ogni accesso nella scheda dell'assessment.
  Il fornitore può citare solo file caricati in quell'assessment; upload: pdf, docx, xlsx, pptx, odt, ods, csv, txt, png, jpg, 10 MB, il contenuto deve corrispondere al tipo (magic bytes, struttura zip). Dopo l'invio sola lettura; «richiedi integrazioni» (respinto → in compilazione) invalida link e sessioni e manda un nuovo link.
- **Esposizione**: `deploy/portal/Caddyfile` + servizio `portal-web` (profilo `portal` di docker-compose) inoltrano solo `/portal/*` e `/api/portal/*` (verificato: tutto il resto 404). Istruzioni in `deploy/portal/README.md`; l'esposizione su Internet resta una decisione di rete.
- **Motore**: `assigned_fields` accetta percorsi (`contract__technical_referent`); i profili CSV ignorano i campi JSON.

## Blocco 3.8 — Incidenti e connettore GLPI
- **Entità** (`incidents`): `Incident` (`INC-0001`) e `IncidentNotification` (`nav=false`, un passo per regime attivo, chiave `incidente + passo`). Campi «di GLPI» (`glpi_id/url/status/category/requester`, `closed_at`) in sola lettura e riscritti a ogni sincronizzazione; titolo e descrizione di un incidente GLPI si cambiano solo in GLPI
  (`glpi_field_readonly`); `occurred_at`/`detected_at` sono modificabili e, ritoccati a mano, finiscono in `glpi_edited` e la sincronizzazione non li sovrascrive più. Campi «di GRaCe» (categoria, gravità, R/I/D, flag di regime, cause, lezioni, collegamenti) non si toccano mai.
  Collegamenti `incident-system|process|contract|organization|scenario|document`. I gruppi omogenei si calcolano (non si salvano) dai sistemi collegati nella campagna in corso; un Bene ICT collegato **propone** il regime PSNC, non lo attiva.
- **Motore**: nuovo tipo di campo `datetime` (ISO 8601, salvato in UTC; senza fuso = `GRC_TIME_ZONE`), usato anche da filtri `f.<campo>__gte|lte` e import CSV.
- **Regimi e scadenze** (catalogo `notification_regimes`, un voce per passo: regime, base `awareness|previous`, ore/mesi, tabella PSNC, avvisi): valori iniziali di §10.4, **da verificare con l'Ufficio legale**. `significant_nis`, `psnc_relevant` (+ tabella 1/2) e `personal_data_breach` attivano NIS, PSNC, GDPR;
  `services.sync_notifications` (a ogni scrittura dell'incidente) crea i passi mancanti, ricalcola quelli ancora «da inviare» (cambia `awareness_at` → cambiano le scadenze; un passo inviato non si ricalcola), mette «non dovuta» automatica ai passi di un regime disattivato e li riattiva se il regime torna attivo
  (una «non dovuta» decisa a mano no). La relazione finale decorre dall'invio della notifica (un mese, fine mese compresa); rimettere «da inviare» un passo azzera la scadenza dei dipendenti.
- **Stati**: incidente nuovo → in valutazione → in gestione → risolto → chiuso (chiudere richiede tutti i passi «inviati» o «non dovuti»; chiuso = sola lettura, riapribile con `approve` e nota); passo da inviare → inviato | non dovuto (nota obbligatoria) → da inviare (`approve` + nota, dati azzerati; resta nello storico).
  Registrazione: `POST /api/incidents/notifications/<id>/register/` (data/ora, protocollo, ricevuta).
- **Countdown**: job `incidents.deadlines` ogni 5 minuti: avviso a metà tempo, a N ore dalla scadenza (per passo) e scadenza superata, una volta ciascuno (tipo obbligatorio `incident_deadline`, a responsabili, CISO, analisti, amministratori). Interfaccia: striscia con il passo più urgente in testa alla scheda,
  tab «Notifiche», elenco «Scadenze di notifica» del modulo; colore e testo sempre insieme (critico se scaduta o sotto 1 h, ambra sotto metà tempo).
- **GLPI** (`glpi.py`, `sync.py`; Amministrazione → GLPI): pull con API v2 e OAuth con grant «password» (GLPI 11 ammette la client credentials solo per l'ambito inventory: servono client ID e secret del client OAuth più un utente GLPI dedicato; tutto cifrato, mai restituito), filtro RSQL, intervallo (job `incidents.glpi_tick` ogni minuto), prima sincronizzazione con finestra in giorni, **mappatura dei campi configurabile** (percorsi con punti: i valori predefiniti sono da verificare su `/api.php/doc`
  della propria istanza), «Prova la connessione» (quanti ticket importerebbe, nulla viene salvato), «Sincronizza ora», registro (nuovi, aggiornati, errori). Deduplica per `glpi_id` (vincolo unico), un ticket malformato non ferma gli altri; un solo avviso `glpi_sync_failed` agli amministratori per episodio.
  Ogni incidente importato avvisa il CISO (`incident_imported`, con i regimi suggeriti dalla categoria). I test usano un client finto e un piccolo server HTTP locale (token, paginazione, filtro, errori).
- **Altro**: creazione manuale e import CSV (profilo `entity:incident`); azioni `azione_incidente` con origine l'incidente. Il flag `personal_data_breach` attiva il GDPR; la violazione collegata nasce nel modulo Privacy (4.3).
  I messaggi a comparsa hanno sempre il pulsante «chiudi» con nome accessibile (`src/notify.ts`).

## Blocco 3.9 — Dashboard
- **App `dashboard`** (sola lettura, nessun modello): `GET /api/dashboard/?widgets=counters,deadlines,risks,compliance&mine=1&unit=<org>&campaign=<id>`. Ogni widget usa `scoping.restrict()` e `user.can()` del modulo sorgente, quindi mostra solo ciò che l'utente potrebbe aprire; un widget non visibile è `null`
  (la pagina mostra solo quelli disponibili). Rischi e conformità si tengono in cache 60 s per utente e filtri; le scadenze mai.
- **Scadenze**: notifiche di incidente aperte con countdown (sempre in cima, solo se ce ne sono), azioni scadute e in scadenza (30 gg; stati attivi come il modulo Task), revisioni di documenti (ritirati esclusi), prese visione mancanti sulla versione in vigore
  (solo con permesso sulle versioni), contratti in scadenza (cessati esclusi; data = campo personalizzato `end_date`), assessment in ritardo. **Rischi**: campagna in corso o scelta, heatmap inerente/attuale/atteso, rischi per fascia e gruppo, top 10 per residuo attuale, avanzamento del piano
  (righe con misure, misure completate/verificate). **Conformità**: % per framework attivo e per funzione, non attuati per categoria, Beni ICT (requisiti per sistemi qualificati, sistemi, eccezioni).
- **Filtri**: «solo miei» (azioni assegnate, referente/destinatario, responsabile, owner; per i rischi limita le misure del piano; non si applica alla conformità) e articolazione con le subordinate (azioni, documenti, stati dei requisiti, sistemi; **non** ai rischi né a contratti/incidenti/assessment, che non hanno
  un legame con le unità: il widget lo dice). Stato nell'indirizzo (`mine`, `unit`, `campaign`) e nelle preferenze del browser, che tengono anche i widget nascosti.
- **«Ogni elemento apre la lista filtrata»**: gli elenchi del motore leggono dall'indirizzo `f.<campo>[__in|__gte|__lte]`, `assigned_to`, `responsible`, `connected_to` e il nuovo `unit_id` (articolazione e subordinate, 400 se l'entità non ha unità); un riquadro «Filtri dal link» li mostra e li toglie.
- **Interfaccia**: pagina a schede con colore sempre accompagnato da testo; i pulsanti di scelta dei widget usano un Popover (un Menu senza voci di menu non è accessibile).

## Blocco 4.1 — Audit
- **Entità** (`audit`): `AuditProgram` (uno per anno; bozza → approvato con `approve` → chiuso), `Audit` (`AUD-AAAA-nn`, progressivo per anno da un contatore; l'anno viene da inizio previsto, poi dall'anno del programma, poi da oggi; tipo interno / verifica esterna / audit su fornitore; auditor interni = responsabili, esterni = elenco di testi),
  `AuditChecklistItem` (`nav=false`), `Finding` (`FND-0001`, articolazione responsabile = collegamento `finding-organization` per l'ambito dati) e `InspectionRequest` (`nav=false`, solo audit esterni). Collegamenti `audit-framework|requirement|process|system|contract|organization`, `finding-requirement`, `finding-organization`.
- **Stati**: audit pianificato → in corso (data di inizio) → rapporto → chiuso (`approve`; richiede il rapporto e i rilievi oppure «nessun rilievo» con motivazione, mai entrambi; chiuso = sola lettura). Rilievo aperto → in rimedio → chiuso: le non conformità (maggiore/minore) chiudono solo con almeno un'azione `rimedio_audit` e tutte le azioni
  verificate (le annullate non contano); osservazioni e opportunità si chiudono con nota anche senza azioni; riaprire un rilievo chiuso è un'approvazione. Il rilievo segue le sue azioni (`derived._action_after_write`): la prima azione lo porta in rimedio, un'azione nuova o riaperta riporta in rimedio un rilievo chiuso.
- **Checklist**: `generate-checklist` crea le voci mancanti (chiave `req:<id>` o `tpl:<template>:<domanda>`, quindi idempotente) da requisiti (framework / funzione / categoria, oppure i requisiti collegati come ambito) o da un template di questionario con uso «audit» pubblicato; esiti conforme / non conforme / osservazione / non verificato,
  note ed evidenze; bloccata da «rapporto» in poi. **Proposta sul requisito**: un rilievo maggiore/minore notifica i responsabili dello stato del requisito (`requirement_proposal`, una sola volta per requisito) di valutare «non attuato» / «parzialmente attuato»; lo stato non cambia da solo.
- **Altro**: export Excel del rapporto (`audits/<id>/export/`: testata, checklist, rilievi con azioni, richieste); azioni dal rilievo (`findings/<id>/actions/`, scadenza predefinita = quella del rilievo); riepiloghi `audits/<id>/overview/` e `findings/<id>/overview/`; la Dashboard mostra rilievi aperti, scaduti e in scadenza.
- **Permessi**: l'Auditor scrive in tutto il modulo ma non approva (programma e chiusura audit sono del CISO); gli altri ruoli leggono. L'indipendenza dell'auditor sulle azioni non è imposta oltre alla regola esistente (assegnatario ≠ verificatore).

## Blocco 4.3 — Privacy
- **Entità** (`privacy`): `ProcessingActivity` (`TRT-nnn`, registro art. 30: ruolo, finalità, base giuridica, interessati, categorie particolari con condizione art. 9, destinatari, trasferimenti extra UE con garanzie, conservazione, DPIA necessaria, revisione periodica), `Dpia` (`DPIA-nnn`, nome derivato dal trattamento), `DpiaRisk` (`nav=false`),
  `DataBreach` (`DBR-nnn`, un solo registro per incidente: vincolo unico) e `DataSubjectRequest` (`RIC-nnn`). Collegamenti `processing-data|process|system|contract|art28|requirement|document|organization`, `breach-processing`, `request-processing`.
- **Cataloghi** (valori iniziali = enumerazioni GDPR artt. 6 e 9, **da validare con il consulente legale**): `legal_bases`, `art9_conditions`, `data_subject_categories`, `dpia_levels` (probabilità e gravità 1–4), `dpia_bands` (Basso 1–3, Medio 4–6, Alto 8–9, Molto alto 12–16).
- **Ruolo `dpo`** (DPO / Privacy): scrive e approva nel modulo privacy, legge ed esporta il resto.
- **Coerenza del trattamento** (`processing/<id>/checks/`): condizione art. 9 mancante, trasferimento extra UE senza garanzie, responsabile esterno senza nomina art. 28 nel contratto, DPIA necessaria ma assente, base giuridica mancante, revisione scaduta. Job `privacy.reminders` (ogni giorno 07:15): revisioni in scadenza/scadute e scadenze delle richieste, una volta ciascuna.
- **DPIA**: bozza → parere del DPO → conclusa (`approve`; richiede rischi, parere con data ed esito, esito finale, residuo valutato su tutti i rischi, questionario collegato approvato). Punteggio = probabilità × gravità; il residuo non può superare l'inerente; conclusa = sola lettura. Questionario da template pubblicato (`dpias/<id>/questionnaire/`) e misure come azioni (`dpias/<id>/actions/`).
- **Violazioni**: un incidente con `personal_data_breach` crea la violazione «rilevata» (trattamento candidato dai sistemi dell'incidente; avviso a DPO e CISO, tipo obbligatorio `breach_detected`); flag tolto → «non pertinente» con nota se ancora rilevata/in valutazione (mai cancellata), se già trattata solo avviso. Stati rilevata → in valutazione → notificata | non notificata → chiusa (`approve`);
  la decisione deve essere coerente con il livello di rischio e con motivazione; notificata/non notificata riflettono il passo GDPR dell'incidente (inviato / non dovuto). Il countdown è quello dell'incidente. Registro annuale con export Excel (`breach-register/export/`).
- **Richieste degli interessati**: scadenza = ricezione + 1 mese (fine mese compresa), una sola proroga motivata fino a +2 mesi (`requests/<id>/extend/`); si conservano solo riferimento e canale (nessun documento d'identità); identità verificata = flag + data + verificatore; evasa richiede identità e riscontro, rifiutata richiede motivo e nota.
- **Interfaccia**: pannelli per scheda (`PrivacyPanels.tsx`), tab «Registro violazioni» del modulo, collegamento alla violazione nella scheda incidente, contatori e scadenze in Dashboard. La scheda DPIA ha il tab «Valutazione» (non «DPIA»: collide con il tab del modulo).

## Blocco 4.4 — Workflow builder
- **Principio**: il codice resta lo scheletro (stati, transizioni, guard ed effetti in `*/machines.py`); il builder aggiunge una **sovrapposizione** (`WorkflowOverride`, una riga per transizione; esiste solo se differisce dal codice). Non si aggiungono né si tolgono stati o transizioni: molta logica (hook, dashboard, scadenze) dipende dai nomi degli stati.
- **Motore** (`core/statemachine.py`): `Overlay` fornito da `apps/workflows/runtime.py` (registrato in `WorkflowsConfig.ready` con `set_overlay_provider`); `apply_overlays` costruisce la macchina effettiva con cache di 5 s per processo, invalidata subito a ogni salvataggio. Senza override la macchina è identica a quella in codice (test di regressione).
  Regole di fusione: il permesso può solo **salire** (`transition` → `approve`), la nota obbligatoria solo diventare obbligatoria, guard ed effetti in codice restano sempre eseguiti (quelli dichiarativi si **aggiungono**, in coda), `allow` si somma in OR. Si disattivano solo le transizioni in `OPTIONAL_TRANSITIONS` (elenco unico: riaperture, ritorni indietro, sospensione).
- **Regole dichiarative** (elenco chiuso, nessun codice dell'utente): campi obbligatori (`workflow_field_required`), separazione dei compiti (esecutore ≠ creatore / ≠ un responsabile; non vale per le transizioni di sistema), approvatori designati (ruoli o utente in un campo `user`, devono comunque vedere l'elemento), etichetta del pulsante, effetti `notify` (tipo `state_change`) e `create_action` (azione con origine l'elemento; testo in italiano); segnaposto `{code} {name} {state} {user}`. Un effetto che fallisce è registrato nel log e **non blocca** la transizione.
- **Etichette degli stati** (`WorkflowStateLabel`): servono a tutta l'interfaccia, quindi `GET /api/workflows/labels/` è leggibile da ogni utente; `src/stateLabels.ts` le applica alle traduzioni (`states.<entità>.<stato>`) e ripristina gli originali se vengono tolte.
- **API** (solo amministratori, tranne `labels/`): `machines/`, `machines/<entità>/`, `machines/<entità>/transitions/<chiave>/` (PUT/DELETE; chiave = «origini>destinazione», URL-encoded), `…/labels/`, `…/history/`, `export/`, `import/` (sostituisce tutto, atomico). Storico in `Revision` (`entity_type = "workflow:<entità>"`). I limiti sono nel server (`services.clean_override`), non nell'interfaccia.
- **Controlli di coerenza** (`services.issues`): stato non più raggiungibile o diventato finale = avviso. Gli elementi già in corso non cambiano stato; le regole valgono dalla prossima transizione.
- **Interfaccia**: modulo Workflow (solo amministratori): scelta del ciclo di vita, diagramma SVG a colonne (complemento dell'elenco), elenco delle transizioni con regole e lucchetto «controlli nel codice», editor in Drawer con anteprima in parole, etichette degli stati, storico, esporta/importa JSON.
- **Da sapere**: più processi vedono una modifica entro 5 s; le azioni create dagli effetti hanno il titolo in italiano; la separazione dei compiti vale anche per l'amministratore (con un solo utente blocca la transizione).

## Blocco 4.2a — Attività e servizi, criticità dei sistemi, livelli di mitigazione (spec 1.1, §12.2 e §12.6)
- **Processo → Attività e servizi senza perdere nulla**: restano chiave di entità `process`, modello `Process`, codici `PRC-###`, nomi dei collegamenti, storico e permessi per ruolo (nessuna riscrittura di dati). Cambiano etichette IT/EN e URL: l'API canonica è `/api/inventory/activities/`, `processes/` resta come **alias** (`EntitySpec.aliases`, esposti in `/api/meta`; il frontend reindirizza i vecchi indirizzi). Le etichette dei collegamenti (`Processi` → `Attività e servizi`, `Sotto-processi` → `Livelli inferiori`…) si riallineano da sole a `migrate`.
- **Migrazione** `inventory.0006/0007`: nuovi campi (nessuno obbligatorio) + dati: stato «attiva», livello/foglia/padre ricavati da `process-children` (con più padri vale il primo per codice), `owner_unit` copiata da `process-organization` solo se ce n'è una. I valori provvisori `bia_criticality`/`nis_categorization` restano. Le anomalie (profondità > 3, più padri, foglie senza area) non bloccano: le elenca `GET /api/bcm/activities/hierarchy-report/` (base del report «Coerenza BIA», 4.2b).
- **Gerarchia** (`inventory/activities.py`): `level`, `is_leaf`, `parent` calcolati dagli hook sui collegamenti; massimo 3 livelli e un solo padre si impongono **sulle modifiche** (`activity_max_depth`, `activity_single_parent`). `owner_unit` (obbligatoria alla convalida BIA, non al salvataggio; solo articolazioni interne, non fornitori) alimenta `process-organization`, così l'ambito dati «mia articolazione» non cambia; il responsabile di default è il primo responsabile dell'articolazione.
- **Valori BIA sull'attività** (`rto_*`, `rpo`, fasce critiche, tabella d'impatto, macro-aree, normative, `bia_source`): `editable=False`, scritti solo dalla chiusura di una campagna (4.2b). Sui nodi non foglia sono **aggregati** (`bcm/derived.recompute_nodes`: minimo di RTO/RPO, massimo per fascia, unioni) a ogni modifica della gerarchia o dei valori; `own_criticality` = Tabella 1 sull'RTO di riferimento. Durate in minuti (`FieldSpec.unit="minutes"`: la UI le chiede in giorni/ore/minuti con `DurationField`).
- **Criticità del sistema** (`bcm/calculations.py`, funzioni pure): RTO minimo → Tabella 1 → +1 se serve più attività → +1 se ha normative specifiche → massimo Alto, con dettaglio salvato in `bia_detail` e mostrato in «Come è calcolata». **Il valore ufficiale (`bia_criticality_source = "bia"`) si scrive solo alla chiusura di una campagna** (`bcm.services.apply_official`); prima vale la regola provvisoria (massimo delle criticità dei processi, fonte `computed`) e, quando i collegamenti cambiano, `GET /api/bcm/systems/<id>/bia/` mostra l'anteprima «secondo la BIA vigente». Dopo la prima chiusura l'hook provvisorio non tocca più i sistemi con fonte `bia`.
- **Qualificazioni regolamentari**: ogni voce del catalogo ha `rule` (`all`/`any`, seed `all`, §20.1ter) e i suoi criteri nel catalogo `regulatory_qualification_criteria`; `System.qualification_details` = {qualificazione: criteri spuntati, motivazione, riferimento e data del Modello dei Beni ICT}. Il vincolo (criteri che soddisfano la regola + motivazione) vale per le **nuove assegnazioni e modifiche**; i dati storici senza dettagli non bloccano e compaiono come «criteri non dichiarati». Gli **import** (`hooks.importing()`) non applicano il vincolo: il file non porta i dettagli, si completano da interfaccia.
- **Categoria di rilevanza e livelli di mitigazione**: categoria del sistema = la più alta tra le macro-aree delle attività servite (categoria dell'associazione, altrimenti quella predefinita della macro-area); il livello minimo viene dal catalogo `relevance_categories` (categoria → livello massimo, cumulativi); `mitigation_level_applied` parte dal minimo, **si può solo alzare** e serve una motivazione (`mitigation_level_below_minimum`, `mitigation_rationale_required`); se il minimo sale oltre l'applicato, l'applicato lo segue. `Requirement.mitigation_level` + `applicability_conditions`: un requisito si applica a un sistema se `livello ≤ applicato` (e, per l'ambito «sistemi qualificati», se il sistema ha la qualificazione). `GET /api/compliance/mitigation/` (matrice sistemi × livelli) e `…/mitigation/<sistema>/` (elenco con stato GME ed eccezione); vista «Livelli di mitigazione» nella pagina dei Requisiti.
- **Cataloghi nuovi** (seed da §18.2, nessun valore inventato): fasce di indisponibilità (con validazione senza sovrapposizioni), Tabella 1 (`rto_criticality`), livelli di mitigazione, categorie di rilevanza, criteri delle qualificazioni, tipi di piano e di test; **vuoti, da importare**: macro-aree ACN e normative specifiche (§20.1). La periodicità di test dei tipi di piano non è nella specifica: resta da definire. Testi d'aiuto della scala BIA da §12.5 (migrazione `catalogs.0002`).
- **Punti aperti di §20 (struttura pronta, valori no)**: 1 macro-aree/normative (cataloghi vuoti, import già disponibile); 1bis requisiti con livello L1–L4 (campi, applicabilità e matrice pronti, nessun livello popolato); 1ter regola delle qualificazioni (seed `all`, configurabile); 1quater RTO su fasce miste → 4.2d.

## Blocco 4.2b — Campagne BIA (spec 1.1, §12.3–12.8)
- **Entità** (`bcm`): `BiaCampaign` (codice `BIA-AAAA`, `-2`… se più campagne nello stesso anno; nome derivato dal codice; coordinatore, scadenza, perimetro all'avvio), `BiaRecord` (`nav=False`: una per attività foglia per campagna; area responsabile con collegamento `bia-record-organization` per l'ambito «mia articolazione»; sistemi di supporto = collegamento `bia-record-system`) e `BiaSystemResult` (riga congelata per sistema alla chiusura, con dettaglio del calcolo).
- **Stati** (`bcm/machines.py`): campagna bozza → in corso → chiusa (entrambe `approve`: solo il coordinatore; avvio richiede coordinatore e nessun'altra campagna in corso, chiusura richiede tutte le schede convalidate); scheda da compilare → in compilazione (**automatica alla prima modifica**) → convalidata (guard di §15 + ambito: il responsabile d'area convalida solo la propria articolazione, perché `transition` non è scopata dall'RBAC) → riaperta solo dal coordinatore con nota. Una scheda convalidata o di una campagna chiusa è in sola lettura (`entity_locked`).
- **Avvio** (`campaigns.start`): snapshot delle attività foglia attive e una scheda per ciascuna, precompilata dai valori dell'attività (= ultima campagna chiusa) e con i sistemi suggeriti dai livelli superiori. **Durante la campagna** (`reactions.py`): le foglie nuove entrano da sole; una foglia con scheda che diventa nodo ha la scheda **solo storica** (`superseded`) e i figli ricevono la loro, precompilata dal padre; un'attività dismessa esce dal perimetro; le attività con schede non si cancellano.
- **Scheda** (`records.py`, `calculations.py`): fasce orarie critiche validate nella struttura (giorni, orari anche a cavallo della mezzanotte, periodo dell'anno, RTO); RTO di riferimento = RTO unico oppure minimo delle fasce; proposta d'impatto, regole di modifica (da `k` Alto fisso; prima solo aumenti fino a Medio-alto; mai decrescente) e **adattamento al cambio di RTO** che conserva gli aumenti manuali ancora validi e avvisa per gli altri (casi della procedura nei test). Convalida: area, RTO (e motivazione per fascia, RTO fuori fascia obbligatorio se i livelli non sono omogenei), RPO ≥ 5 min, tabella valida, almeno una macro-area **solo se il catalogo ne ha** (§20.1). Il giorno di una fascia è quello di **inizio**.
- **Chiusura** (`campaigns.close`, nello stesso transaction): scrive i valori sulle attività (con `bia_source`), riallinea i collegamenti sistema↔attività alle schede, aggrega i nodi, ricalcola rilevanza e criticità ufficiale dei sistemi, congela le righe di §12.6ter, notifica coordinatore e responsabili e **segna `to_review`** nei sistemi delle campagne di rischio aperte la cui criticità è cambiata («Nuova BIA disponibile: riacquisisci»; `reacquire_system` lo azzera; il banner usa `phases.systems.to_review`).
- **API** (`/api/bcm/`): `campaigns/<id>/overview|activities|systems|coherence|export`, `records/<id>/preview|system-suggestions` (anteprima del server mentre si compila, nulla viene salvato), `coherence/`, `dependencies/<system|supplier|site>/<id>/`, `activities/macro-areas/export/`. Export Excel: matrice d'impatto per area (righe = attività su 3 livelli, colonne = fasce), schede, e foglio «Sistemi» con le 9 intestazioni di §12.6ter **esatte** (più una prima colonna col sistema).
- **Coerenza** (`analysis.coherence`, registro estendibile con `register_check`, che 4.2c userà per piani e test): ripristino garantito > RTO minimo, RPO garantito > RPO minimo, RTO fuori fascia < RTO di una fascia, foglia/scheda senza sistemi, qualificazioni senza criteri dichiarati; mai bloccanti.
- **Dipendenze a cascata**: sistema → attività servite; fornitore → contratti → sistemi; sede → hardware (e sottocomponenti) → sistemi; ordinate per RTO, con «ora in fascia critica» (`window_covers`, fuso del server).
- **Interfaccia**: pagina campagna (`/bcm/campaigns/<id>`: avanzamento per area, schede, sistemi, coerenza), editor di scheda con fasce, tabella d'impatto con anteprima server e sistemi di supporto, tab «Dipendenze» in Sistema, Fornitore e Sede, tab «Coerenza» del modulo. Solleciti giornalieri alla scadenza (`campaigns.reminders`, una volta ciascuno a 7 giorni e a scadenza superata).
- **Permessi**: CISO tutto; analista lettura/scrittura sul modulo; ruolo `owner` modifica e convalida le schede **della propria articolazione** (`bia_record`, ambito unit).

## Blocco 4.2c — Piani di continuità e test di ripristino (spec 1.1, §12.9–12.10)
- **Entità** (`bcm`): `ContinuityPlan` (`PCO-###`; tipo, **documento** del piano, strategie, criteri di attivazione, escalation, team = [{persona, ruolo}], periodicità, ultimo/prossimo test, stato), `ContinuityTestProgram` (uno per anno, nome derivato), `ContinuityTest` (`TST-AAAA-nn` per anno; tipo, date, esito complessivo, report, stato) e `ContinuityTestItem` (`nav=False`). Collegamenti `plan-process|system|site`, `test-plan|system|process|person`.
- **Vigenza**: un piano è «vigente» se il suo documento ha una versione **pubblicata in vigore** (`current_version`) e non è ritirato: una revisione in corso non toglie la vigenza. Lo stato si riallinea quando il documento cambia (`policies.sync_document` emette l'evento `sync`, raccolto da `bcm.reactions`). Il tipo di documento non è imposto (nessun valore di business cablato).
- **Date dei test**: prossimo test = ultimo test + periodicità (quella del piano, altrimenti quella del tipo di piano — da definire: la specifica non la dà; il seed non la imposta). Un test eseguito aggiorna `last_test_date`/`next_test_date` dei piani in ambito; il promemoria si riarma alla nuova scadenza.
- **Voci del test**: nascono dall'ambito (sistemi e attività collegati) con gli obiettivi dalla BIA (sistema: RTO/RPO minimi delle attività servite); cambiando l'ambito si tolgono solo le voci senza risultati. Non si creano a mano.
- **Stati** (`machines.py`): pianificato → in esecuzione → eseguito → chiuso (`approve`); annullato (nota). *Eseguito* richiede data (non futura), esito complessivo e, per ogni voce, esito e tempo di ripristino. *Chiuso* richiede **«rilievi gestiti»**: se l'esito non è «superato» o una voce è fallita, almeno un'azione `rimedio_test` collegata al test (non si pretende che sia già completata: sarebbe un test che non si chiude finché dura il rimedio — interpretazione da confermare).
- **Proposte** (`tests/<id>/overview` → `proposals`, `apply-proposals`): dai valori misurati, `recovery_time_guaranteed` e `rpo_guaranteed` dei sistemi. **Non si applicano da sole**: servono conferma e il permesso di modifica sul sistema.
- **Programma annuale**: elenco dei piani vigenti mai testati o con prossimo test entro l'anno e non ancora pianificati; «Pianifica» crea il test con ambito preso dal piano.
- **Copertura e coerenza**: un'attività è coperta se lei **o un livello superiore** è collegata a un piano vigente (interpretazione: un piano su un servizio copre i suoi sotto-livelli). «Critica» = criticità propria tra i due livelli più alti della scala. Nuovi avvisi nel report «Coerenza BIA» (`register_check`): attività critica senza piano, test del piano scaduto, ultimo test con ripristino misurato oltre l'RTO.
- **Promemoria** (job giornaliero `bcm.test_reminders`, 07:50): piani da testare (entro 30 giorni o scaduti) e test pianificati a 7 giorni, una volta ciascuno, ai responsabili o, in mancanza, al CISO.
- **Interfaccia**: tab del modulo Piani / Programmi / Test / Copertura / Coerenza; schede «Piano» (vigenza, test, obiettivi BIA, team), «Esecuzione» (risultati per voce, rilievi → azioni, proposte) e «Calendario e proposte».

## Blocco 4.2d — Incidenti oltre l'RTO, dashboard, notifiche (spec 1.1, §10.5)
- **`IncidentActivityImpact`** (`incidents`, `nav=False`): attività o servizio reso indisponibile da un incidente (`outage_start`, `outage_end` vuota = in corso, note) con campi **calcolati** `applicable_rto`, `rto_basis`, `rto_breach_at`, `rto_breached`. `rto_breach_at` = inizio + RTO applicabile; superato se (in corso) è passato o (concluso) la durata supera l'RTO. Un incidente chiuso non si tocca.
- **RTO applicabile** (`bcm/calculations.applicable_rto`, funzione pura, **regola prudenziale = punto aperto §20.1quater**, isolata in un solo punto): con SL omogenei l'RTO unico; altrimenti il **minimo** tra gli RTO delle fasce critiche che l'intervallo tocca (giorno e periodo dell'anno di *inizio* della fascia, fasce a cavallo della mezzanotte, estremi inclusi) e l'RTO fuori fascia se l'intervallo tocca anche orari scoperti. In corso, l'RTO si **riallinea** (può scendere quando l'indisponibilità raggiunge una fascia più stretta). Il dettaglio (fasce toccate, fuori fascia) è salvato in `rto_basis`.
- **Proposta, mai applicazione automatica**: al superamento `Incident.rto_proposal` = `{proposal: {attività, RTO, momento, conoscenza proposta = max(rilevato, superamento), motivazione}, dismissed: [...]}`; `POST incidents/<id>/rto-proposal/ {action: apply|dismiss}`. **Conferma** → `significant_nis = true`, motivazione e `awareness_at` proposti (da lì parte il countdown NIS del regime); **scarta** → non si ripropone per la stessa indisponibilità. Nessuna proposta se l'incidente è già significativo.
- **Avvisi**: job `incidents.rto_watch` ogni 5 minuti sulle indisponibilità in corso: avviso 30 minuti prima («Superamento RTO tra N minuti», una volta) e al superamento (una volta per attività); tipo obbligatorio `rto_breach`. Destinatari: quelli dell'incidente (`services.recipients`).
- **Proposte di attività** dai sistemi coinvolti (`incidents/<id>/impact-suggestions/`, dipendenze a cascata, per RTO crescente, escluse quelle già registrate). Con il modulo Continuità spento non ci sono proposte (il calcolo dell'RTO non dipende dalle sue tabelle).
- **Dashboard**: contatori «Schede BIA da convalidare» e «Piani di continuità da testare»; scadenze «Campagna BIA in scadenza» (con schede da convalidare/totali), «Piani da testare» e «Test pianificati» (30 giorni). Interfaccia: sezione «Attività e servizi impattati» nel tab Notifiche dell'incidente, con countdown colorato **e** testuale e banner della proposta.
- **Chiusura del blocco 4.2**: restano **da fornire dal responsabile** i valori dei punti aperti §20.1 (macro-aree ACN, normative specifiche), §20.1bis (requisiti con livello L1–L4); da confermare §20.1ter (regola delle qualificazioni, seed `tutti`) e §20.1quater (RTO su fasce miste, qui prudenziale); da definire la periodicità di test dei tipi di piano.

### Dati iniziali forniti dopo la 4.2 (23/12/2026)
- **Macro-aree ACN** (8, catalogo `nis_macro_areas`): Monitoraggio e controllo; Produzione di beni e servizi – Energia elettrica; Ricerca, sviluppo e progettazione; Gestione finanziaria; Gestione dei clienti; Gestione delle risorse umane; Comunicazione e marketing; Gestione amministrativa. La **categoria di rilevanza predefinita non è stata indicata**: è vuota e si imposta nel catalogo o sulla singola attività (finché è vuota, la categoria e il livello di mitigazione dei sistemi non si calcolano). I testi EN sono una traduzione nostra. Con il catalogo popolato il controllo «almeno una macro-area» alla convalida della scheda BIA è ora **attivo**.
- **Normative specifiche**: `NIS2` e `PSNC` (riferimenti presi dalla specifica: d.lgs. 138/2024; DPCM 131/2020 e 81/2021). Ogni attività che ne porta una fa salire di un livello la criticità dei sistemi serviti.
- **Livelli di mitigazione L1–L4** (`seed/livelli_mitigazione_nis.csv`): i 195 requisiti dell'Excel «Check misure» coincidono **esattamente** (codice e testo) con quelli NIS già caricati, quindi non c'è un framework separato: si imposta solo `mitigation_level` (L1 = 76, L2 = 15, L3 = 82, L4 = 22). Lo fa `load_initial_grc_data` (anche all'avvio del container): imposta il livello solo se manca, `--update` riallinea al file. Il file porta anche «ambito politiche» (a–p), **non ancora usato**, e «procedura» (vedi sotto).
- **Procedura documentata** (colonna «Proc.» = «procedura documentata», confermato dal responsabile): `Requirement.requires_procedure` (75 requisiti NIS su 195). Il requisito è **coperto** da un documento collegato con `document-requirement` ("Requisiti soddisfatti" dalla scheda del documento) di un tipo marcato `is_procedure` nel catalogo *Tipi di documento* (seed: solo «Procedura», modificabile) con una **versione pubblicata in vigore**. Stati: `missing` (nessuna procedura collegata; una politica non conta), `draft` (procedura collegata ma non in vigore), `current`. Si vede nella scheda «Attuazione» del requisito e nella vista «Procedure» della pagina dei Requisiti (`GET /api/compliance/procedures/`: conteggi e righe). Il file si applica **una volta per requisito** (migrazione `compliance.0004` per i database esistenti; `load_initial_grc_data` al primo caricamento): un valore cambiato a mano non viene ripristinato, `--update` riallinea al file.

