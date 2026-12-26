# Piano: recommender di film e serie (fase 1)

Aggiornato al 25/12/2026.

## Obiettivo

Una webapp pubblica che consiglia film e serie TV:

- inclusi nei miei servizi di streaming attivi. I titoli solo a noleggio o in vendita non vengono mai mostrati;
- disponibili in lingua originale e, se la lingua originale non è l'italiano, con sottotitoli in italiano o inglese.

I libri (Goodreads, Kindle, MLOL) sono la fase 2, descritta in [books-plan.md](books-plan.md). Apple Books è escluso: senza un Mac la libreria non si può leggere in modo automatico.

## Architettura

GitHub Actions fa i calcoli, Firebase ospita la webapp, TMDB conserva voti e watchlist. Non c'è nessun server da gestire.

| Componente | Ruolo | Dove gira |
| --- | --- | --- |
| Repository GitHub (pubblico) | Contiene codice e documentazione | GitHub |
| Pipeline (Python) | Sincronizza le fonti, applica i filtri e calcola le raccomandazioni | GitHub Actions, ogni notte; anche in locale |
| Importatori locali | Leggono le fonti che richiedono un login o un export manuale (CSV di IMDb, export GDPR dei servizi) e scrivono su TMDB | PC locale |
| Webapp online | Mostra i consigli e raccoglie le risposte, anche a PC spento | Firebase (Hosting, Firestore, Authentication) |
| Webapp locale | Stesse pagine, più il recupero delle serie viste; scrive subito su TMDB | PC locale |

### Versione online

Le pagine sono le stesse in locale e online: cambia solo `/backend.js`, che in locale è `web/backend-local.js` (parla con `pipeline/app_server.py`) e online `web/backend-firebase.js` (parla con Firestore).

1. Il job notturno pubblica in Firestore i consigli e, a parte, i titoli già visti, che la pagina scarica solo quando servono (`pipeline/cloud.py`).
2. Le risposte date online restano in Firestore e hanno effetto subito sull'elenco mostrato.
3. All'aggiornamento successivo il job le registra su TMDB e nei dati, ricalcola i consigli e poi ritira le risposte registrate. Se qualcosa si interrompe prima, le risposte restano e si riprova; quelle cambiate durante il calcolo valgono per il giro dopo.

Quindi un voto dato online arriva su TMDB **con l'aggiornamento successivo**, non subito.

**Accesso**: serve l'accesso con Google, e le regole di Firestore (`firestore.rules`) ammettono un solo account, indicato nel documento `config/access`. Anche la consultazione è protetta, perché i consigli citano i miei voti.

La pagina `/serie` non è online: usa ricerche TMDB in tempo reale e resta sul PC.

### Hosting comune ai progetti personali

Questo progetto, `contenuti_firebase` e i prossimi (per esempio gli avvisi sugli sconti Amazon) hanno repository e sviluppo separati, ma la stessa infrastruttura gratuita:

- un solo progetto Firebase, `contenuti-angian`, con piano Spark, che non prevede addebiti: oltre le soglie il servizio si ferma fino al giorno dopo;
- un sito Hosting per ogni app, con il proprio indirizzo. La pagina di ingresso comune è <https://contenuti-angian.web.app>, che nella sezione *Recommendation* rimanda a film e serie e a libri. I libri sono una pagina dello stesso sito dei film, per avere un solo accesso.
- in Firestore ogni app sta sotto `apps/<nome>`;
- i lavori periodici girano su GitHub Actions. Le Cloud Functions richiedono il piano a consumo e non si usano.

Le **regole di Firestore sono uniche per tutto il progetto Firebase**: stanno in questo repository e pubblicarne altre da un altro repository le sostituirebbe.

Limite noto: gli orari di GitHub Actions sono indicativi (il primo aggiornamento programmato è partito circa 7 ore dopo). Per un aggiornamento notturno va bene. Per lavori che devono essere puntuali servirà un servizio esterno che avvii il workflow.

### Pubblicazione

