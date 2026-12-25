# Piano: recommender di libri (fase 2)

Aggiornato al 25/12/2026. Architettura generale e hosting: [architecture-plan.md](architecture-plan.md).

## Obiettivo

Consigliare libri dai miei voti di Goodreads e portarmi in fretta dove posso leggerli: prestito digitale MLOL (Sistema Bibliotecario di Milano), Kindle o Apple Books.

A differenza dei film, la disponibilità non può filtrare i consigli: in vendita si trova quasi tutto, e MLOL non si può interrogare in automatico. I consigli si calcolano quindi sui gusti e la disponibilità si controlla dalla scheda.

## Punto di partenza

L'export di Goodreads contiene 1.035 libri: 952 letti (950 con voto) e 83 da leggere; 913 hanno l'ISBN. Il voto medio è alto e quasi tutti gli autori compaiono una o due volte (690 autori, solo 51 con almeno 3 libri), quindi l'autore da solo prevede poco: errore 0,90 contro 0,91 usando la semplice media. Servono dati esterni.

`python3 -m pipeline.import_goodreads <file.csv>` salva la libreria in `data/books.json`, escluso dal repository pubblico e copiato in quello privato. Goodreads non ha più API pubbliche: per aggiornare i voti si rifà l'export e si rilancia il comando.

## Fonti valutate

| Fonte | Esito |
| --- | --- |
| Hardcover | **Scelta proposta.** API GraphQL gratuita (in beta), 5.000 richieste al giorno; per ogni libro circa 100 titoli simili, tag e collegamenti ad altre piattaforme. Serve un account con token. Copertura dei miei libri, soprattutto italiani, da misurare |
| Open Library | Integrazione. Su 60 miei libri votati ne trova 49, ma solo 30 con almeno 3 argomenti e 12 con almeno 20 voti |
| goodbooks-10k | Scartata: contiene solo 197 dei miei 950 libri votati |
| Goodreads | Solo export manuale |

## MLOL

Non esiste un'API pubblica documentata. Sul sito di Milano la ricerca è protetta da una verifica anti-robot e `robots.txt` esclude ricerca e schede per tutti i programmi. Un controllo automatico, anche con le mie credenziali, aggirerebbe questi limiti: **non si fa**.

Soluzione: ogni scheda ha il pulsante **Cerca su MLOL**, che apre nel mio browser `https://milano.medialibrary.it/search?q=<titolo e autore>`. Il risultato si può annotare con un tocco (*c'è*, *non c'è*, con la data), così l'elenco si può filtrare e non si cerca due volte lo stesso libro. Se in futuro MLOL o la biblioteca offrissero un accesso ai dati del catalogo, si automatizza questo passaggio.

## Consigli

1. **Candidati**: libri simili a quelli a cui ho dato 4 o 5, più quelli già in "da leggere". Escluse le altre edizioni dei libri letti.
2. **Voto previsto**: modello sui miei voti (tag, autore, epoca, voto pubblico, vicinanza ai libri amati), confrontato con il solo voto pubblico su libri tenuti da parte, come per i film.
3. **Serie**: si propone il volume successivo all'ultimo letto, non uno a caso.
4. **Lingua**: leggo in italiano e in inglese; per gli altri si propone la traduzione. Da confermare.
5. **Spiegazione**: "perché hai dato 5 a …".

## Interfaccia

Sito separato nello stesso progetto Firebase, collegato alla voce "Libri" della sezione *Recommendation*. Stesso accesso e stesso meccanismo di risposte dei film, in `apps/books`: letto (voto da 1 a 5), in lettura, abbandonato, da leggere, non mi interessa. Filtri per genere, lingua ed esito MLOL.

Le risposte date nella webapp restano nei miei dati: Goodreads non permette di scriverle in automatico.

## Tappe

1. **Import della libreria** (fatto).
2. **Copertura di Hardcover**: collegare i miei libri per ISBN e titolo e misurare quanti hanno titoli simili e tag. Serve il token.
3. **Modello e verifica** sui voti tenuti da parte.
4. **Interfaccia** in locale, poi online.
5. **Aggiornamento notturno**.
