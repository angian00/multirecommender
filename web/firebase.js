// Accesso con Google e lettura dei dati pubblicati, comuni alle pagine online.
import { initializeApp } from "https://www.gstatic.com/firebasejs/13.5.1/firebase-app.js";
import { GoogleAuthProvider, connectAuthEmulator, getAuth, onAuthStateChanged, signInWithPopup, signOut } from "https://www.gstatic.com/firebasejs/13.5.1/firebase-auth.js";
import { collection, connectFirestoreEmulator, deleteDoc, doc, getDocsFromServer, getFirestore, serverTimestamp, setDoc } from "https://www.gstatic.com/firebasejs/13.5.1/firebase-firestore.js";

const WRITE_TIMEOUT = 10000;

const app = initializeApp(await (await fetch("/__/firebase/init.json")).json());
const auth = getAuth(app), db = getFirestore(app);
if (location.hostname === "localhost") {
  connectAuthEmulator(auth, "http://localhost:9099", { disableWarnings: true });
  connectFirestoreEmulator(db, "localhost", 8080);
}

export function explain(error) {
  if (error.code === "permission-denied") return new Error("Questo account non è autorizzato");
  if (error.code === "unavailable") return new Error("Connessione assente: riprova tra poco");
  return error;
}

export const readAll = path => getDocsFromServer(collection(db, path));

export async function readParts(path, empty) {
  const parts = (await readAll(path)).docs.map(part => part.data()).sort((a, b) => a.index - b.index);
  return parts.length ? JSON.parse(parts.map(part => part.text).join("")) : empty;
}

// Senza rete Firestore aspetta all'infinito: meglio dirlo subito.
function confirmed(write) {
  let timer;
  const expired = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error("Connessione assente: ricarica la pagina e riprova")), WRITE_TIMEOUT);
  });
  return Promise.race([write, expired]).finally(() => clearTimeout(timer));
}

export const saveAnswer = (path, fields) => confirmed(setDoc(doc(db, path), { ...fields, at: serverTimestamp() }));
export const deleteAnswer = path => confirmed(deleteDoc(doc(db, path)));

// Mostra la pagina solo dopo l'accesso; reset azzera i dati del precedente account.
export function signedStart(onReady, reset) {
  const box = document.createElement("p"), button = document.createElement("button"), message = document.createElement("p");
  box.append(button);
  message.setAttribute("role", "alert");
  document.querySelector("main").append(box, message);
  const content = [...document.querySelectorAll(".filters, #status, #list")];
  return new Promise((resolve, reject) => {
    onAuthStateChanged(auth, async user => {
      reset();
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