Il sito è <https://cosa-guardo-angian.web.app>, pubblicato il 25/12/2026. Dopo una modifica alle pagine o alle regole si ripubblica con `firebase deploy --only hosting,firestore:rules`; i consigli li aggiorna il job notturno.

- **Firestore**: database `(default)` a Milano (`europe-west8`).
- **Accesso con Google**: il sito è tra i domini autorizzati di Authentication.
- **Account di servizio** `recommender-nightly`, con il solo ruolo *Cloud Datastore User*: è l'identità con cui il job notturno legge e scrive in Firestore. La chiave è nel secret `FIREBASE_SERVICE_ACCOUNT` di `multirecommender-data`; senza il secret il job salta la parte online.
- **Autorizzare un account**: si apre il sito e si entra; la pagina mostra il codice dell'account, da autorizzare con il comando qui sotto. L'account autorizzato è uno solo: un nuovo codice sostituisce il precedente.

```
pip install -r requirements-cloud.txt
FIREBASE_SERVICE_ACCOUNT="$(cat <file della chiave>)" python3 -m pipeline.cloud authorize <codice>
```

Con `publish` al posto di `authorize <codice>` si pubblicano i consigli calcolati in locale. Per provare senza toccare il progetto reale ci sono gli emulatori (`firebase emulators:start --project demo-recommender`, con Java 25 o successivo).

### Dati fuori dal repository

Il repository è pubblico. Restano fuori: token e sessione TMDB (`.env` in locale, secret su Actions), chiave Firebase (secret su Actions), gli export grezzi in `data/raw/` e tutti i dati personali che ne derivano, consigli compresi.

## Protezione dei dati

- Voti e watchlist esistono in due copie: sull'account TMDB e nei file JSON locali. TMDB non conserva le date dei voti IMDb, che restano solo in locale e nei CSV.
- I dati personali stanno nel repository **privato** `angian00/multirecommender-data`, clonato accanto a questo: è il punto comune tra PC e GitHub Actions e anche il backup. `python3 -m pipeline.data_sync` unisce le modifiche record per record (se un record è cambiato in due posti vince chi sincronizza) e crea un commit. La webapp locale lo fa all'avvio e 30 secondi dopo l'ultima risposta.
- La sincronizzazione si ferma se da una raccolta mancano più di 20 record. Per ripristinare si copiano i file da un commit precedente in `data/`.
- Gli export CSV originali non sono nel repository: vanno conservati a parte.
- I dati sono salvati come **JSON ordinato e formattato, un file per collezione**, così le differenze tra due versioni sono leggibili riga per riga.
- Il salvataggio di una collezione viene **rifiutato se farebbe sparire dei record**, a meno che la riduzione non sia autorizzata esplicitamente. È la protezione contro le cancellazioni accidentali da sincronizzazione.
- Branch principale da proteggere su GitHub: niente force push né cancellazione.

## Fonti dei dati

| Fonte | Dati | Accesso | Frequenza |
| --- | --- | --- | --- |
| IMDb | Voti e watchlist storici (con le date) | Export CSV manuale, import una tantum | Una volta |
| TMDB | Voti e watchlist (fonte di verità dopo la migrazione), metadati, lingua originale, titoli consigliati | API ufficiale gratuita (chiave API e sessione utente) | Ogni notte |
| JustWatch | Disponibilità in Italia per servizio (solo offerte in abbonamento o gratuite), lingue audio e sottotitoli quando presenti | API GraphQL non ufficiale | Ogni notte |
| Export GDPR dei servizi | Storico delle visioni di Prime Video, HBO Max, NOW, Disney+ | Import locale degli archivi ricevuti (vedi `docs/streaming-data-requests.md`) | Una tantum |

I voti di IMDb sono la base storica. Dopo la migrazione su TMDB le nuove visioni si registrano lì. Le date dei voti di IMDb restano nei dati locali, perché TMDB non le conserva.

## Modello dei dati

Tutti gli ID sono quelli TMDB, con l'ID IMDb come riferimento esterno.

