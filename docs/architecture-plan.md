# Piano: recommender di film e serie (fase 1)

Aggiornato al 24/12/2026.

## Obiettivo

Una webapp pubblica che consiglia film e serie TV:

- inclusi nei miei servizi di streaming attivi. I titoli solo a noleggio o in vendita non vengono mai mostrati;
- disponibili in lingua originale e, se la lingua originale non è l'italiano, con sottotitoli in italiano o inglese.

I libri (Goodreads, Kindle, MLOL) sono rimandati a una fase successiva. Apple Books è escluso: senza un Mac la libreria non si può leggere in modo automatico.

## Architettura

GitHub fa da database, da motore di calcolo e da hosting. Non c'è nessun server.

| Componente | Ruolo | Dove gira |
| --- | --- | --- |
| Repository GitHub (privato) | Contiene i dati (visioni, voti, cataloghi, raccomandazioni) come file JSON versionati | GitHub |
| Pipeline (Python) | Sincronizza le fonti, applica i filtri e calcola le raccomandazioni | GitHub Actions, ogni notte; anche in locale |
| Importatori locali | Leggono le fonti che richiedono un login o un export manuale (CSV di IMDb, export GDPR dei servizi) | PC locale, poi `git push` |
| Webapp | Sito statico che legge i JSON e mostra raccomandazioni e storico | Hosting statico (vedi sotto) |

La webapp è in **sola lettura**. Le nuove visioni si registrano su TMDB e il job notturno le importa. Le scritture dirette dalla webapp, tramite un Cloudflare Worker, si aggiungeranno solo se servono.

### Hosting della webapp

Con il piano gratuito di GitHub, Pages funziona solo per i repository pubblici. Poiché il repository è privato, le opzioni sono:

- **Cloudflare Pages** (proposta): gratuito, pubblica anche da un repository privato. Il sito è pubblico, il codice e i dati grezzi no.
- Rendere pubblico il repository e usare GitHub Pages.
- GitHub Pro, a pagamento, che abilita Pages sui repository privati.

Anche i minuti di GitHub Actions sono limitati per i repository privati (2.000 al mese nel piano gratuito): un job notturno di pochi minuti ci rientra ampiamente.

## Protezione dei dati

- Ogni modifica ai dati è un commit: lo storico git è il backup. Uno stato passato si recupera con `git revert` o `git checkout <commit> -- data/`.
- I dati sono salvati come **JSON ordinato e formattato, un file per collezione**, non come SQLite. Così le differenze tra un commit e l'altro sono leggibili riga per riga e una cancellazione anomala si vede subito.
- La pipeline rifiuta il commit se il numero di visioni o di voti **diminuisce** rispetto alla versione precedente, a meno che la riduzione non sia autorizzata esplicitamente. È la protezione principale contro le cancellazioni accidentali da sincronizzazione.
- Niente force push sul branch principale. La protezione automatica dei branch richiede un piano a pagamento per i repository privati, quindi è una regola di lavoro, non un blocco tecnico.

## Fonti dei dati

| Fonte | Dati | Accesso | Frequenza |
| --- | --- | --- | --- |
| IMDb | Voti e watchlist storici (con le date) | Export CSV manuale, import una tantum | Una volta |
| TMDB | Voti e watchlist (fonte di verità dopo la migrazione), metadati, lingua originale, titoli consigliati | API ufficiale gratuita (chiave API e sessione utente) | Ogni notte |
| JustWatch | Disponibilità in Italia per servizio (solo offerte in abbonamento o gratuite), lingue audio e sottotitoli quando presenti | API GraphQL non ufficiale | Ogni notte |
| Export GDPR dei servizi | Storico delle visioni di Prime Video, HBO Max, NOW, Disney+ | Import locale degli archivi ricevuti (vedi `docs/streaming-data-requests.md`) | Una tantum |

I voti di IMDb sono la base storica. Dopo la migrazione su TMDB le nuove visioni si registrano lì. Le date dei voti di IMDb restano nei dati del repository, anche se TMDB non le conserva.

## Modello dei dati

Tutti gli ID sono quelli TMDB, con l'ID IMDb come riferimento esterno.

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

## Raccomandazioni

1. **Candidati**:
    - i titoli consigliati e simili, secondo TMDB, a quelli che ho votato almeno 8;
    - la mia watchlist;
    - i titoli più apprezzati disponibili sui miei servizi.
2. **Esclusioni**: i titoli già visti o votati.
3. **Filtri**: disponibilità sui miei servizi (offerte in abbonamento o gratuite) e lingua.
4. **Punteggio**: affinità con i miei voti (generi, registi, attori in comune con i titoli votati alti), voto medio TMDB, appartenenza alla watchlist.
5. **Motivazione**: una riga per titolo ("perché hai votato 9 *X* e *Y*"). In seguito si potrà generare con un LLM.

## Webapp

Sito statico in HTML e JavaScript senza build complesse. Viste previste:

- **Consigliati**: elenco filtrabile per tipo (film o serie), servizio, livello di confidenza della lingua.
- **Watchlist disponibile**: i titoli della watchlist che oggi si possono vedere.
- **Storico**: visioni e voti.

## Risultati dello spike su JustWatch (24/12/2026)

L'API GraphQL (`https://apis.justwatch.com/graphql`, senza autenticazione) fornisce per l'Italia tutto ciò che serve:

- gli ID esterni (`imdbId`, `tmdbId`), quindi il collegamento con TMDB e IMDb è diretto;
- le offerte per servizio con il tipo (`FLATRATE` = in abbonamento, `RENT` = noleggio, `BUY` = acquisto), la qualità (`SD`, `HD`, `_4K`) e il prezzo (stringa in formato italiano, es. `"2,99€"`);
- le liste `audioLanguages` e `subtitleLanguages` per offerta.

I dati linguistici ci sono per Disney+. Sono vuoti per TIMVision, dove servirà la regola di default per servizio. Per Prime Video in abbonamento, HBO Max, NOW e RaiPlay la copertura va verificata su un campione più ampio.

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

1. **Spike tecnico** (fatto, vedi sopra; resta da allargare il campione per Prime Video, HBO Max, NOW e RaiPlay): verificare con dati reali che JustWatch fornisca davvero offerte, prezzi e lingue per l'Italia sui miei servizi, e individuare gli ID dei servizi.
2. **Import IMDb**: dal CSV ai dati del repository, con collegamento a TMDB e report dei titoli non trovati.
3. **Migrazione su TMDB**: caricare voti e watchlist sull'account TMDB (con prova a vuoto prima).
4. **Pipeline notturna**: sincronizzazione da TMDB e JustWatch, filtri, raccomandazioni, controllo anti-cancellazione, commit.
5. **Webapp** sull'hosting scelto.
6. **Import degli export GDPR**, man mano che arrivano.

## Cosa serve per partire

- [x] Token API di TMDB: in `.env` come `TMDB_API_KEY`. È un token v4, da inviare nell'header `Authorization: Bearer`.
- [ ] L'export CSV di IMDb: voti ed eventualmente watchlist, da mettere in `data/raw/`.
- [x] Repository GitHub: `angian00/multirecommender`, privato.
- [ ] La scelta dell'hosting della webapp.
