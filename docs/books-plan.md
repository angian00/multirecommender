# Piano: recommender di libri (fase 2)

Aggiornato al 25/12/2026. Architettura generale e hosting: [architecture-plan.md](architecture-plan.md).

## Obiettivo

Consigliare libri dai miei voti di Goodreads e portarmi in fretta dove posso leggerli: prestito digitale MLOL (Sistema Bibliotecario di Milano), Kindle o Apple Books.

A differenza dei film, la disponibilità non può filtrare i consigli: in vendita si trova quasi tutto, e MLOL non si può interrogare in automatico. I consigli si calcolano quindi sui gusti e la disponibilità si controlla dalla scheda.

## Punto di partenza

L'export di Goodreads contiene 1.035 libri: 952 letti (950 con voto) e 83 da leggere; 913 hanno l'ISBN. Il voto medio è alto e quasi tutti gli autori compaiono una o due volte (690 autori, solo 51 con almeno 3 libri), quindi l'autore da solo prevede poco: errore 0,90 contro 0,91 usando la semplice media. Servono dati esterni.

`python3 -m pipeline.import_goodreads <file.csv>` salva la libreria in `data/books.json`, escluso dal repository pubblico e copiato in quello privato. Goodreads non ha più API pubbliche: per aggiornare i voti si rifà l'export e si rilancia il comando.

## Libreria Kindle

`python3 -m pipeline.import_kindle data/raw/Kindle` legge l'export GDPR di Amazon (ricevuto il 26/12/2026) e salva in `data/kindle.json` un record per ebook: provenienza, data di acquisto, minuti di lettura, ultima lettura, data di fine e libro corrispondente su Goodreads. Degli oltre 90 file ne servono sei; dispositivi, notifiche, email e annotazioni non vengono letti.

- 93 ebook distinti e un dizionario: 49 già registrati come letti su Goodreads, 8 finiti ma non registrati, 37 iniziati o mai aperti. Questi ultimi sono i primi candidati: sono già accessibili.
- I tempi di lettura partono da febbraio 2023: quasi 377 ore.
- Un libro iniziato e lasciato non è per forza un libro non gradito: non lo si usa come voto.
- I 1.764 titoli che Amazon mi consiglia sono quasi tutti seguiti di serie gialle: non si usano come proposte.

## Fonti

