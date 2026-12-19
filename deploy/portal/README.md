# Portale fornitori: come esporre solo quello

GRaCe è on-prem: **non si pubblica l'applicazione**, solo il portale dove i fornitori compilano il questionario.
La decisione di esporlo su Internet è di chi gestisce la rete e la sicurezza perimetrale (specifica §20.6): qui c'è solo lo strumento tecnico.

## Cosa c'è
- `Caddyfile` (questa cartella): inoltra **solo** `/api/portal/*` al backend e serve la pagina `/portal/<token>` con i suoi file statici.
  `/api/*` (tutto il resto), `/django-admin/*`, il login interno e ogni altro percorso rispondono 404.
- Servizio `portal-web` in `docker-compose.yml`, nel profilo `portal` (non parte da solo).

## Attivazione
1. In `.env`: `GRC_PORTAL_SITE_ADDRESS` (es. `portale.azienda.it`, oppure `:8081` dietro un reverse proxy/WAF che fa il TLS) e `GRC_PORTAL_TLS`
   (`letsencrypt`, `internal`, `custom` oppure `off`). Aggiungi l'hostname a `GRC_ALLOWED_HOSTS`.
2. `docker compose --profile portal up -d --build`
3. In GRaCe → Amministrazione → Portale fornitori: imposta l'**URL pubblico** (quello dei link nelle email).
4. Pubblica **solo** la porta del servizio `portal-web` (`GRC_PORTAL_PORT`, default 8081); il `web` principale resta interno.

## Cosa fa il backend
- Ogni link è personale (token casuale, salvato solo come hash), legato a un solo assessment e a un solo contatto; scade con l'assessment (+7 giorni).
- All'apertura il fornitore riceve un codice monouso via email (10 minuti, 5 tentativi); poi ha una sessione breve (cookie `HttpOnly`, `SameSite=Strict`, solo `/api/portal/`).
- Limitazione di frequenza e registro di ogni accesso (IP, user-agent, esito) nella scheda dell'assessment.
- Allegati: pdf, docx, xlsx, pptx, odt, ods, csv, txt, png, jpg; 10 MB; il contenuto deve corrispondere al tipo.

## Controlli consigliati davanti al portale
Un WAF o un reverse proxy che inoltri solo gli host e i percorsi sopra, limiti di richieste per IP, nessun accesso dalla rete interna al contrario.
Se il portale e GRaCe stanno su host diversi, il backend deve essere raggiungibile da `portal-web` ma non da Internet.
