// Dati della pagina dei libri. Le risposte restano in Firestore finché pipeline/books_online.py
// non le registra e ripubblica i consigli.
import { readingTitles, searchLinks } from "/book-add.js";
import { deleteAnswer, explain, readAll, readParts, saveAnswer, signedStart } from "/firebase.js";

const ROOT = "apps/books";
const LIBRARY = ["read", "reading", "abandoned"];

let published = null, library = null;
const answers = new Map(); // risposte non ancora registrate, per libro

const answerPath = key => `${ROOT}/answers/${key.replace(":", "_")}`;

async function guarded(action) {
  try { return await action(); } catch (error) { throw explain(error); }
}

export const load = () => guarded(async () => {
  const [result, pending] = await Promise.all([readParts(`${ROOT}/published`, { items: [] }), readAll(`${ROOT}/answers`)]);
  answers.clear();
  for (const answer of pending.docs) { const { key, at, ...answered } = answer.data(); answers.set(key, answered); }
  published = result;
  return published;
});

export const loadLibrary = () => guarded(async () => { library ??= (await readParts(`${ROOT}/library`, { items: [] })).items; });
export const libraryLoaded = () => library !== null;

// Dati di un libro aggiunto da me: viaggiano con la risposta finché non viene registrata.
const DETAILS = ["title", "title_it", "author", "year", "cover", "language"];
const pick = (source, names) => Object.fromEntries(names.map(name => [name, source[name] ?? null]));

export function addedItem(key, details) {
  const [title, other_title] = readingTitles(details);
  return { key, details, title, other_title, author: details.author, year: details.year, cover: details.cover, source: "added", predicted: null,
    original_english: details.language === "en", links: searchLinks(details) };
}
const added = () => [...answers].filter(([, answered]) => answered.title).map(([key, answered]) => addedItem(key, pick(answered, DETAILS)));

function withAnswer(item) {
  if (!answers.has(item.key)) return item;
  const answered = Object.fromEntries(Object.entries(answers.get(item.key)).filter(([name]) => !DETAILS.includes(name)));
  return { ...item, ...answered, category: answered.category ?? item.category };
}

function shown() {
  const known = new Set(published.items.map(item => item.key));
  return [...added().filter(item => !known.has(item.key)).reverse(), ...published.items];
}

export const suggestions = () => shown().map(withAnswer).filter(item => !item.status || item.status === "to_read");

export function readBooks() {
  const cards = new Map([...shown(), ...library].map(item => [item.key, item]));
  return [...cards.values()].map(item => {
    const current = withAnswer(item);
    return answers.has(item.key) ? { ...current, date: current.date_read || today() } : current;
  }).filter(item => LIBRARY.includes(item.status));
}

// Giorno locale: toISOString darebbe quello di Greenwich.
export const today = () => new Date().toLocaleDateString("sv");

// Salva e restituisce la funzione che annulla.
export async function answer(item, changes) {
  const previous = answers.get(item.key) ?? null;
  const write = value => guarded(async () => {
    if (value) { await saveAnswer(answerPath(item.key), { key: item.key, ...value }); answers.set(item.key, value); }
    else { await deleteAnswer(answerPath(item.key)); answers.delete(item.key); }
  });
  await write({ status: item.status ?? null, rating: item.rating ?? null, mlol: item.mlol ?? null, date_read: item.date_read ?? null, category: item.category ?? null,
    mlol_url: item.mlol_url ?? null, kindle_url: item.kindle_url ?? null,
    kindle_price: item.kindle_price ?? null, kindle_price_date: item.kindle_price_date ?? null, ...item.details, ...changes });
  return () => write(previous);
}

export const start = onReady => signedStart(onReady, () => { published = library = null; });