I file in `data/` contengono dati personali e non vanno nel repository pubblico.

- `data/titles.json`: titoli noti (film o serie), con ID TMDB e IMDb, titolo originale e italiano, anno e lingua originale.
- `data/ratings.json`: i miei voti, con titolo, voto da 1 a 10, data e fonte (`imdb`, `tmdb`).
- `data/views.json`: le mie visioni, con titolo, episodio se presente, data e fonte (`prime-gdpr`, `tmdb`, …).
- `data/watchlist.json`: la watchlist.
- `data/availability.json`: le offerte attuali in Italia sui miei servizi, con lingue audio e sottotitoli e il livello di confidenza della verifica linguistica.
- `data/recommendations.json`: le raccomandazioni calcolate, con punteggio e motivazione.
- `config/services.json`: i miei servizi attivi e le regole linguistiche per servizio.

## Filtro lingua

Un titolo passa il filtro se il servizio offre l'audio nella lingua originale e, quando la lingua originale non è l'italiano, sottotitoli in italiano o in inglese.

- **Lingua originale**: da TMDB (`original_language`).
- **Audio e sottotitoli**: dai dati JustWatch quando ci sono. In mancanza si usa una regola di default per servizio, con un livello di confidenza mostrato nella webapp:

| Confidenza | Quando |
| --- | --- |
| Verificato | Audio e sottotitoli presenti nei dati JustWatch o letti dalla pagina del titolo |
| Probabile | Nessun dato, ma il servizio offre di norma la versione originale sottotitolata (Disney+, Prime Video, NOW, HBO Max) |
| Da verificare | Nessun dato e il servizio spesso offre solo il doppiaggio (RaiPlay, TIMVision) |

Le regole per servizio stanno in `config/services.json` e si possono correggere a mano.

## Recupero delle serie viste

Lo storico IMDb contiene solo 55 serie: molte di quelle viste non sono mai state registrate. Senza questo passaggio il recommender proporrebbe serie già viste e conoscerebbe male i miei gusti.

1. **Proposta dei candidati**: una lista di serie che probabilmente ho visto, dalle più probabili:
    - quelle trovate negli export GDPR (Prime Video, HBO Max), quando arrivano;
    - quelle simili alle serie già votate;
    - le più popolari in Italia dagli anni '90 a oggi, comprese quelle non più disponibili sui miei servizi.
2. **Revisione rapida**: una pagina locale con le locandine e una risposta con un clic per ogni serie:
    - *vista*, con voto da 1 a 10;
    - *vista, senza voto*;
    - *abbandonata* (non vista per intero), con o senza voto;
    - *non vista*;
    - *da vedere* (va in watchlist).
    C'è anche una ricerca per aggiungere le serie che la lista non propone. A ogni voto alto la lista si aggiorna con serie simili.
3. **Salvataggio**: voti e watchlist vanno su TMDB. TMDB non prevede "vista senza voto" né "abbandonata": questi due stati vanno in due liste private sull'account TMDB. Le risposte *non vista* restano in locale, per non riproporre la stessa domanda.

La pagina gira solo sul PC, perché usa la sessione TMDB. Si può interrompere e riprendere, e riusare per i film e dopo ogni nuovo export.

## Raccomandazioni

Il criterio (candidati, filtri, modello dei gusti, ordine, spiegazioni) e la sua verifica sono descritti in [recommendation-criteria.md](recommendation-criteria.md).

## Webapp

Pagine HTML e JavaScript senza build, in `web/`:

- **Cosa guardo stasera** (`/`): consigliati e watchlist disponibile, con filtri per tipo, servizio, genere e certezza della lingua. Da ogni scheda si apre il titolo sul servizio e si registra una risposta.
- Nella stessa pagina, **Già visti**: tutti i titoli votati o visti, con ricerca, ordine per data o voto, voto modificabile e servizi su cui sono disponibili oggi. Ogni scheda rimanda a TMDB.
- **L'hai vista?** (`/serie`, solo in locale): recupero delle serie già viste.

