// Collegamento ai dati per la versione online: consigli e risposte stanno in Firestore.
// Le risposte arrivano su TMDB con il successivo aggiornamento su GitHub.

import { deleteAnswer, explain, readAll, readParts, saveAnswer, signedStart } from "/firebase.js";

export const HAS_SERIES_PAGE = false;
export const HAS_BOOKS_PAGE = true;
const ROOT = "apps/recommender";
const STILL_RECOMMENDED = ["unseen", "watchlist"];
const SEEN = ["rated", "seen", "abandoned", "watching"];

let published = null, seen = null;
const answers = new Map(); // risposte non ancora elaborate, per titolo
let last = null; // ultima risposta, per annullarla

const answerPath = key => `${ROOT}/answers/${key.replace(":", "_")}`;

async function load() {
  const [result, pending] = await Promise.all(
    [readParts(`${ROOT}/published`, { items: [], services: [], watchlist_total: 0 }), readAll(`${ROOT}/answers`)]);
  published = result;
  answers.clear();
  for (const answer of pending.docs) answers.set(answer.data().key, answer.data());
}

function current() {
  let watchlistTotal = published.watchlist_total;
  const items = [];
  for (const item of published.items) {
    const status = answers.get(item.key)?.status;
    const listed = status ? status === "watchlist" : item.in_watchlist;
    watchlistTotal += listed - item.in_watchlist;
    if (!status || STILL_RECOMMENDED.includes(status)) items.push({ ...item, in_watchlist: listed });
  }
  return { ...published, items, watchlist_total: watchlistTotal };
}

// Le risposte non ancora elaborate prevalgono su voto e stato pubblicati.
function currentSeen() {
  const cards = new Map([...published.items, ...seen.items].map(item => [item.key, item]));
  const today = new Date().toISOString().slice(0, 10);
  return { items: [...cards.values()].flatMap(item => {
    const answer = answers.get(item.key);
    if (!answer) return item.status ? [item] : [];
    return SEEN.includes(answer.status) ? [{ ...item, rating: answer.rating, status: answer.status, date: today }] : [];
  }) };
}

async function write(key, answer) {
  if (answer) {
    await saveAnswer(answerPath(key), { key, status: answer.status, rating: answer.rating ?? null });
    answers.set(key, answer);
  } else {
    await deleteAnswer(answerPath(key));
    answers.delete(key);
  }
}

export async function api(path, body) {
  try {
    if (path === "/api/recommendations") {
      if (!published) await load();
      return current();
    }
    if (path === "/api/seen") {
      if (!published) await load();
      seen ??= await readParts(`${ROOT}/seen`, { items: [] });
      return currentSeen();
    }
    if (path === "/api/answer") {
      const previous = answers.get(body.key) ?? null;
      await write(body.key, { status: body.status, rating: body.rating ?? null });
      last = { key: body.key, previous };
      return { ok: true };
    }
    if (path === "/api/undo" && last) {
      await write(last.key, last.previous);
      last = null;
      return { ok: true };
    }
  } catch (error) { throw explain(error); }
  throw new Error("Operazione non disponibile");
}

export const start = onReady => signedStart(onReady, () => { published = seen = null; });
