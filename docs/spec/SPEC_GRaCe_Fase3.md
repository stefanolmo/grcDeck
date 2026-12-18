# GRaCe — Specifica funzionale e di modello dati (Fase 3 e successive)

> **Destinatario:** sessione di Claude Code che sviluppa GRaCe (repository `grcDeck/`).
> **Versione:** 1.0 — 18/12/2026
> **Stato:** approvata dal responsabile di progetto, salvo i punti elencati in §20 "Punti aperti".

---

## 0. Come usare questo documento

1. **Prima di scrivere codice** leggi `CLAUDE.md`, `docs/ARCHITECTURE.md` e il codice di `apps/entities/` (motore di entità), `apps/accounts/rbac.py`, `apps/inventory/`. Questa specifica dà per scontato che tu conosca quei meccanismi e chiede di **riusarli**, non di affiancarne di nuovi.
2. Copia questa cartella nel repository come `docs/spec/` (spec, `seed/`, `riferimenti/`). I file in `seed/` sono i dati iniziali da caricare; quelli in `riferimenti/` sono estratti della procedura interna di analisi dei rischi (immagini) e la matrice originale: consultali quando un dettaglio qui non è chiaro.
3. Sviluppa nell'**ordine di §19**, un blocco alla volta. Per ogni blocco: migrazioni → servizi → API → UI → traduzioni IT/EN → test. Aggiorna `docs/ARCHITECTURE.md` alla fine di ogni blocco.
4. Dove questa specifica lascia una scelta tecnica a te, motivala in `docs/ARCHITECTURE.md`. Dove una regola funzionale è ambigua, **chiedi** invece di inventare.
5. Lingua: interfaccia IT/EN (i18next già presente); nomi di modelli, campi e API in **inglese**; testi dei cataloghi in italiano (campo EN facoltativo dove indicato).

### Convenzioni usate qui
- `Entità` = modello costruito sul motore di entità (EntityBase + registry): eredita automaticamente ID incrementale, campi personalizzati, collegamenti N:N, storico (Revision) con blocco ottimistico, allegati, responsabili, ricerca globale, permessi per risorsa/azione, scheda Dettagli/Relazioni/Storico.
- `Catalogo` = dato di configurazione gestito da **Amministrazione**, importabile/esportabile (§3.2).
- **Collegamento** = `Connection` del motore (N:N, navigabile nella mappa relazioni). **Riferimento** = FK/relazione strutturale (parte-di, con attributi propri, o necessaria ai calcoli).
  Regola: usa un *Riferimento* quando la relazione ha attributi, entra in un calcolo o definisce una composizione (es. valutazione → campagna); usa un *Collegamento* per le relazioni di contesto navigabili (es. sistema ↔ processo). Le relazioni strutturali devono comunque comparire nel tab **Relazioni** e nella **mappa** (in sola lettura se non modificabili lì).
- Codici visibili: prefisso + contatore (`Counter` del motore), es. `SYS-001`, `AZ-0001`.

---

## 1. Visione d'insieme

GRaCe supporta il ciclo di gestione del rischio e della conformità del GME rispetto a **NIS 2 (misure ACN)** e **Perimetro di Sicurezza Nazionale Cibernetica (PSNC)**, con una struttura aperta ad altri framework.

Il cuore è la **procedura interna di analisi dei rischi** in 7 fasi (vedi `riferimenti/01_fasi_procedura.png`):

1. identificazione dei sistemi informativi e di rete;
2. acquisizione degli esiti delle altre valutazioni (criticità BIA, categorizzazione attività/servizi, qualificazioni regolamentari);
3. rilevazione dei fattori di contesto;
4. assegnazione dei sistemi ai gruppi omogenei;
5. identificazione dei rischi;
6. analisi e ponderazione dei rischi;
7. trattamento dei rischi (piano approvato dagli Organi di amministrazione e direttivi).

L'analisi è svolta **a livello di gruppo omogeneo** per ridurre le duplicazioni.

### 1.1 Mappa dei moduli e dei collegamenti principali

```mermaid
flowchart LR
  subgraph INV[Inventario]
    SYS[Sistema SYS-xxx]
    HW[Hardware]; SW[Software]; NET[Reti]; DAT[Dati]
    PRC[Processi]; ORG[Organizzazione<br/>reparti/funzioni/fornitori]; CTR[Contratti = forniture]; PER[Persone]
  end
  SYS -- componenti --> HW & SW & NET & DAT
  SYS -- supporta --> PRC
  SYS -- gestito da --> ORG
  CTR -- riguarda --> SYS
  BIA[Continuità: BIA] -- criticità --> PRC
  PRC -. criticità max .-> SYS

  subgraph RSK[Rischi]
    CAT[Catalogo rischi R01..]
    CMP[Campagna]
    CGRP[Gruppo nella campagna]
    ASS[Valutazione]
    PLN[Piano di trattamento]
    ITM[Riga del piano]
  end
  CMP --> CGRP --> ASS
  SYS -- snapshot --> CMP
  CAT --> ASS
  ASS --> ITM --> PLN

  subgraph CMPL[Controlli e framework]
    FW[Framework NIS/PSNC]; REQ[Requisito]; ST[Stato attuazione + eccezioni]
  end
  FW --> REQ --> ST
  CAT -- diretto/supporto --> REQ

  ACT[Azione AZ-xxxx]
  ITM -- misure ulteriori --> ACT
  REQ -- proposta misura --> ACT
  FND[Rilievo audit] --> ACT
  INC[Incidente] --> ACT
  ASM[Assessment fornitura] --> ACT

  DOC[Documento/Policy] -- soddisfa --> REQ
  CTR --> ASM
  INC -- coinvolge --> SYS
  INC -- breach --> DBR[Data breach]
  TRT[Trattamento GDPR] --> DAT & PRC & SYS
```

---

## 2. Principi architetturali (validi per tutti i moduli)

1. **Motore di entità ovunque.** Ogni nuovo oggetto di business è un'Entità registrata nel registry, scritta solo tramite `services` (unico punto di scrittura). Niente scritture dirette sui modelli dalle view.
2. **Collegamenti di sistema in `defaults.py`.** Ogni nuovo collegamento elencato in questa specifica va aggiunto come collegamento di sistema (non eliminabile da Amministrazione), con etichette IT/EN e cardinalità.
3. **Cataloghi configurabili.** Tutto ciò che è "tabella di valori" (scale, gruppi, fattori, tipi, scadenze normative…) è un Catalogo in Amministrazione, con seed iniziale (§18). Nessun valore di business cablato nel codice: il codice legge i cataloghi.
4. **Calcoli lato server, deterministici e testati.** Punteggi, fasce, proposte di gruppo, applicabilità, priorità, scadenze: funzioni pure in `services`/`calculations.py` di ciascuna app, con test unitari. Il frontend mostra, non calcola (può solo anticipare la preview).
5. **Valori proposti vs valori confermati.** Dove la specifica dice "GRaCe propone", salva **entrambi**: `*_proposed` (calcolato, sola lettura) e il valore effettivo (modificabile, inizializzato col proposto). La UI evidenzia quando l'effettivo differisce dal proposto.
6. **Snapshot per lo storico.** Le campagne di rischio e le approvazioni congelano i dati da cui dipendono (criticità, qualificazioni, stati dei requisiti), così che una campagna chiusa resti leggibile anche se l'Inventario cambia.
7. **Stati fissi ma dichiarativi.** Ogni ciclo di vita è dichiarato in un unico registro di macchine a stati (§15), non sparso in `if`. Il futuro builder di workflow (Fase 4) leggerà/modificherà le stesse definizioni.
8. **Errori sempre `{"code": ...}`** tradotti in `i18n/*.json` (`errors.<code>`), come già in uso.
9. **Permessi**: ogni nuova risorsa entra nell'RBAC esistente (view/create/edit/delete) più le azioni speciali indicate (es. `approve`, `transition`, `import`). Vedi §17 per il nuovo concetto di *ambito dati*.
10. **Nessuna dipendenza esterna non necessaria.** On-prem, single tenant. Per job pianificati usa una soluzione senza nuove componenti infrastrutturali se possibile (§2.2).

### 2.1 Import/Export massivo (trasversale)

Requisito esplicito: **tutto deve essere modificabile in GRaCe e importabile anche massivamente.**

