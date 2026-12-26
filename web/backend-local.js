// Collegamento ai dati per la webapp locale: parla con pipeline/app_server.py.
export const HAS_SERIES_PAGE = true;
export const HAS_BOOKS_PAGE = false; // la pagina dei libri è solo online

export async function api(path, body) {
  const options = body && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  let response;
  try { response = await fetch(path, options); } catch { throw new Error("Il programma sul PC non risponde: è ancora attivo?"); }
  if (response.status === 403) throw new Error("Accesso scaduto: riapri il link completo con il codice");
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  return result;
}

export const start = onReady => onReady();
