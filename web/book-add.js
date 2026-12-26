// Aggiunta di un libro: capisce che cosa è stato scritto o incollato e lo cerca su Open Library.
import { parseLink, words } from "./book-links.js";

const SEARCH = "https://openlibrary.org/search.json";
const FIELDS = "key,title,author_name,first_publish_year,cover_i,language,editions,editions.title,editions.language";
const NOISE = /\b(e-?book|kindle|english|italian|edition|edizione|italiana|formato|amazon|mlol|goodreads|medialibrary|copertina|flessibile|rigida)\b/gi;
const ISBN = /(?<!\d)(97[89]\d{10}|\d{9}[\dX])(?!\d)/;

const isbnIn = text => text.replace(/(?<=\d)[- ](?=[\dX])/g, "").match(ISBN)?.[1];
// Trattini e segni avrebbero un significato speciale nella ricerca di Open Library.
const clean = text => text.replace(/\b(amazon|goodreads)\.[a-z.]+/gi, " ").replace(NOISE, " ").replace(/[^\p{L}\p{N}'’]+/gu, " ").trim();
// Con l'apostrofo ("L'isola di Arturo Morante") Open Library trova i saggi e non il libro.
const searchable = text => text.replace(/['’]/g, " ");
// Il titolo della pagina e quello dentro la pagina di solito si ripetono.
const unique = text => [...new Map(text.split(" ").map(word => [word.toLowerCase(), word])).values()].join(" ");

// Le parole di un indirizzo come /libri/il-castello-franz-kafka/123 o /book/show/4671.The_Great_Gatsby
function slug(url) {
  let path = url.pathname;
  try { path = decodeURIComponent(path); } catch {}
  const parts = path.split("/").map(part => part.replace(/\.(html?|aspx|php)$/i, "").replace(/^\d+[.-]/, ""));
  const best = parts.filter(part => /\p{L}{2}.*[-_+ ]|^\p{L}{4,}$/u.test(part)).sort((a, b) => b.split(/[-_+ ]/).length - a.split(/[-_+ ]/).length)[0] ?? "";
  return /[-_+ ]/.test(best) ? clean(best.replace(/[-_+]/g, " ")) : "";
}

// Restituisce le ricerche da provare in ordine, il testo da mostrare e l'eventuale link da salvare.
export function parseBook(input, pageTitle = "") {
  const address = input.match(/https?:\/\/\S+/)?.[0];
  if (!address) {
    const isbn = isbnIn(input), text = clean(input);
    return { queries: isbn ? [`isbn:${isbn}`] : text ? [searchable(text)] : [], text: isbn ? "" : text, link: null };
  }
  let url;
  try { url = new URL(address); } catch { throw new Error("Questo indirizzo non è valido"); }
  const host = url.hostname, queries = [];
  let link = null;
  if (/(^|\.)openlibrary\.org$/.test(host)) {
    const id = url.pathname.match(/\/(OL\d+[WM])/)?.[1];
    if (id) queries.push(id.endsWith("W") ? `key:/works/${id}` : `edition_key:${id}`);
  } else if (/(^|\.)medialibrary\.it$|(^|\.)amazon\.[a-z.]+$|^amzn\.|^a\.co$/.test(host)) {
    link = parseLink(address);
    // Un codice Amazon che è un ISBN indica un libro di carta, non un ebook.
    const paper = link.url.match(/\/dp\/(\d{9}[\dX])$/)?.[1];
    if (paper) { queries.push(`isbn:${paper}`); link = null; }
  }
  const isbn = link ? null : isbnIn(url.pathname + " " + url.search);
  if (isbn && !queries.length) queries.push(`isbn:${isbn}`);
  // "Titolo by Autore" è la forma dei titoli di molte pagine: "by" non fa parte del libro.
  const text = unique(clean((pageTitle || input.replace(address, " ")).replace(/ by /g, " "))) || slug(url);
  queries.push(...new Set([text, slug(url)].filter(Boolean).map(searchable)));
  return { queries, text, link };
}

export function fromOpenLibrary(work) {
  const edition = work.editions?.docs?.[0];
  const italian = edition?.language?.includes("ita") ? edition.title : null;
  return {
    key: `openlibrary:${work.key.split("/").at(-1)}`, title: work.title, title_it: italian?.toLowerCase() === work.title.toLowerCase() ? null : italian,
    author: (work.author_name?.[0] ?? "").replace(/^Sir /, ""), year: work.first_publish_year ?? null, cover: work.cover_i > 0 ? work.cover_i : null,
    // Le lingue delle edizioni escludono l'inglese solo quando manca del tutto.
    language: work.language?.length && !work.language.includes("eng") ? "other" : null,
  };
}

export async function searchBooks(queries) {
  for (const q of queries) {
    const parameters = new URLSearchParams({ q, lang: "it", limit: 6, fields: FIELDS });
    let works;
    try {
      const response = await fetch(`${SEARCH}?${parameters}`, { signal: AbortSignal.timeout(20000) });
      if (!response.ok) throw new Error();
      works = (await response.json()).docs;
    } catch { throw new Error("Open Library non risponde: riprova, o scrivi il libro a mano"); }
    if (works.length) return works.map(fromOpenLibrary);
  }
  return [];
}

// Chiave dei libri che Open Library non conosce: la stessa di suggestion_key in pipeline/book_answers.py.
export const manualKey = (title, author) => `title:${words(`${title} ${author}`).join("-").slice(0, 200)}`;

// Il libro che ho già, anche con un'altra chiave o nell'altra lingua.
export function findKnown(book, books) {
  const main = title => words((title ?? "").split(/[(:]/)[0]).join(" ");
  const titles = new Set([book.title, book.title_it].map(main).filter(Boolean));
  const surname = words(book.author).at(-1);
  return books.find(item => item.key === book.key) ??
    books.find(item => surname && words(item.author).at(-1) === surname && [item.title, item.other_title].some(title => titles.has(main(title))));
}

// Titoli in ordine di preferenza: leggo in originale solo i libri scritti in inglese.
export const readingTitles = ({ title, title_it, language }) => [...new Set((language === "en" ? [title, title_it] : [title_it, title]).filter(Boolean))];

export function searchLinks(book) {
  const query = title => new URLSearchParams({ q: `${title.split(/[(:]/)[0].trim()} ${book.author}` }).toString().slice(2);
  return {
    kindle: `https://www.amazon.it/s?k=${query(readingTitles(book)[0])}&i=digital-text`,
    mlol: `https://milano.medialibrary.it/search?q=${query(book.title_it || book.title)}`,
  };
}