- Framework generico in `apps/core/importexport/` (o app dedicata): un **profilo di import** per ogni entità/catalogo dichiara: colonne, colonna chiave di business (upsert), conversioni (liste separate da a capo o `;`, riferimenti per codice), validazioni.
- Formati: **Excel (.xlsx)** e **CSV (UTF-8)**.
- Flusso: carica file → **anteprima** (righe nuove / aggiornate / invariate / errori, con motivo per riga) → conferma → esecuzione in transazione → report scaricabile. Modalità `upsert` (default) o `solo nuovi`.
- Ogni riga importata passa dai `services` (quindi genera Revision e rispetta i permessi). Mai cancellazioni da import: le voci assenti dal file restano; facoltativa l'opzione "segna come obsolete le voci assenti" per i cataloghi versionati (es. requisiti).
- **Export** nello stesso formato dell'import (round-trip: esporto, modifico in Excel, reimporto).
- Permesso dedicato `import` per risorsa.
- Profili minimi richiesti: Sistemi, Catalogo rischi, Requisiti, Mappatura rischi↔requisiti, Stati di attuazione requisiti, Gruppi omogenei (catalogo), Fattori di contesto, Azioni, Documenti (metadati), Contratti/forniture, Trattamenti GDPR, Incidenti (fallback CSV), Template di questionario (JSON), tutti i cataloghi di §18.

### 2.2 Job pianificati, email e notifiche

- Aggiungi al `docker-compose` un servizio **`worker`** (stessa immagine del backend) che esegue job periodici e asincroni. Preferenza: runner basato su PostgreSQL (es. `django-q2` con broker ORM, oppure tabella di job + management command) per **non introdurre Redis**. Motiva la scelta.
- Job necessari: invio email e digest, solleciti, generazione assessment fornitori (§9), sincronizzazione GLPI (§10), calcolo scadenze e countdown notifiche incidenti, scadenze revisione documenti, ricorrenze delle azioni, scadenze contratti.
- **SMTP** configurabile da Amministrazione (host, porta, TLS, utente, password cifrata con `crypto.py` come i segreti Entra, mittente), con pulsante "Invia email di prova".
- Modulo notifiche in §16.

---

## 3. Amministrazione — nuovi cataloghi e configurazioni

### 3.1 Elenco dei cataloghi (tutti con CRUD, ordinamento, attivo/disattivo, IT/EN, import/export)

| Catalogo | Campi | Usato da |
|---|---|---|
| **Scala di probabilità** | codice, etichetta, valore numerico, ordine, descrizione | Rischi |
| **Scala di impatto** | codice, etichetta, valore numerico, ordine, descrizione | Rischi |
| **Fasce di rischio** | codice, etichetta, punteggio min, punteggio max, colore/tono (riusa i toni di `StatusChip`), ordine | Rischi, Dashboard |
| **Soglia di accettabilità** | punteggio (valore singolo) | Rischi |
| **Fattori di contesto** | codice, etichetta, descrizione | Sistemi, Rischi |
| **Gruppi omogenei** | codice (G1…), denominazione, descrizione, fattore che lo determina (o nessuno = residuale), priorità della regola | Rischi |
| **Qualificazioni regolamentari** | codice, etichetta, framework collegato (facoltativo) | Sistemi, Requisiti |
| **Tipologie di sistema** | codice, etichetta | Sistemi |
| **Tipi di operazione** | codice, etichetta, ordine | Sistemi (rischi di autenticazione) |
| **Mappatura BIA → impatto** | livello di criticità BIA → livello di impatto proposto | Rischi |
| **Opzioni di trattamento** | codice, etichetta, descrizione, regole (vedi §5.7) | Piano di trattamento |
| **Pesi stato requisiti** | stato → peso per % conformità | Conformità, Dashboard |
| **Tipi di documento** | codice, etichetta, approvatore (`organi` / `responsabile_funzione`), periodicità revisione (mesi), prefisso codice | Policy |
| **Ambiti delle politiche** | codice (a…p), etichetta | Policy |
| **Tipi di azione** | codice, etichetta | Task |
| **Tipi di assessment** | codice, etichetta, destinatario (`interno`/`fornitore`), template di questionario | Terze parti |
| **Regole di pianificazione assessment** | vedi §9.3 | Terze parti |
| **Regimi e scadenze di notifica** | vedi §10.4 | Incidenti, Privacy |
| **Categorie incidente** | codice, etichetta, regimi suggeriti | Incidenti |
| **Scala criticità BIA** | da definire con la metodologia BIA (§12) | Continuità |

### 3.2 Altre configurazioni
- **SMTP** (§2.2).
- **Connettore GLPI** (§10.2).
- **Portale fornitori** (§9.6): URL pubblico, durata link, durata codice monouso, testo informativo.
- **Notifiche**: giorno/ora del riepilogo periodico, anticipo predefinito dei promemoria.
- **Ruoli e permessi** (già esistente) esteso con l'ambito dati (§17).
- **Editor template di questionario** (§8).

---

## 4. Inventario — nuova scheda **Sistemi** e modifiche

### 4.1 Entità `System` (Sistema informativo e di rete) — prima scheda dell'Inventario