Criteri: completezza del catalogo (soprattutto italiano), apertura dei dati, indipendenza da aziende aggressive nella monetizzazione. Le piattaforme di lettura nascono, chiudono e cambiano proprietario (aNobii, l'API di Goodreads): nessuna deve essere indispensabile.

**L'archivio principale sono i miei dati** (`data/books.json` e le risposte, con copia nel repository privato), non l'account di una piattaforma. Ogni libro ha un identificativo mio, con ISBN e codici esterni come attributi. Le fonti si possono sostituire e ciò che forniscono si conserva in locale.

| Ruolo | Fonte | Chi c'è dietro | Cosa dà | Rischio |
| --- | --- | --- | --- | --- |
| Catalogo italiano | SBN | Biblioteche italiane (ICCU, pubblico) | Edizioni, traduttore, classificazione Dewey | Interfaccia JSON non documentata; condizioni di riuso da verificare |
| Catalogo internazionale | Open Library | Internet Archive | Opere, edizioni, argomenti; copia completa scaricabile ogni mese | Schede povere per i libri italiani |
| Titoli simili, voti, tag | Hardcover (da misurare) | Piccola società autofinanziata | Circa 100 simili per libro, voto medio, tag | API in beta; codice non aperto |
| Dove leggerlo | Apple Books | Apple | Ebook in vendita in Italia, prezzo, genere, descrizione | Usata solo per la disponibilità |

Copertura misurata il 25/12/2026 su 60 miei libri votati scelti a caso, 35 dei quali con ISBN italiano:

| Fonte | Trovati | Italiani | Note |
| --- | --- | --- | --- |
| SBN | 55 | 32 su 35 | 22 con Dewey |
| Open Library | 44 | 21 su 35 | 24 con almeno 3 argomenti, 10 con almeno 20 voti |
| Apple Books | 42 | 21 su 35 | Stesso autore e titolo simile; solo ebook in vendita |
| Inventaire | 20 | 8 su 35 | Dati aperti CC0, solo ricerca per ISBN |

Scartate o non utilizzabili:

- **Goodreads** (Amazon): nessuna API, solo export manuale. I dataset accademici derivati sono riservati alla ricerca; goodbooks-10k contiene solo 197 dei miei 950 libri votati.
- **StoryGraph**: indipendente, ma senza API e senza una data prevista.
- **Readwise Books**: ha un'API e sincronizza gli scaffali di Goodreads, ma riguarda la propria libreria, non un catalogo con titoli simili.
- **Google Books**: senza chiave risponde "troppe richieste"; non misurata.
- **LibraryThing, Literal, TasteDive, aNobii**: documentazione non leggibile o prova non riuscita; non misurate.

Se Hardcover non bastasse o chiudesse, i candidati si possono generare da autori, argomenti e classificazione dei cataloghi aperti, oppure farli proporre a un modello linguistico partendo dai libri amati e verificarli su SBN e Open Library.

## MLOL

Non esiste un'API pubblica documentata. Sul sito di Milano la ricerca è protetta da una verifica anti-robot e `robots.txt` esclude ricerca e schede per tutti i programmi. Un controllo automatico, anche con le mie credenziali, aggirerebbe questi limiti: **non si fa**.

Soluzione: ogni scheda ha il pulsante **Cerca su MLOL**, che apre nel mio browser `https://milano.medialibrary.it/search?q=<titolo e autore>`. Il risultato si può annotare con un tocco (*c'è*, *non c'è*, con la data), così l'elenco si può filtrare e non si cerca due volte lo stesso libro. Se in futuro MLOL o la biblioteca offrissero un accesso ai dati del catalogo, si automatizza questo passaggio.

## Dove leggere: collegamenti

Per i libri non esiste un equivalente di JustWatch: i comparatori trovati (ricerca del 26/12/2026) confrontano prezzi di librerie, non coprono in modo verificabile il mercato italiano e non considerano MLOL. I collegamenti si costruiscono quindi per ogni servizio (`pipeline/book_links.py`):

| Servizio | Collegamento | Disponibilità verificata |
| --- | --- | --- |
| Kindle, ebook già miei | scheda Amazon, dal codice ASIN dell'export | sì |
| Kindle, altri libri | ricerca su amazon.it limitata agli ebook | no |
| Apple Books | scheda del libro, dall'API di ricerca pubblica di Apple | sì, con prezzo (cache di 30 giorni); link mostrato solo sotto i 10 euro |
| MLOL | ricerca sul sito di Milano | no |

L'API ufficiale di Amazon (Creators API) richiede l'iscrizione al programma di affiliazione e almeno 10 vendite negli ultimi 30 giorni: non è utilizzabile per un progetto personale. Leggere le pagine di Amazon in automatico è escluso.

## Titolo originale

Serve per riconoscere lo stesso libro in edizioni e lingue diverse. Nessuna fonte basta da sola: su 40 miei libri, quasi tutti traduzioni, Wikidata lo trova per 20, Open Library per 8, SBN per 1; almeno una fonte per 24. Wikidata va interrogato lentamente (una richiesta ogni 4 secondi).

## Consigli

Si parte senza Hardcover:

1. **Proposte**: un modello linguistico legge i miei voti e propone libri, con titolo originale, voto previsto e motivo (`data/book_proposals.json`). Per ora lo si fa in una sessione di Claude Code, quando serve: i gusti in fatto di libri cambiano lentamente e non c'è bisogno di un aggiornamento notturno.
2. **Verifica** (`python3 -m pipeline.book_suggestions data/book_proposals.json`): ogni libro deve esistere su Open Library con quell'autore e non deve essere già in libreria, neppure in traduzione. Così si eliminano i titoli inventati. Può scartare anche libri veri, con autori sotto pseudonimo o traslitterati in modo insolito.
3. **Ordine**: per voto previsto.
4. **Elenco leggibile** (`python3 -m pipeline.reading_list`): scrive `data/consigli-libri.md`.

Le proposte hanno quattro provenienze: ebook già acquistati, mia lista personale di libri da leggere, "da leggere" di Goodreads, libri nuovi. Un libro presente in più elenchi compare una volta sola. Se nella lista personale c'è solo un autore, si propone un suo titolo.

Regola: niente biografie, anche romanzate, di persone di cui ho già letto una biografia.

Leggo in italiano e in inglese. Per i libri scritti in inglese ho una preferenza per l'originale: titolo e collegamenti puntano all'edizione inglese; su Apple Books si ripiega su quella italiana solo se l'originale manca o costa almeno 10 euro. Fa eccezione MLOL, che ha pochissimi libri in lingua originale: si cerca sempre il titolo italiano. Per le altre lingue si propone la traduzione italiana. La lingua originale sta nel campo `language` di ogni proposta.

### Quanto prevede

Prova cieca del 25/12/2026: 80 libri votati scelti a caso, voti previsti prima di vedere quelli veri, conoscendo gli altri 870.

| Metodo | Errore (RMSE) | Correlazione con i miei voti |
| --- | --- | --- |
| Voto medio per tutti | 0,92 | 0 |
| Modello statistico su Open Library (autore, argomenti, voto pubblico) | 0,93 | 0,05 |
| Modello linguistico | 0,83 | 0,42 (intervallo 0,15-0,62) |

Su tutti i 950 libri il modello statistico arriva a una correlazione di 0,14, e a 0,23 usando i miei scaffali, che per i libri nuovi non esistono. Il modello linguistico è quindi il segnale migliore, ma resta una stima: 80 libri sono pochi e tra i 20 più promettenti quelli da 4 o 5 erano il 75%, contro il 65% sull'intero campione.

Hardcover si aggiunge solo se, sugli stessi 80 libri, migliora questi numeri.

## Interfaccia

Pagina `/libri` sullo stesso sito dei film (https://cosa-guardo-angian.web.app/libri), così basta un solo accesso con Google. È collegata alla voce "Libri" della sezione *Recommendation* e alla pagina dei film. È solo online: la webapp locale non la include.

- **Elenchi**: consigliati; da leggere (mia lista, Goodreads e libri segnati sul sito); già letti, in lettura o abbandonati.
- **Filtri**: provenienza, dove leggerlo (Apple Books sotto i 10 euro, trovati su MLOL, MLOL da controllare), categoria, ricerca per titolo o autore.
- **Risposte**: voto da 1 a 5, letto senza voto, in lettura, abbandonato, da leggere, non mi interessa, esito MLOL.
- **Aggiungi libro**: mette un libro tra quelli da leggere partendo da titolo e autore, da un ISBN o dall'indirizzo di una pagina (`web/book-add.js`). La ricerca avviene nel browser su Open Library, anche con il titolo italiano; se il libro non c'è, si scrive a mano. Categoria e lingua originale sono obbligatorie. Dagli indirizzi si ricavano solo le parole e i codici che contengono, senza leggere le pagine: quelli di MLOL e gli indirizzi brevi di Amazon non contengono il titolo, che va scritto, a meno di usare il segnalibro. I link di MLOL e Kindle restano salvati con il libro. Se il libro è già in un elenco si usa quello, senza duplicarlo. I libri aggiunti non hanno voto previsto; il link ad Apple Books arriva con l'aggiornamento notturno. Restano in `book_answers.json` e nei CSV per Goodreads compaiono come `to-read`.
- **Link salvati**: ogni libro può avere il link esatto alla scheda MLOL e a quella Kindle, che sostituisce la ricerca. Si assegna in due modi: incollandolo nella scheda, o con un segnalibro (bookmarklet) che si tocca sulla pagina del libro. Il segnalibro apre `/libri#link=…&title=…` con indirizzo e titolo della pagina, e il sito propone il libro a cui assegnarlo (`web/book-links.js`) o di aggiungerlo come nuovo. Sulle pagine di altri siti, come Goodreads, serve solo ad aggiungere. Funziona anche in Safari su iPad, dove Chrome non ammette estensioni e quelle di Safari richiedono un Mac. Non c'è nessuna lettura automatica di MLOL o Amazon. I test sono in `tests/book-links.test.mjs` (`node --test tests/*.mjs`).
- **Prezzo Kindle**: i libri con un link Kindle salvato mostrano il prezzo nell'elenco e hanno una provenienza a parte, "Disponibili su Kindle", distinta dagli ebook già acquistati; conservano anche la provenienza di partenza. Il prezzo lo legge il segnalibro dalla pagina aperta, oppure si scrive nella scheda. Non si aggiorna da solo, perché Amazon non si interroga automaticamente: nella scheda c'è il giorno in cui è stato visto e per aggiornarlo si tocca di nuovo il segnalibro.
- **Categoria**: una sola per libro e obbligatoria. Sono i 30 scaffali che uso su Goodreads, con lo stesso nome (`CATEGORIES` in `pipeline/book_answers.py`). I consigli arrivano già con una categoria, che si può cambiare. L'import segnala i libri di Goodreads che non ne hanno una o ne hanno più di una.
- **Riassunto**: nella scheda dei libri consigliati, scritto dal modello linguistico insieme alla proposta. Può contenere imprecisioni.
- **Data di fine lettura**: registrata con ogni libro letto. Parte dal giorno in cui do il voto e si può cambiare. Per i libri già letti resta quella di Goodreads; se manca, cambiare voto non la inventa.

Le risposte restano in Firestore (`apps/books/answers`) fino all'aggiornamento notturno: `python3 -m pipeline.books_online` le registra in `data/book_answers.json`, nel repository privato, e ripubblica consigli e libreria. Prevalgono sui dati di Goodreads e contano nella generazione successiva: un libro letto o scartato non viene riproposto.

### Allineamento periodico con Goodreads

Goodreads non ha un'API, ma permette di esportare e importare un CSV a mano da <https://www.goodreads.com/review/import>. Ogni tre mesi:

1. scarico l'export da Goodreads in `data/raw/` e lo importo: `python3 -m pipeline.import_goodreads data/raw/goodreads_library_export.csv`. Entrano i voti dati lì e si vede quali risposte del sito sono già allineate;
2. `python3 -m pipeline.export_goodreads` prepara in `data/goodreads_upload/` due file: `nuovi.csv`, con i libri che su Goodreads non ci sono, e `cambiati.csv`, con quelli già presenti ma con voto, stato, data o categoria diversi. Elenca a parte i casi da fare a mano;
3. carico i file nella stessa pagina di Goodreads;
4. ripeto il punto 1 con un nuovo export: quello che è arrivato risulta allineato, il resto rimane da portare.

La pagina dei libri lo ricorda quando l'ultimo import ha più di 90 giorni. Le risposte date sul sito arrivano nei CSV dopo l'aggiornamento notturno.

Regole (`pipeline/goodreads.py`):

- una risposta è da portare finché l'export di Goodreads non riporta gli stessi dati; non serve ricordare che cosa è stato caricato;
- quando è allineata si svuota e torna a valere Goodreads, così un voto cambiato lì in seguito non viene coperto. Finché non è allineata vale la risposta del sito;
- un libro nuovo, una volta su Goodreads, prende la chiave di Goodreads e conserva link ed esito MLOL;
- per i libri nuovi l'ISBN si cerca nella lingua in cui leggo il libro: su SBN per le edizioni italiane, altrimenti su Open Library;
- "abbandonato" non ha uno stato standard su Goodreads: si fa a mano. "Non mi interessa" resta solo nei miei dati.

Che cosa fa davvero l'importazione di Goodreads, visto con due caricamenti il 26/12/2026:

- aggiunge i libri nuovi, con voto, stato e categoria giusti;
- ai libri già presenti aggiorna il voto e aggiunge la categoria, ma non toglie gli scaffali vecchi e non sposta il libro da "to-read" a "read": sono correzioni da fare a mano;
- la data di fine lettura al primo caricamento non è arrivata; dopo il secondo c'è, ma ci sono state anche correzioni a mano, quindi va controllata.

`export_goodreads` elenca a parte tutto quello che va fatto a mano. La data di fine lettura è facoltativa: se non c'è, non viene richiesta.

## Tappe

1. **Import della libreria** (fatto).
2. **Prima selezione** (fatta): proposte verificate e prova cieca.
3. **Interfaccia** online (fatta).
4. **Riscontro** dalle risposte sul sito: quali proposte mi interessano davvero.
5. **Allineamento con Goodreads**, ogni tre mesi: provato con un primo caricamento.
6. **Hardcover**, solo se migliora le previsioni.