Stati previsti: finita, in corso o abbandonata (con o senza voto), da vedere, non mi interessa. TMDB conserva voti e watchlist; vista senza voto, abbandonata e in corso vanno in tre liste private.

Per la rete locale: `python3 -m pipeline.app_server --lan --port 4173`, con accesso tramite codice nel link.

## Risultati dello spike su JustWatch (24/12/2026)

L'API GraphQL (`https://apis.justwatch.com/graphql`, senza autenticazione) fornisce per l'Italia tutto ciò che serve:

- gli ID esterni (`imdbId`, `tmdbId`), quindi il collegamento con TMDB e IMDb è diretto;
- le offerte per servizio con il tipo (`FLATRATE` = in abbonamento, `RENT` = noleggio, `BUY` = acquisto), la qualità (`SD`, `HD`, `_4K`) e il prezzo (stringa in formato italiano, es. `"2,99€"`);
- le liste `audioLanguages` e `subtitleLanguages` per offerta.

Copertura dei dati linguistici sui 100 film e le 100 serie più popolari di ogni servizio (73 film per TIMVision):

| Servizio | Audio (film / serie) | Sottotitoli (film / serie) |
| --- | --- | --- |
| Prime Video | 100% / 100% | 92% / 92% |
| Disney+ | 99% / 100% | 95% / 94% |
| HBO Max, NOW, RaiPlay, TIMVision | 0% | 0% |

Per gli ultimi quattro servizi JustWatch non dà mai le lingue: vale la regola di default, oppure serve un'altra fonte.

ID dei servizi in Italia:

| Servizio | `technicalName` | `packageId` | Uso |
| --- | --- | --- | --- |
| Amazon Prime Video | `amazonprimevideo` | 119 | Abbonamento attivo |
| HBO Max | `max` | 1899 | Abbonamento attivo |
| Disney+ | `disneyplus` | 337 | Abbonamento attivo |
| RaiPlay | `raiplay` | 222 | Gratuito |
| TIMVision | `timvision` | 109 | Abbonamento attivo |
| NOW | `nowtv` | 39 | Abbonamento attivo |

Si usano solo le offerte di tipo `FLATRATE`, `FREE` e `ADS` di questi servizi; `RENT` e `BUY` si scartano. Le offerte "Amazon Channel" (decine di canali a pagamento dentro Prime Video) non sono incluse nell'abbonamento Prime: vanno escluse.

## Tappe

1. **Spike tecnico** (fatto, vedi sopra): verificare con dati reali che JustWatch fornisca davvero offerte, prezzi e lingue per l'Italia sui miei servizi, e individuare gli ID dei servizi.
2. **Import IMDb** (fatto: 2.491 titoli da due account, tutti collegati): dai CSV ai dati locali, con collegamento a TMDB e report dei titoli non trovati.
3. **Migrazione su TMDB** (fatta: 2.397 voti e 94 titoli in watchlist): caricare voti e watchlist sull'account TMDB (con prova a vuoto prima).
4. **Recupero delle serie viste** (pagina pronta, 364 risposte): pagina locale di revisione rapida (vedi sopra).
5. **Raccomandazioni e interfaccia locale** (fatto): `python3 -m pipeline.recommend` aggiorna i consigli.
6. **Aggiornamento notturno** (fatto): il workflow `nightly.yml` di `multirecommender-data` legge i voti da TMDB, scarica i cataloghi, ricalcola i consigli e aggiorna le liste. I consigli vanno nel ramo `recommendations`, senza storia perché rigenerabili.
7. **Webapp online** su Firebase (pubblicata, vedi [Pubblicazione](#pubblicazione)).
8. **Import degli export GDPR**, man mano che arrivano.

## Cosa serve per partire

- [x] Token API di TMDB: in `.env` come `TMDB_API_KEY`. È un token v4, da inviare nell'header `Authorization: Bearer`.
- [x] L'export CSV dei voti di IMDb, in `data/raw/`.
- [x] Repository GitHub: `angian00/multirecommender`, pubblico.