Definizione normativa (riportala nell'help della scheda): *rete di comunicazione elettronica; dispositivo o gruppo di dispositivi interconnessi che eseguono un trattamento automatico di dati digitali; dati digitali conservati, elaborati, estratti o trasmessi per mezzo di tali reti o dispositivi.*

API: `/api/inventory/systems/`. Codice: `SYS-001`.

| Campo | Tipo | Note |
|---|---|---|
| `code` | auto | `SYS-###` |
| `name` | testo, obbligatorio | Denominazione (es. "Portale XYZ") |
| `system_type` | select → Tipologie di sistema | obbligatorio |
| `description` | testo lungo | |
| `bia_criticality` | select → Scala criticità BIA, **calcolato** | max delle criticità BIA dei processi collegati (§4.3); sola lettura se esistono processi con BIA; altrimenti modificabile con avviso "valore manuale" |
| `bia_criticality_source` | auto | `computed` / `manual` |
| `regulatory_qualifications` | multi-select → Qualificazioni regolamentari | es. *Sistema significativo*, *Bene ICT* |
| `context_factors` | multi-select → Fattori di contesto | i 4 fattori (§18.2): presenza = "X" del template |
| `context_notes` | testo | note sui fattori |
| `operation_types` | multi-select → Tipi di operazione | supporto ai rischi di autenticazione (R16, R39) |
| `owner` | responsabili (motore) | |
| `status` | select | in esercizio / in dismissione / dismesso |
| `notes` | testo | |

Collegamenti di sistema nuovi:

| Chiave | Da → A | Significato |
|---|---|---|
| `system-process` | Sistema → Processo | il sistema **supporta** il processo (fonte della criticità BIA) |
| `system-hardware` | Sistema → Hardware | componente |
| `system-software` | Sistema → Software | componente |
| `system-network` | Sistema → Rete | componente |
| `system-data` | Sistema → Dati | dati trattati/conservati |
| `system-organization` | Sistema → Organizzazione | articolazione responsabile o fornitore che lo gestisce |
| `contract-system` | Contratto → Sistema | fornitura che riguarda il sistema |

### 4.2 Modifiche a entità esistenti
- **Processo**: aggiungi `bia_criticality` (select → Scala criticità BIA) e `nis_categorization` (select, catalogo da definire con la metodologia). **Fino al rilascio del modulo BIA (§12) sono campi manuali**; dopo, diventano calcolati dal modulo Continuità (sola lettura, con link alla BIA di riferimento).
- **Contratto** (= fornitura): vedi §9.2.
- **Persona**: aggiungi `user` (riferimento facoltativo all'utente GRaCe; abbinamento automatico per email, modificabile). Serve per destinatari di presa visione e notifiche per articolazione.
- **Organizzazione**: invariata (`kind` distingue reparto / funzione / fornitore). Le "articolazioni" citate nella specifica sono Organizzazioni con `kind` ≠ fornitore.

### 4.3 Regola di calcolo criticità del sistema
`system.bia_criticality = max(process.bia_criticality for process in collegati via system-process)` secondo l'ordine della scala. Ricalcolo a ogni modifica di un processo o di un collegamento. Nessun processo → valore manuale ammesso.

---

## 5. Modulo **Rischi**

### 5.1 Entità e relazioni

```
RiskScenario (catalogo)  ──<  RiskRequirementLink  >──  Requirement
RiskCampaign ──< CampaignSystem >── System (snapshot)
RiskCampaign ──< CampaignGroup  ──< CampaignSystem (assegnazione)
RiskCampaign ──< RiskAssessment >── RiskScenario      (target: CampaignGroup oppure "GME")
RiskCampaign ──< TreatmentPlan ──< TreatmentItem >── RiskAssessment
TreatmentItem >──< Action (misure ulteriori)
```

### 5.2 Catalogo rischi — `RiskScenario`
Seed: `seed/catalogo_rischi.csv` (45 voci R01–R45). API `/api/risk/scenarios/`.

| Campo | Tipo | Note |
|---|---|---|
| `code` | testo univoco | `R01`… (chiave di import) |
| `scope` | select: `system` / `transversal` | "Sistema" = valutato per gruppo; "Trasversale" = valutato una volta a livello GME |
| `title` | testo | colonna "Rischio" |
| `threats` | lista di testi | "Minacce / cause" (una voce per riga) |
| `vulnerabilities` | lista di testi | "Vulnerabilità / condizioni abilitanti" |
| `cia_dimensions` | multi: R / I / D | dimensioni su cui si valuta l'impatto |
| `applicability_factors` | multi → Fattori di contesto | vuoto = sempre applicabile (§5.5) |
| `active` | bool | |

Requisiti collegati: tab dedicato con requisiti **diretti** e **di supporto** per framework (da `RiskRequirementLink`, §6).

> ⚠ La colonna `fattori_applicabilita_proposti` del seed è una **proposta iniziale** da validare con l'utente (vedi §20). Va caricata ma resa evidente in UI ("da verificare") fino al primo salvataggio manuale della voce.

### 5.3 Campagna — `RiskCampaign`
Es. "Risk assessment 2027". API `/api/risk/campaigns/`. Codice `RA-AAAA[-n]`.

Campi: `name`, `year`, `start_date`, `end_date`, `owner` (CISO), `analysts` (utenti), `status` (§15), `scale_snapshot` (JSON: scale di probabilità/impatto, fasce, soglia al momento dell'avvio — i calcoli della campagna usano lo snapshot), `notes`, `requirements_snapshot` (JSON, congelato all'invio del piano agli Organi).

**Creazione**: vuota oppure **"copia da campagna precedente"** (copia sistemi in perimetro, assegnazioni ai gruppi, applicabilità e valutazioni come valori di partenza, marcati "da rivedere").

La pagina della campagna è un **percorso in 7 passi** (stepper con le fasi della procedura), ognuno con la propria tabella e il proprio export Excel conforme ai template della procedura.

### 5.4 Fasi 1–4: sistemi, input, fattori, gruppi

**`CampaignSystem`** (riga per ogni sistema nel perimetro della campagna):

| Campo | Note |
|---|---|
| `system` | riferimento a System |
| `included` | bool (default sì per i sistemi in esercizio) |
| `name`, `system_type` | snapshot |
| `bia_criticality` | snapshot da System; pulsante **"Riacquisisci"** finché la campagna non è chiusa |
| `regulatory_qualifications` | snapshot |
| `context_factors` | inizializzati da System, modificabili nella campagna (con opzione "riporta sul Sistema") |
| `operation_types` | snapshot |
| `group_proposed` | calcolato (§5.4.1) |
| `group` | effettivo, scelto dall'analista (default = proposto) |
| `exceptions_notes` | "Eccezioni / specificità" (es. "tecnologia Legacy/EOL") |
| `notes` | |

Viste/Export (vedi `riferimenti/02`, `03`, `05`):
- **Fase 1–2** tabella: ID, Sistema, Tipologia, Criticità BIA, Qualificazione regolamentare, Note.
- **Fase 3** tabella: Sistema × fattori (X se presente).
- **Fase 4** tabella per gruppo: ID gruppo, Denominazione, Sistemi inclusi, Fattori caratterizzanti, Eccezioni/specificità.

#### 5.4.1 Regola di proposta del gruppo
Ogni gruppo del catalogo ha un `rule_factor` e una `rule_priority`. Seed:

| Priorità | Gruppo | Fattore determinante |
|---|---|---|
| 1 | G1 – Sistemi esposti verso l'esterno | `esposizione_esterna` |
| 2 | G2 – Sistemi esternalizzati o con dipendenza rilevante da terze parti | `terze_parti` |
| 3 | G3 – Sistemi interni critici o privilegiati | `privilegi` |
| 4 | G4 – Sistemi interni ordinari e di supporto | nessuno (residuale) |

Algoritmo: scorri i gruppi per priorità; il primo il cui fattore è presente nel sistema è la proposta; se nessuno, il gruppo residuale. Il fattore `dati_rilevanti` **non determina il gruppo** ma va riportato nelle eccezioni/specificità e conta per l'applicabilità dei rischi. Un sistema appartiene a **un solo** gruppo per campagna.

**`CampaignGroup`** (creato automaticamente per ogni gruppo del catalogo che ha almeno un sistema):

| Campo | Note |
|---|---|
| `group` | riferimento al catalogo (G1…) |
| `systems` | derivato dai CampaignSystem assegnati |
| `characterizing_factors` | testo, proposto concatenando i fattori presenti nei sistemi, modificabile |
| `reference_criticality_proposed` | **max** della criticità BIA dei sistemi inclusi (criterio prudenziale, `riferimenti/06`) |
| `reference_criticality` | effettivo (default = proposto) |
| `contains_ict_asset` | calcolato: almeno un sistema con qualificazione *Bene ICT* (serve per mostrare i requisiti PSNC) |
| `notes` | |

### 5.5 Fase 5 — Identificazione (applicabilità)
All'apertura della fase 5 GRaCe crea un **`RiskAssessment`** per:
- ogni coppia (CampaignGroup, RiskScenario con `scope=system` attivo);
- ogni RiskScenario con `scope=transversal`, con target **GME** (una sola volta per campagna).

Per i rischi di sistema calcola `applicability_proposed`:
- scenario senza fattori → `applicable`;
- altrimenti `applicable` se **almeno un sistema del gruppo** ha **almeno uno** dei fattori dello scenario; altrimenti `not_applicable`.

L'analista conferma o cambia (`applicability` = applicable / excluded). **L'esclusione richiede una nota.** Vista: matrice gruppi × rischi con stato di applicabilità.

### 5.6 Fase 6 — Analisi e ponderazione

Il punteggio usa le scale (snapshot della campagna): **punteggio = probabilità × impatto** (seed: matrice 5×5, valori 2-4-6-8-10, punteggio 4–100; `riferimenti/07`).

**Impatto per dimensione R/I/D**: per ogni dimensione marcata nello scenario si valuta un livello di impatto; **l'impatto del rischio è il massimo** tra le dimensioni valutate.

**Proposta dell'impatto da BIA**: per ogni dimensione, `impact_proposed` = livello ottenuto dalla *Mappatura BIA → impatto* applicata a `reference_criticality` del gruppo (per i trasversali: la criticità più alta tra tutti i gruppi della campagna). L'analista **può modificarlo liberamente, senza motivazione**.

Campi di `RiskAssessment`:

| Campo | Note |
|---|---|
| `campaign`, `scenario` | riferimenti |
| `target_type` | `group` / `organization` |
| `group` | CampaignGroup (null per trasversali) |
| `applicability_proposed`, `applicability`, `exclusion_note` | §5.5 |
| `inherent_probability` | livello |
| `inherent_impact_r`, `_i`, `_d` | livelli (solo dimensioni marcate) + `*_proposed` |
| `inherent_impact` | calcolato = max |
| `inherent_score`, `inherent_band` | calcolati |
| `current_probability`, `current_impact_r/_i/_d` | **rischio residuo attuale**: rivalutato dall'analista tenendo conto dei controlli esistenti; inizializzato = inerente |
| `current_impact`, `current_score`, `current_band` | calcolati |
| `above_threshold` | calcolato: `current_score > soglia di accettabilità` |
| `rationale` | testo: motivazione della valutazione / controlli esistenti considerati |
| `evaluated_by`, `evaluated_at` | |
| `status` | `to_evaluate` / `evaluated` / `reviewed` |

**Pannello di supporto** nella scheda di valutazione (sola lettura, accanto ai campi):
- minacce e vulnerabilità dello scenario;
- sistemi del gruppo con criticità, fattori, eccezioni; per R16 e R39 anche **privilegi e tipi di operazione** dei sistemi;
- **requisiti diretti e di supporto** collegati allo scenario, con stato di attuazione GME ed eventuale eccezione per quel gruppo; i requisiti PSNC compaiono solo se `group.contains_ict_asset` oppure se coperti volontariamente su un sistema del gruppo (§6.4). Per i trasversali: tutti.
- avviso se `current_score > inherent_score`.

Viste: **registro dei rischi** (tabella filtrabile per gruppo, fascia, stato), **heatmap** inerente / residuo attuale / residuo atteso (riusa `RiskMatrix`), confronto per gruppo.

### 5.7 Fase 7 — Piano di trattamento

**`TreatmentPlan`** — uno per campagna, con **revisioni** (`revision` 1, 2, …): un piano approvato è bloccato; ogni modifica successiva crea una nuova revisione che ripassa l'approvazione.

Campi: `campaign`, `revision`, `status` (§15), `submitted_at`, `approval_date`, `resolution_reference` (estremi della delibera), `resolution_file` (verbale, allegato), `approved_recorded_by`, `notes`.

**Approvazione**: il piano è approvato dagli **Organi di amministrazione e direttivi** fuori da GRaCe (CdA). In GRaCe il CISO/responsabile **registra** data, estremi della delibera e verbale; da quel momento piano e righe sono in sola lettura.

**`TreatmentItem`** — una riga per rischio (`riferimenti/08`):

| Campo (procedura) | Campo | Regola |
|---|---|---|
| Descrizione del rischio | `assessment` → scenario.title + target | automatico |
| Rischio residuo attuale | `current_score`, `current_band` | copiati dalla valutazione (aggiornati finché il piano è in bozza) |
| Opzione di trattamento | `option` → catalogo: **evitare / mitigare / trasferire / accettare** | obbligatoria |
| Misure di sicurezza ulteriori | collegamento a 1..n **Azioni** (`type = misura_trattamento`) | vedi sotto |
| Owner | `owner_units` → 1..n Organizzazioni (articolazioni) | obbligatorio se opzione ≠ accettare |
| Rischio residuo atteso | `expected_probability`, `expected_impact_r/_i/_d` → `expected_impact`, `expected_score`, `expected_band` | calcolati come in §5.6 |
| Data di implementazione | `implementation_date` | default = data di scadenza più lontana tra le azioni collegate; modificabile; avviso se incoerente |
| Priorità | `priority_rank` | **calcolata** (§5.7.1) |
| — | `rationale` | obbligatoria per *accettare* e *evitare* |

Regole per opzione (configurabili nel catalogo Opzioni di trattamento):
- **mitigare**: almeno una misura; `expected_score` dovrebbe essere < `current_score` (avviso, non blocco);
- **trasferire**: almeno una misura (es. polizza, clausola contrattuale);
- **evitare**: motivazione obbligatoria; misura facoltativa;
- **accettare**: motivazione obbligatoria; nessuna misura; `expected_* = current_*`.

**Righe obbligatorie**: ogni valutazione con `applicability = applicable` e `above_threshold = true` deve avere una riga con opzione. Le righe si creano **automaticamente** per questi rischi; l'analista può aggiungerne per rischi sotto soglia (facoltative).

**Proposta di misure da requisiti**: nella riga, pulsante "Proponi misure" che elenca i requisiti diretti (poi di supporto) dello scenario con stato *Non attuato* o *Parzialmente attuato*; selezionandoli si creano Azioni collegate sia alla riga sia al requisito.

#### 5.7.1 Priorità
Ordina le righe per `current_score` decrescente; a parità, `inherent_score` decrescente, poi codice scenario. `priority_rank` = posizione (1 = massima). Le Azioni collegate ereditano la priorità della riga (la più alta se collegate a più righe). Ricalcolo a ogni modifica finché il piano è in bozza.

#### 5.7.2 Export
Excel del piano con le colonne della procedura, ordinato per priorità, più un riepilogo per fascia. (Export Word/PDF impaginato: facoltativo, fase successiva.)

### 5.8 Vincoli sul ciclo della campagna
- Invio del piano agli Organi consentito solo se: tutte le valutazioni applicabili sono `evaluated`; tutte le righe obbligatorie hanno opzione e campi richiesti.
- All'invio: snapshot dello stato dei requisiti in `requirements_snapshot`.
- Chiusura della campagna consentita solo con piano **approvato**. Dopo la chiusura la campagna è in sola lettura; le Azioni continuano a vivere nel modulo Task.

---

## 6. Modulo **Controlli e framework**

Si valutano **direttamente i requisiti** dei framework (nessuna libreria di controlli interni per ora; struttura aperta ad aggiungerla in futuro).

### 6.1 `Framework`
Campi: `code` (NIS, PSNC), `name`, `version`, `source` (es. riferimento normativo), `effective_date`, `default_scope` (vedi §6.2), `active`. Seed: NIS (misure ACN), PSNC.

### 6.2 `Requirement`
Seed: `seed/requisiti_nis_psnc.csv` (323 requisiti: 195 NIS, 128 PSNC). Chiave: (`framework`, `code`).

| Campo | Note |
|---|---|
| `framework` | riferimento |
| `code` | es. `PR.AA-03.3` (NIS), `PR.AC-1.1` (PSNC) |
| `function`, `category`, `measure`, `point` | **derivati dal codice** (regex `^([A-Z]{2})\.([A-Z]{2})-(\d+)\.(\d+)$`): `PR` → `PR.AA` → `PR.AA-03` → `3`. Servono per navigazione ad albero e report |
| `text` | testo completo |
| `classification` | Diretto / Supporto / Diretto + Supporto / **Trasversale** / **Regola normativa / adempimento**. Diretto/Supporto si ricalcolano dalla mappatura; Trasversale e Regola si impostano a mano o da import |
| `scope` | `organization` (vale per il soggetto) oppure `qualified_systems` + `scope_qualifications` (es. *Bene ICT*). Default dal framework: NIS → organization; PSNC → qualified_systems [Bene ICT]. **Modificabile per singolo requisito** ("salvo dove diversamente espresso") |
| `status_obsolete` | per import di nuove versioni |

Vista: albero Funzione → Categoria → Misura → Punti, per framework, con % di attuazione a ogni livello.

### 6.3 Mappatura rischi ↔ requisiti — `RiskRequirementLink`
Seed: `seed/mappatura_rischi_requisiti.csv` (672 collegamenti). Campi: `scenario`, `requirement`, `link_type` (`direct` / `support`). Modificabile da entrambe le schede (rischio e requisito) e via import.

### 6.4 Stato di attuazione — `RequirementStatus` (livello GME) ed eccezioni

`RequirementStatus` (1:1 con Requirement, separato per conservare lo stato tra versioni del framework):

| Campo | Note |
|---|---|
| `state` | **Attuato / Parzialmente attuato / Non attuato / Non applicabile** |
| `na_rationale` | obbligatoria se Non applicabile |
| `implementation_description` | come è attuato |
| `owner_unit` | articolazione responsabile |
| `evidence` | allegati + collegamenti a Documenti (§7) |
| `last_review_date`, `next_review_date` | |
| `voluntary_coverage_systems` | Sistemi **non** qualificati su cui il requisito è comunque attuato (copertura volontaria, es. PSNC su sistemi non Bene ICT) |
| `notes` | |

`RequirementException` (0..n per requisito): `target_type` (`group` → catalogo Gruppi omogenei, oppure `system`), `target`, `state` (stessa scala), `note`. Esempio: requisito attuato a livello GME ma *Parzialmente attuato* su G2 (fornitori).

Calcoli:
- **% conformità** di un nodo dell'albero = media pesata degli stati dei requisiti figli (pesi dal catalogo; seed: Attuato 1, Parziale 0,5, Non attuato 0; Non applicabile escluso).
- Vista "**Beni ICT**": solo requisiti PSNC con scope qualified_systems, con evidenza delle eccezioni sui sistemi Bene ICT.

Azioni dalla scheda requisito: "Crea azione" (collegata), elenco azioni aperte; quando un'azione collegata passa a *verificata*, GRaCe **propone** (non applica) l'aggiornamento dello stato del requisito.

### 6.5 Requisiti trasversali e regole normative
- **Trasversali** (35, es. GV.PO-01.x sulle politiche, ID.RA sul processo di gestione del rischio): collegabili a **Documenti** (§7) e alla **Campagna** (es. il requisito che chiede la valutazione del rischio è evidenziato dalla campagna chiusa).
- **Regole normative / adempimenti** (4, es. comunicazioni ad ACN): da ciascuna si può creare un'**Azione ricorrente** di tipo *adempimento normativo* (§8bis).

---

## 7. Modulo **Policy** (documenti)

### 7.1 Tipi
Catalogo *Tipi di documento* (seed): **Politica** (approvatore: Organi; revisione 12 mesi), **Procedura** (responsabile funzione; 12), **Istruzione / standard tecnico** (responsabile funzione; 12), **Piano** (es. risposta incidenti, continuità, DR — approvatore configurabile; 12).

### 7.2 `Document`
Codice per tipo (prefisso dal catalogo, es. `POL-001`, `PRO-001`).

| Campo | Note |
|---|---|
| `title`, `doc_type`, `description` | |
| `policy_areas` | multi → Ambiti delle politiche (a–p di GV.PO-01.1, seed) |
| `owner` (utente) e `owner_unit` | |
| `approver` | derivato dal tipo; se `responsabile_funzione`, utente approvatore designato |
| `target_units` | articolazioni destinatarie (**need to know**) |
| `review_period_months` | default dal tipo |
| `next_review_date` | calcolata = data approvazione versione vigente + periodo; promemoria |
| `status` | §15 |
| `current_version` | riferimento |

Collegamenti: `document-requirement` (soddisfa/evidenzia), `document-process`, `document-system`, `document-scenario`.

### 7.3 `DocumentVersion`
`number` (1.0, 1.1, 2.0…), `file` (docx/pdf), `change_notes` (**obbligatorie**), `extracted_text` (estratto dal file per il confronto), `approved_at`, `approved_by` (se approvazione in app) **oppure** `resolution_date` + `resolution_reference` + `resolution_file` (se Organi: si registra la delibera, come §5.7), `published_at`.

**Confronto versioni**: vista affiancata con differenze sul testo estratto (docx → python-docx, pdf → estrazione testo) + note di modifica.

### 7.4 Diffusione e presa visione
- Alla pubblicazione di una versione: `DocumentDistribution` registra articolazioni destinatarie e data (evidenza per GV.PO-01.3).
- **Presa visione individuale**: GRaCe crea un `Acknowledgement` per ogni utente appartenente alle articolazioni destinatarie (via Persona → Organizzazione → utente). Stati: da leggere / letto (data, ora). L'utente vede "Documenti da leggere", apre il documento e conferma. Solleciti automatici; report per articolazione con % di prese visione.

---

## 8. Motore **questionari** (trasversale) — nuova app `questionnaires`

Usato da Terze parti (§9) e predisposto per DPIA (§13), checklist di audit (§11) e, se la metodologia lo richiede, BIA (§12).

- **`QuestionnaireTemplate`**: `code`, `name`, `usage` (fornitura_interno / fornitore_esterno / dpia / audit / bia / generico), `description`.
- **`TemplateVersion`**: versioni **immutabili una volta pubblicate**; le compilazioni puntano a una versione. Stati: bozza / pubblicata / ritirata.
- **Sezioni** ordinate → **Domande**: `code`, testo IT/EN, help, tipo (testo breve, testo lungo, sì/no, scelta singola, scelta multipla, numero, data, scala, allegato), obbligatoria, opzioni (con `score` facoltativo), peso.
- **Condizioni di visualizzazione** (domande condizionali): su sezioni e domande, espressione `mostra se` con condizioni su risposte precedenti (`uguale`, `in`, `contiene`, `>`/`<`), combinabili AND/OR. Le domande nascoste non sono obbligatorie e le loro risposte vengono scartate all'invio.
- **Regole di esito**: calcolo del punteggio (somma/pesata) → fascia di esito (es. classificazione *Critica/Alta/Media/Bassa*) e/o regole "se risposta X allora esito Y". L'esito può **scrivere un campo** dell'oggetto valutato (es. `contract.supply_classification`) — mappatura dichiarata nel template.
- **`QuestionnaireResponse`**: `template_version`, oggetto valutato (generico), compilatore (utente o accesso portale), risposte (JSONB), allegati, punteggio, esito, stato (bozza / inviata / in revisione / approvata / respinta con note), commenti del revisore per domanda.
- **Editor** in Amministrazione: CRUD sezioni/domande/condizioni con anteprima live; import/export template in JSON.
- **Un solo componente React di compilazione** usato sia dentro GRaCe sia nel portale fornitori; salvataggio bozza automatico; validazione lato server identica.

Le domande dei template verranno caricate più avanti: per ora crea i 4 template vuoti di §9.1.

---

## 8bis. Modulo **Task** → entità unica **Azione**

Unico oggetto per tutte le attività: misure di trattamento, rimedi da audit, azioni da incidenti, azioni da assessment fornitori, adempimenti normativi, attività generiche. API `/api/tasks/actions/`. Codice `AZ-0001`.

| Campo | Note |
|---|---|
| `title`, `description` | |
| `action_type` | catalogo: misura_trattamento, rimedio_audit, azione_incidente, azione_fornitore, adempimento_normativo, revisione_documento, generica |
| `origin` | riferimento generico all'oggetto che l'ha generata (TreatmentItem, Finding, Incident, AssessmentInstance, Requirement, Document) — visibile come "Origine" |
| `requirements` | collegamenti a Requisiti |
| `owner_unit` | articolazione |
| `assignee` | utente |
| `priority` | ereditata (§5.7.1) o manuale (alta/media/bassa) |
| `start_date`, `due_date` | |
| `status` | §15 |
| `progress` | 0–100% |
| `updates` | diario di avanzamento (data, autore, testo) |
| `evidence` | allegati |
| `recurrence` | facoltativa: ogni N mesi / annuale a data fissa; al completamento genera l'occorrenza successiva |
| `verified_by`, `verified_at` | |

Viste: elenco con filtri (tipo, origine, articolazione, stato, scadenza), **kanban per stato**, **calendario scadenze**, "Le mie azioni", "Azioni della mia articolazione". Scadute evidenziate.

---

## 9. Modulo **Gestione del rischio di terze parti**

### 9.1 Principi
- **Anagrafica fornitori in Inventario** (Organizzazione con `kind = fornitore`). Nessuna anagrafica duplicata.
- **Gli assessment si fanno sulla fornitura** = **Contratto**. La scheda del fornitore mostra il riepilogo di tutte le sue forniture (classificazione più alta, assessment aperti, scadenze).
- Tipi di assessment (catalogo, seed), ciascuno con un template di questionario (§8):
  1. **Identificazione del fabbisogno** — interno, compilato dal referente tecnico;
  2. **Classificazione della fornitura** — interno, referente tecnico; l'esito scrive `contract.supply_classification`;
  3. **Analisi dei rischi** — interno, referente tecnico; l'esito scrive `contract.supply_risk_level` e può proporre Azioni;
  4. **Questionario di sicurezza del fornitore** — esterno, compilato dal fornitore sul portale (§9.6).

### 9.2 Estensioni a `Contract` (fornitura)
`subject` (oggetto della fornitura), `technical_referent` (utente GRaCe, obbligatorio per inviare assessment), `supplier_contacts` (lista: nome, ruolo, email, telefono), `supply_status` (in valutazione / attiva / in rinnovo / cessata), `supply_classification` (catalogo, scritto dall'esito), `supply_risk_level`, `next_review_date`, `offboarding_notes`. Collegamenti già esistenti (organizzazione, software, hardware) + nuovo `contract-system`.

### 9.3 Pianificazione e invio — `AssessmentRule`
Catalogo di regole: `assessment_type`, `trigger`:
- `on_contract_created`;
- `days_before_contract_end` (parametro: N giorni, es. 90);
- `periodic` (ogni N mesi, eventualmente per classificazione: es. Critica 12 mesi, Bassa 36);
- `after_assessment` (al completamento di un altro tipo, opzionalmente solo con certi esiti: es. questionario fornitore solo se classificazione ≥ Alta);
- `manual`.

Altri parametri: `recipient` (referente tecnico del contratto / contatto fornitore / ruolo), `deadline_days` per la compilazione, `reminder_every_days`, `escalation_after_days` + destinatario dell'escalation (es. ruolo CISO).

Il worker valuta le regole ogni giorno e crea le istanze; l'invio genera un'**email** con link (utenti interni: link alla pagina in GRaCe, con SSO/login normale; fornitore: link al portale).

### 9.4 `AssessmentInstance`
`contract`, `assessment_type`, `template_version`, `recipient` (utente o contatto), `planned_date`, `sent_at`, `due_date`, `status` (§15), `response` → QuestionnaireResponse, `outcome`, `reviewer`, `review_notes`, `actions` (Azioni generate). Indicatore "scaduto".

### 9.5 Vista del modulo
- Elenco forniture con classificazione, livello di rischio, stato degli assessment, prossima scadenza contratto/riesame.
- Calendario degli assessment programmati.
- Scheda fornitura: timeline degli assessment, risposte, esiti, azioni, sistemi coinvolti, rischi del catalogo pertinenti (R24, R27–R30, R41: link al registro rischi del gruppo G2).

### 9.6 **Portale fornitori** (accesso esterno limitato al questionario)
Requisiti di sicurezza (GRaCe è on-prem: va esposto **solo** il portale):
- Namespace separato: frontend `/portal/…`, API `/api/portal/…`. Nessun'altra API accetta le credenziali del portale; il portale non accetta sessioni utente interne.
- Accesso tramite **link personale con token** (casuale, ≥ 32 byte, salvato solo come hash) legato a **una sola** AssessmentInstance e a un contatto email; scadenza configurabile (default = due_date + 7 giorni).
- All'apertura: invio di un **codice monouso via email** al contatto (scadenza 10 min, max 5 tentativi), poi sessione limitata a quel questionario (cookie dedicato, durata breve).
- Il fornitore vede solo: intestazione (nome GME/GRaCe, oggetto della fornitura), il questionario, i propri allegati. Può salvare bozza, allegare file (limiti di tipo e dimensione), inviare. Dopo l'invio: sola lettura; eventuale riapertura solo da GRaCe ("richiedi integrazioni" → nuovo ciclo).
- Rate limiting, log di ogni accesso (IP, user-agent, esito OTP) visibile nella scheda dell'istanza.
- **Caddy**: predisporre un vhost/percorso pubblicabile separatamente che inoltri solo `/portal/*` e `/api/portal/*` (documentare in `deploy/` come esporre solo quello). La decisione di esposizione resta a chi gestisce la rete.
- Test automatici: un token del portale non deve poter accedere a nessun endpoint fuori da `/api/portal/` né a istanze diverse dalla propria.

---

## 10. Modulo **Incidenti**

### 10.1 Origine
Gli incidenti nascono in **GLPI** (versione 11+) e vengono **importati** in GRaCe. GRaCe aggiunge classificazione, collegamenti, obblighi di notifica e azioni. Creazione manuale e import CSV restano disponibili come riserva.

### 10.2 Connettore GLPI (Amministrazione)
- API **v2 (High-level API)** di GLPI con **OAuth client credentials** (client ID e secret cifrati con `crypto.py`). Documentazione autoritativa: quella auto-generata dall'istanza GLPI (`/api.php/doc` o `/api.php/v2.x/doc`): **verifica lì endpoint e nomi dei campi** prima di implementare la mappatura.
- Configurazione: URL base, client ID/secret, filtro (categorie ITIL e/o entità che identificano gli incidenti di sicurezza), intervallo di sincronizzazione (default 15 min), mappatura campi, pulsante "Test connessione", registro delle sincronizzazioni (data, nuovi, aggiornati, errori).
- Direzione: **GRaCe interroga GLPI** (pull), nessuna chiamata in ingresso. Deduplica per `glpi_id`.
- Campi "di GLPI" (titolo, descrizione, date, stato GLPI, richiedente, categoria) vengono aggiornati a ogni sincronizzazione e sono in sola lettura in GRaCe; i campi "di GRaCe" non vengono mai sovrascritti.

### 10.3 `Incident`
Codice `INC-0001`.

| Campo | Note |
|---|---|
| `glpi_id`, `glpi_url`, `glpi_status`, `glpi_category` | da GLPI |
| `title`, `description` | da GLPI |
| `occurred_at`, `detected_at` | da GLPI, modificabili |
| `awareness_at` | **momento in cui si è avuta evidenza/conoscenza**: base dei countdown (default = `detected_at`) |
| `closed_at` | |
| `status` (GRaCe) | §15 |
| `category` | catalogo Categorie incidente |
| `severity` | bassa / media / alta / critica |
| `cia_impact` | multi R/I/D |
| `significant_nis` + `significance_rationale` | incidente significativo ai sensi NIS → attiva il regime NIS |
| `psnc_relevant` + `psnc_table` (1/2) | proposto se coinvolge un sistema *Bene ICT*; attiva il regime PSNC |
| `personal_data_breach` | attiva il regime GDPR e crea il **Data breach** collegato (§13) |
| collegamenti | sistemi, gruppi (della campagna corrente, calcolati dai sistemi), processi, fornitori/contratti, scenari di rischio, documenti |
| `root_cause`, `lessons_learned` | |
| `actions` | Azioni `azione_incidente` |

### 10.4 Obblighi di notifica e countdown
Catalogo **Regimi e scadenze di notifica**: per regime, i passi con `base` (t0 = `awareness_at`, oppure invio del passo precedente) e `offset`. **Valori iniziali (da verificare con l'Ufficio legale e aggiornabili da Amministrazione):**

| Regime | Passo | Termine |
|---|---|---|
| NIS (d.lgs. 138/2024, art. 25) | Pre-notifica al CSIRT Italia | 24 h da t0 |
| NIS | Notifica | 72 h da t0 |
| NIS | Relazione intermedia | su richiesta del CSIRT (senza termine automatico) |
| NIS | Relazione finale | 1 mese dall'invio della notifica (se ancora in corso: relazioni mensili) |
| PSNC (DPCM 81/2021) | Notifica — incidenti Tabella 1 | 6 h da t0 |
| PSNC | Notifica — incidenti Tabella 2 | 1 h da t0 |
| GDPR (art. 33) | Notifica al Garante | 72 h da t0 |

`IncidentNotification` (una per passo attivo): regime, passo, `due_at` (calcolata), `status` (da inviare / inviata / non dovuta + motivazione), `sent_at`, `protocol_reference`, allegato. UI: **countdown** ben visibile nella scheda e nella dashboard (colori per tempo residuo), notifiche email/app a scadenze configurabili (es. a metà tempo e 1 h prima).

---

## 11. Modulo **Audit**

- **`AuditProgram`**: piano annuale (anno, obiettivi, documento allegato, stato).
- **`Audit`**: codice `AUD-AAAA-nn`; `audit_type`: **interno** / **verifica esterna o ispezione** (es. ACN, ente di certificazione) / **audit su fornitore**; ambito (collegamenti a framework/requisiti, processi, sistemi, contratto/fornitore); date; auditor interni (utenti) o esterni (testo); stato (§15); rapporto finale allegato.
- **Checklist**: generata selezionando requisiti (per framework/funzione/categoria) **oppure** da template di questionario (`usage = audit`). Per voce: esito (conforme / non conforme / osservazione / non verificato), note, evidenze.
- **`Finding`** (rilievo): codice, tipo (non conformità maggiore / minore / osservazione / opportunità di miglioramento), descrizione, requisiti collegati, articolazione responsabile, scadenza; genera **Azioni** `rimedio_audit`; si chiude quando tutte le azioni sono *verificate*.
- Per le ispezioni esterne: registro delle richieste dell'ispettore e dei documenti consegnati.
- Un rilievo su un requisito **propone** l'aggiornamento dello stato del requisito.

---

## 12. Modulo **Continuità operativa** (BIA) — ⚠ DA COMPLETARE

La metodologia BIA e di categorizzazione delle attività/servizi verrà fornita dall'utente: **non implementare il calcolo finché la sezione non sarà completata.** Struttura prevista:
- `BiaCampaign` (periodica) → `BiaRecord` per **Processo** (eventualmente tramite questionario §8) → esiti: **criticità** (scala da definire), RTO, RPO, MTPD, dipendenze (sistemi, fornitori, persone chiave, sedi), **categorizzazione NIS** delle attività/servizi.
- All'approvazione della BIA i valori vengono scritti su `Process.bia_criticality` / `Process.nis_categorization` (che diventano calcolati, §4.2) e propagati ai Sistemi (§4.3).
- Piani di continuità e DR = Documenti di tipo *Piano* (§7); registro delle esercitazioni/test con esito e azioni.

**Fino ad allora**: criticità e categorizzazione sono campi manuali sul Processo, così il modulo Rischi può funzionare.

---

## 13. Modulo **Privacy**

- **Registro dei trattamenti** (`ProcessingActivity`, art. 30 GDPR): codice, denominazione, ruolo (titolare / contitolare / responsabile), finalità, base giuridica, categorie di interessati, categorie di dati (collegamento a **Dati** dell'Inventario; flag categorie particolari/giudiziari), destinatari, trasferimenti extra-UE (paese, garanzie), termini di conservazione, misure di sicurezza (collegamento a Requisiti/Documenti), collegamenti a Processi, Sistemi, Contratti (responsabili esterni, con flag nomina art. 28), `dpia_required` + motivazione.
- **DPIA**: con template di questionario (`usage = dpia`), valutazione dei rischi per gli interessati (scala configurabile), misure → Azioni, parere DPO, esito, stato.
- **Data breach**: creato da un Incidente con `personal_data_breach` (o manualmente); valutazione del rischio per gli interessati, decisione e motivazione su notifica al Garante e comunicazione agli interessati, countdown 72 h (regime GDPR, §10.4), **registro delle violazioni** (anche quelle non notificate).
- **Richieste degli interessati**: tipo (accesso, rettifica, cancellazione, limitazione, portabilità, opposizione), data di ricezione, scadenza (default 1 mese, proroga motivata), identità verificata, trattamenti coinvolti, stato, risposta allegata.

---

## 14. Dashboard

Widget (filtrabili per articolazione e "solo miei"):
1. **Rischi** (campagna corrente o selezionata): heatmap inerente / residuo attuale / residuo atteso; numero di rischi per fascia e per gruppo; top 10 per residuo attuale; avanzamento del piano (righe, misure completate).
2. **Conformità NIS / PSNC**: % di attuazione per framework e per funzione (GV, ID, PR, DE, RS, RC); requisiti *Non attuati* per categoria; vista dedicata ai **Beni ICT**; eccezioni aperte.
3. **Scadenze**: azioni scadute e in scadenza (30 gg), revisioni di documenti, prese visione mancanti, contratti in scadenza, assessment fornitori in ritardo, **notifiche incidenti aperte con countdown** (sempre in cima se presenti).

Ogni elemento apre la lista filtrata corrispondente.

---

## 15. Workflow — stati fissi dichiarativi

Implementa un registro unico (es. `apps/workflows/definitions.py`) con, per ogni entità: stati, stato iniziale, transizioni (`from`, `to`, permesso richiesto, **guard** = funzione di validazione, **effetti** = notifiche/azioni automatiche). Endpoint generico `POST /api/<modulo>/<plurale>/<id>/transition/` con `{"to": "<stato>", "note": "..."}`; la UI mostra le transizioni disponibili come pulsanti; ogni transizione è registrata (chi, quando, nota) nello Storico. Il builder della Fase 4 renderà queste definizioni modificabili da Amministrazione.

| Entità | Stati | Guard principali |
|---|---|---|
| RiskCampaign | bozza → in corso → piano inviato → chiusa | §5.8 |
| TreatmentPlan | bozza → in verifica (CISO) → sottoposto agli Organi → **approvato** (registrazione delibera) → (superato da nuova revisione) | approvazione richiede data + estremi + verbale |
| RiskAssessment | da valutare → valutato → rivisto | valutato richiede probabilità e impatti |
| Document | bozza → in revisione → in approvazione → pubblicato → superato / ritirato | pubblicazione richiede versione con file e note |
| Action | aperta → in corso → completata → verificata; annullata (con nota); sospesa | completata richiede evidenza o nota |
| AssessmentInstance | programmato → inviato → in compilazione → compilato → in revisione → chiuso; respinto (→ in compilazione); annullato | chiuso richiede esito |
| Incident (GRaCe) | nuovo → in valutazione → in gestione → risolto → chiuso | chiuso richiede tutte le notifiche "inviata" o "non dovuta" |
| Audit | pianificato → in corso → rapporto → chiuso | chiuso richiede rilievi registrati |
| Finding | aperto → in rimedio → chiuso | chiuso richiede azioni verificate |
| DataBreach | rilevato → in valutazione → notificato / non notificato (motivato) → chiuso | |
| DataSubjectRequest | ricevuta → in lavorazione → evasa / respinta | |

---

## 16. Notifiche

App `notifications`:
- **Eventi**: assegnazione (azione, assessment, valutazione), scadenza vicina e superata (azioni, revisioni documenti, contratti, assessment, notifiche incidenti), approvazione richiesta, presa visione richiesta, transizione di stato su oggetti di cui si è responsabili, nuovo incidente importato con regime attivo, esito sincronizzazione GLPI fallita (amministratori).
- **Canali**: **avviso in app** (campanella con elenco, segna come letto), **email immediata**, **riepilogo periodico** (settimanale di default, giorno/ora configurabili; l'utente può scegliere giornaliero/settimanale/nessuno). Preferenze per utente per tipo di evento; alcune non disattivabili (notifiche incidenti, escalation).
- Template email IT/EN in base alla lingua dell'utente; link diretti all'oggetto.

---

## 17. Ruoli e permessi

L'RBAC esistente resta lo strumento: **i ruoli sotto sono il seed e restano tutti modificabili, e se ne possono aggiungere altri** da Amministrazione.

Estensione richiesta: **ambito dati** per permesso di visualizzazione/modifica: `tutti` / `della mia articolazione` / `assegnati a me`. L'articolazione dell'utente si ricava da Utente → Persona → Organizzazione.

| Ruolo (seed) | Permessi predefiniti |
|---|---|
| **Amministratore** | tutto, inclusi Amministrazione, cataloghi, import, connettori |
| **Responsabile sicurezza / CISO** | lettura e scrittura su tutti i moduli; gestione campagne; invio e registrazione approvazione del piano; transizioni di approvazione |
| **Analista rischi e conformità** | Inventario (sistemi), Rischi (valutazioni, piano in bozza), Controlli, Azioni, Terze parti, Incidenti; nessuna registrazione di approvazioni |
| **Owner / Articolazione** | lettura generale; modifica di Azioni e stati dei requisiti **della propria articolazione** |
| **Referente tecnico** | compilazione degli assessment assegnati; lettura delle proprie forniture |
| **Organi di amministrazione e direttivi** | sola lettura di piano di trattamento, politiche, dashboard |
| **Auditor** | sola lettura di tutto + scrittura nel modulo Audit |
| **Fornitore** (esterno) | nessun accesso all'applicazione: solo portale (§9.6), non è un ruolo RBAC ma un accesso a token |

Azioni speciali da aggiungere all'RBAC: `import`, `export`, `transition:<stato>` (o `approve`), `manage_catalogs`.

---

## 18. Dati iniziali (seed)

Carica con migrazioni dati o un management command idempotente (`load_initial_grc_data`), rilanciabile senza duplicati (upsert per codice).

### 18.1 Da file
- `seed/catalogo_rischi.csv` → RiskScenario (45). Colonne: `codice, ambito (sistema|trasversale), titolo, minacce (una per riga), vulnerabilita (una per riga), dimensioni_rid (R;I;D), fattori_applicabilita_proposti`.
- `seed/requisiti_nis_psnc.csv` → Requirement (323). Colonne: `framework, codice, funzione, categoria, misura, punto, classificazione, testo`.
- `seed/mappatura_rischi_requisiti.csv` → RiskRequirementLink (672). Colonne: `rischio, framework, requisito, tipo (diretto|supporto)`.
- Fonte originale: `riferimenti/Matrice_Rischi_Requisiti_NIS_PSNC_v2_completa.xlsx` (verificata: tutti i codici della matrice esistono nella legenda).

### 18.2 Valori da creare

```yaml
scala_probabilita:   # ordine crescente
  - {code: RARO, label: Raro, value: 2}
  - {code: IMPROBABILE, label: Improbabile, value: 4}
  - {code: MODERATO, label: Moderato, value: 6}
  - {code: POSSIBILE, label: Possibile, value: 8}
  - {code: PROBABILE, label: Probabile, value: 10}
scala_impatto:
  - {code: BASSO, label: Basso, value: 2}
  - {code: MEDIO_BASSO, label: Medio-basso, value: 4}
  - {code: MEDIO, label: Medio, value: 6}
  - {code: MEDIO_ALTO, label: Medio-alto, value: 8}
  - {code: ALTO, label: Alto, value: 10}
fasce:            # verificate sulla matrice della procedura
  - {code: BASSO, label: Basso, min: 4,  max: 24,  tone: green}
  - {code: MEDIO, label: Medio, min: 25, max: 63,  tone: yellow}   # punteggi possibili 32–60
  - {code: ALTO,  label: Alto,  min: 64, max: 100, tone: red}
soglia_accettabilita: 24          # da confermare (§20)
fattori_contesto:
  - {code: esposizione_esterna, label: Esposizione esterna, desc: "sistema direttamente esposto verso l'esterno o caratterizzato da modalità di accesso remoto"}
  - {code: terze_parti, label: Terze parti, desc: "sistema o servizio gestito da fornitori, in outsourcing, in cloud/SaaS o con accessi da parte di terze parti"}
  - {code: privilegi, label: Privilegi, desc: "presenza di funzioni amministrative o di utenze/accessi privilegiati rilevanti"}
  - {code: dati_rilevanti, label: Dati rilevanti, desc: "trattamento di informazioni riservate, sensibili o comunque rilevanti"}
gruppi_omogenei:
  - {code: G1, label: "Sistemi esposti verso l'esterno", rule_factor: esposizione_esterna, rule_priority: 1}
  - {code: G2, label: "Sistemi esternalizzati o con dipendenza rilevante da terze parti", rule_factor: terze_parti, rule_priority: 2}
  - {code: G3, label: "Sistemi interni critici o privilegiati", rule_factor: privilegi, rule_priority: 3}
  - {code: G4, label: "Sistemi interni ordinari e di supporto", rule_factor: null, rule_priority: 4}
qualificazioni_regolamentari:
  - {code: SIGNIFICATIVO, label: "Sistema significativo", framework: NIS}
  - {code: BENE_ICT, label: "Bene ICT", framework: PSNC}
tipologie_sistema: [Software/applicativo, Infrastruttura/hardware, Rete, Dati/archivio, Servizio cloud/SaaS]
tipi_operazione: [Solo consultazione, Modifica dati, Operazioni amministrative]
opzioni_trattamento: [evitare, mitigare, trasferire, accettare]   # regole in §5.7
pesi_stato_requisiti: {attuato: 1, parzialmente_attuato: 0.5, non_attuato: 0}   # non_applicabile escluso
tipi_documento:
  - {code: POL, label: Politica, approver: organi, review_months: 12}
  - {code: PRO, label: Procedura, approver: responsabile_funzione, review_months: 12}
  - {code: IST, label: "Istruzione / standard tecnico", approver: responsabile_funzione, review_months: 12}
  - {code: PIA, label: Piano, approver: organi, review_months: 12}
ambiti_politiche:   # GV.PO-01.1
  a: gestione del rischio
  b: ruoli e responsabilità
  c: affidabilità delle risorse umane
  d: conformità e audit di sicurezza
  e: gestione dei rischi per la sicurezza informatica della catena di approvvigionamento
  f: gestione degli asset
  g: gestione delle vulnerabilità
  h: continuità operativa, ripristino in caso di disastro e gestione delle crisi informatiche
  i: gestione dell'autenticazione, delle identità digitali e del controllo accessi
  j: sicurezza fisica
  k: formazione del personale e consapevolezza
  l: sicurezza dei dati
  m: sviluppo, configurazione, manutenzione e dismissione dei sistemi informativi e di rete
  n: protezione delle reti e delle comunicazioni
  o: monitoraggio degli eventi di sicurezza
  p: risposta agli incidenti e ripristino
tipi_assessment:
  - {code: FABBISOGNO, label: "Identificazione del fabbisogno", recipient: interno}
  - {code: CLASSIFICAZIONE, label: "Classificazione della fornitura", recipient: interno}
  - {code: ANALISI_RISCHI, label: "Analisi dei rischi", recipient: interno}
  - {code: QUESTIONARIO_FORNITORE, label: "Questionario di sicurezza del fornitore", recipient: fornitore}
mappatura_bia_impatto: DA_DEFINIRE   # dopo la metodologia BIA (§12); nel frattempo identità per etichetta
scadenze_notifica: vedi tabella §10.4
```

---

## 19. Ordine di sviluppo

Ogni blocco termina con test verdi, traduzioni IT/EN complete e aggiornamento di `docs/ARCHITECTURE.md`.

| # | Blocco | Contenuto |
|---|---|---|
| 3.0 | **Fondamenta trasversali** | cataloghi di Amministrazione (§3), framework import/export (§2.1), servizio `worker` + SMTP + notifiche (§2.2, §16), registro macchine a stati + endpoint transizioni (§15), ambito dati RBAC (§17) |
| 3.1 | **Inventario** | scheda Sistemi e collegamenti (§4), campi BIA manuali su Processo, Persona↔utente |
| 3.2 | **Task / Azioni** | entità Azione completa (§8bis) — serve a tutti i moduli successivi |
| 3.3 | **Controlli e framework** | framework, requisiti, albero, stati, eccezioni, mappatura, seed (§6, §18) |
| 3.4 | **Rischi** | catalogo + seed, campagne, fasi 1–7, piano, priorità, export, heatmap (§5) |
| 3.5 | **Policy** | documenti, versioni, confronto, diffusione, prese visione (§7) |
| 3.6 | **Motore questionari** | §8 |
| 3.7 | **Terze parti + portale** | §9 |
| 3.8 | **Incidenti + GLPI** | §10 |
| 3.9 | **Dashboard** | §14 |
| 4.1 | Audit | §11 |
| 4.2 | Continuità operativa | §12 (dopo la metodologia) |
| 4.3 | Privacy | §13 |
| 4.4 | Workflow builder | edita le definizioni di §15 |

---

## 20. Punti aperti (da chiudere con il responsabile di progetto)

1. **Metodologia BIA e categorizzazione attività/servizi** → completa §12, la scala di criticità e la *Mappatura BIA → impatto*.
2. **Fattori di applicabilità dei rischi**: i valori nel seed sono una proposta (rischi con fattori: R05, R09, R14, R15, R20, R21, R23, R24, R27, R29, R35, R40, R41, R42, R43, R44; gli altri rischi di sistema sono sempre applicabili). Da validare.
3. **Soglia di accettabilità**: proposta = 24 (confine verde/giallo).
4. **Domande dei questionari** (fabbisogno, classificazione, analisi rischi, questionario fornitore) e regole di esito → caricate più avanti dall'editor.
5. **Scadenze di notifica** in §10.4: valori iniziali da far verificare all'Ufficio legale.
6. **Esposizione del portale fornitori** verso Internet: da concordare con chi gestisce rete e sicurezza perimetrale.
7. **Categorie incidente** e filtro GLPI (categorie ITIL usate per gli incidenti di sicurezza).

---

## 21. Test minimi richiesti

- Calcoli: punteggio, impatto max R/I/D, fascia, soglia, proposta gruppo (tutte le combinazioni di fattori), applicabilità, criticità di riferimento (max), priorità (con parità), residuo atteso, criticità del sistema dai processi, scadenze di notifica, % conformità.
- Vincoli di stato di §5.8 e guard di §15.
- Import: idempotenza (doppio import = nessun duplicato), anteprima con errori, round-trip export→import.
- Seed: 45 scenari, 323 requisiti, 672 collegamenti dopo il caricamento.
- Portale: isolamento del token (§9.6), scadenze, OTP.
- GLPI: sincronizzazione con client finto (fixture), deduplica, non sovrascrittura dei campi GRaCe.
- Permessi: ambito dati "mia articolazione" / "assegnati a me".

## Glossario
**Sistema informativo e di rete**: vedi §4.1. **Gruppo omogeneo**: insieme di sistemi valutati insieme. **Rischio inerente**: prima dei controlli esistenti. **Rischio residuo attuale**: con i controlli esistenti. **Rischio residuo atteso**: dopo le misure ulteriori del piano. **Articolazione**: unità organizzativa interna (Organizzazione non fornitore). **Fornitura**: contratto con un fornitore. **Bene ICT**: bene incluso nel PSNC. **Organi**: Organi di amministrazione e direttivi.
