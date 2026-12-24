# Criterio di raccomandazione

Aggiornato al 24/12/2026. Il codice è in `pipeline/recommend.py` e `pipeline/taste.py`.

In breve: tra i titoli che posso vedere subito, in lingua originale, sui miei servizi, propongo per primi quelli a cui probabilmente darei il voto più alto.

## 1. Candidati

Sono i titoli inclusi nei sei servizi attivi secondo JustWatch (abbonamento o gratuiti). Restano fuori:

- i titoli già votati, visti, in corso, abbandonati o segnati "non mi interessa". Quelli "non visti" e "da vedere" restano candidati;
- noleggi e acquisti;
- i film di NOW, perché non ho il pass Cinema: di NOW contano solo le serie (`media_types` in `config/services.json`);
- i titoli con meno di 1.000 voti su IMDb, salvo quelli in watchlist: i dati sono troppo pochi per una previsione sensata;
- i film più corti di 40 minuti.

## 2. Lingua

Serve l'audio nella lingua originale e, se questa non è l'italiano, i sottotitoli in italiano o inglese. Le regole valgono per ogni servizio:

| Dati di JustWatch | Esito |
| --- | --- |
| Audio originale e sottotitoli presenti | Verificato |
| Lingua originale o sottotitoli sicuramente assenti | Escluso |
| Audio originale presente, sottotitoli non indicati | Da verificare |
| Nessun dato, titolo italiano | Probabile |
| Nessun dato, titolo straniero su HBO Max, NOW, Prime Video, Disney+ | Probabile |
| Nessun dato, titolo straniero su RaiPlay, TIMVision | Da verificare |

I titoli "da verificare" sono nascosti, finché non si attiva l'opzione nella pagina. Le regole per servizio sono in `config/services.json`.

## 3. Voto previsto

Il modello impara dai miei voti. Per ogni titolo somma:

- la mia media;
- quanto conta per me il voto del pubblico su TMDB (corretto quando i votanti sono pochi) e la notorietà del titolo;
- l'effetto di regista o creatore, sei attori principali, generi, parole chiave, paese, lingua, decennio, film o serie.

Ogni effetto è frenato verso zero se si basa su pochi voti: un regista votato una volta sola non conta, uno votato dieci volte sì. È una regressione ridge. Le serie abbandonate senza voto valgono 5; quelle abbandonate con un voto valgono il loro voto.

## 4. Ordine

- **Film**: per voto previsto.
- **Serie**: voto previsto più 2 volte l'*interesse*, imparato dalle risposte vista / non vista. Serve perché su TMDB i voti di anime e serie per ragazzi sono gonfiati dai fan. L'interesse ignora notorietà e decennio, che dicono cosa ho avuto occasione di vedere più che cosa mi piace.

Si tengono i 150 titoli migliori per ogni servizio e tipo, più tutta la watchlist disponibile. La pagina mostra il voto previsto, che per le serie può quindi non seguire l'ordine.

## 5. Spiegazioni

Ogni consiglio cita, quando ci sono, un regista o attore di cui ho votato almeno due titoli con media di almeno 7,5, i titoli votati almeno 8 a cui TMDB lo associa, e i generi preferiti. Le spiegazioni aiutano a capire il consiglio, ma non elencano tutto ciò che pesa sul voto previsto.

## Verifica

**Voti.** Ho nascosto a turno un quinto dei 2.477 voti e li ho fatti prevedere dagli altri:

| Metodo | Errore tipico | Voti di almeno 8 nel 10% più consigliato |
| --- | --- | --- |
| Ordine casuale | 0,98 | circa 30% |
| Solo voto del pubblico | 0,87 | 71% |
| Modello | 0,78 | 78-81% |

**Interesse per le serie.** Su 364 risposte distingue le serie viste da quelle non viste con un'AUC di 0,74 (0,5 è il caso); il solo voto previsto arriva a 0,55.

I "consigliati" di TMDB non miglioravano la previsione: servono solo per le spiegazioni.

## Limiti

- La verifica riguarda titoli che avevo scelto di vedere: su titoli qualsiasi la precisione sarà minore.
- I parametri sono stati scelti sugli stessi voti usati per la verifica, quindi i numeri sono leggermente ottimistici. Il peso 2 dell'interesse è scelto a occhio.
- "Non vista" non significa "non mi interessa": l'interesse è un indizio, non un giudizio.
- Le serie votate sono poche rispetto ai film: i loro consigli sono meno solidi.
- I film già visti ma mai votati possono comparire: basta registrarli dalla scheda.
