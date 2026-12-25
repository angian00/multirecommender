// Collegamento ai dati per la versione online: consigli e risposte stanno in Firestore.
// Le risposte arrivano su TMDB con il successivo aggiornamento su GitHub.
import { initializeApp } from "https://www.gstatic.com/firebasejs/13.5.1/firebase-app.js";
import { GoogleAuthProvider, connectAuthEmulator, getAuth, onAuthStateChanged, signInWithPopup, signOut } from "https://www.gstatic.com/firebasejs/13.5.1/firebase-auth.js";
import { collection, connectFirestoreEmulator, deleteDoc, doc, getDocsFromServer, getFirestore, serverTimestamp, setDoc } from "https://www.gstatic.com/firebasejs/13.5.1/firebase-firestore.js";

export const HAS_SERIES_PAGE = false;
const ROOT = "apps/recommender";
const WRITE_TIMEOUT = 10000;
const STILL_RECOMMENDED = ["unseen", "watchlist"];
const SEEN = ["rated", "seen", "abandoned", "watching"];

const app = initializeApp(await (await fetch("/__/firebase/init.json")).json());
const auth = getAuth(app), db = getFirestore(app);
if (location.hostname === "localhost") {
  connectAuthEmulator(auth, "http://localhost:9099", { disableWarnings: true });
  connectFirestoreEmulator(db, "localhost", 8080);
}

let published = null, seen = null;
const answers = new Map(); // risposte non ancora elaborate, per titolo
let last = null; // ultima risposta, per annullarla

const answerDoc = key => doc(db, `${ROOT}/answers/${key.replace(":", "_")}`);

function explain(error) {
  if (error.code === "permission-denied") return new Error("Questo account non è autorizzato");
  if (error.code === "unavailable") return new Error("Connessione assente: riprova tra poco");
  return error;
}

const readAll = name => getDocsFromServer(collection(db, `${ROOT}/${name}`));

async function readParts(name, empty) {
  const parts = (await readAll(name)).docs.map(part => part.data()).sort((a, b) => a.index - b.index);
  return parts.length ? JSON.parse(parts.map(part => part.text).join("")) : empty;
}

async function load() {
  const [result, pending] = await Promise.all(
    [readParts("published", { items: [], services: [], watchlist_total: 0 }), readAll("answers")]);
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

// Senza rete Firestore aspetta all'infinito: meglio dirlo subito.
function confirmed(write) {
  let timer;
  const expired = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error("Connessione assente: ricarica la pagina e riprova")), WRITE_TIMEOUT);
  });
  return Promise.race([write, expired]).finally(() => clearTimeout(timer));
}

async function write(key, answer) {
  if (answer) {
    await confirmed(setDoc(answerDoc(key), { key, status: answer.status, rating: answer.rating ?? null, at: serverTimestamp() }));
    answers.set(key, answer);
  } else {
    await confirmed(deleteDoc(answerDoc(key)));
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
      seen ??= await readParts("seen", { items: [] });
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

export function start(onReady) {
  const box = document.createElement("p"), button = document.createElement("button"), message = document.createElement("p");
  box.append(button);
  message.setAttribute("role", "alert");
  document.querySelector("main").append(box, message);
  const content = [...document.querySelectorAll(".filters, #status, #list")];
  return new Promise((resolve, reject) => {
    onAuthStateChanged(auth, async user => {
      published = seen = null;
      for (const element of content) element.hidden = !user;
      button.textContent = user ? "Esci" : "Accedi con Google";
      button.onclick = async () => {
        message.textContent = "";
        try {
          if (user) { await signOut(auth); location.reload(); } else await signInWithPopup(auth, new GoogleAuthProvider());
        } catch (error) {
          if (!/popup-closed|cancelled-popup/.test(error.code)) message.textContent = `Accesso non riuscito (${error.code || error.message})`;
        }
      };
      if (!user) return;
      try { await onReady(); resolve(); } catch (error) {
        // Il codice serve per autorizzare l'account la prima volta: pipeline/cloud.py.
        if (/non è autorizzato/.test(error.message)) message.textContent = `Codice di questo account: ${user.uid}`;
        document.getElementById("status").textContent = error.message;
      }
    }, reject);
  });
}
