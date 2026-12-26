// Riconosce i link di MLOL e Kindle e trova a quale libro appartiene una pagina aperta nel browser.
const AMAZON = /^www\.amazon\.(it|com|co\.uk|de|fr|es)$/;
const AMAZON_SHORT = /^(amzn\.eu|amzn\.to|a\.co)$/;
const ASIN = /\/(?:dp|gp\/product|gp\/aw\/d|kindle-dbs\/product)\/([A-Z0-9]{10})(?:[/?]|$)/;
const STOPWORDS = new Set("il lo la gli le un una uno di del della dei e a the of and an in on to".split(" "));

export const SERVICES = { mlol: "MLOL", kindle: "Kindle" };

// Accetta anche il testo condiviso dalle app, che contiene titolo e indirizzo.
export function parseLink(text) {
  let url;
  try { url = new URL(text.match(/https?:\/\/\S+/)[0]); } catch { throw new Error("Qui serve un link di MLOL o di Amazon"); }
  const host = url.hostname.replace(/^amazon\./, "www.amazon.");
  if (host.endsWith(".medialibrary.it")) {
    if (/^\/?$|^\/(search|ricerca)/i.test(url.pathname) || /\/ricerca/i.test(url.pathname)) throw new Error("Questa è una pagina di ricerca: apri prima la scheda del libro");
    return { service: "mlol", url: `https://${host}${url.pathname}${url.search}` };
  }
  if (AMAZON.test(host)) {
    const asin = (url.pathname + "/").match(ASIN)?.[1];
    if (!asin) throw new Error("Questa non è la pagina di un libro: aprila e riprova");
    return { service: "kindle", url: `https://${host}/dp/${asin}` };
  }
  if (AMAZON_SHORT.test(host) && /^\/[A-Za-z0-9/]{1,60}$/.test(url.pathname)) return { service: "kindle", url: `https://${host}${url.pathname}` };
  throw new Error("Qui serve un link di MLOL o di Amazon");
}

export const words = text => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
const titleWords = title => {
  const all = words(title.split(/[(:]/)[0]), useful = all.filter(word => !STOPWORDS.has(word));
  return useful.length ? useful : all;
};

// Quanto il titolo della pagina somiglia al libro: titolo in una delle due lingue, più il cognome dell'autore.
export function similarity(book, pageTitle) {
  const page = new Set(words(pageTitle));
  const covered = title => { const wanted = titleWords(title); return wanted.length ? wanted.filter(word => page.has(word)).length / wanted.length : 0; };
  const surname = words(book.author).at(-1);
  return Math.max(...[book.title, book.other_title].filter(Boolean).map(covered)) + (page.has(surname) ? 0.5 : 0);
}

// I libri più probabili; quello cercato per ultimo dalla sua scheda ha la precedenza a parità di indizi.
export function candidates(books, pageTitle, searchedKey, limit = 5) {
  const title = pageTitle.replace(/amazon\.[a-z.]+|kindle store|mlol/gi, " ");
  const ranked = books.map(book => ({ book, score: similarity(book, title) + (book.key === searchedKey ? 1 : 0) })).sort((a, b) => b.score - a.score);
  // Le somiglianze casuali, molto più deboli della migliore, confonderebbero soltanto.
  const threshold = Math.max(0.9, (ranked[0]?.score ?? 0) - 0.4);
  return ranked.filter(({ score }) => score >= threshold).slice(0, limit).map(({ book }) => book);
}

const EURO = /€\s*(\d{1,4}(?:[.,]\d{2})?)(?!\d)|(\d{1,4}[.,]\d{2})\s*€/g;
const cents = text => Math.round(parseFloat(text.replace(",", ".")) * 100);

// Prezzo in centesimi scritto a mano: "4,99", "€ 4.99", "0".
export function parsePrice(text) {
  const value = text.replace(/[€\s]/g, "");
  return /^\d{1,3}([.,]\d{1,2})?$/.test(value) ? cents(value) : null;
}

// Prezzo dell'ebook dai testi letti dal segnalibro: prima quello d'acquisto, poi il riquadro Kindle.
// Nel riquadro "0,00 €" indica Kindle Unlimited, non un libro gratuito.
export function pagePrice(text) {
  const [price = [], box = []] = text.split("|").map(part => [...part.matchAll(EURO)].map(match => cents(match[1] ?? match[2])));
  return price.find(value => value > 0) ?? price[0] ?? box.find(value => value > 0) ?? null;
}

// Il segnalibro legge solo indirizzo, titolo e, su Amazon, prezzo dell'ebook della pagina aperta.
// Dopo "#" non arrivano a nessun server. I prezzi si interpretano qui, così cambiarne la lettura non obbliga a reinstallarlo.
export const bookmarklet = origin => `javascript:(()=>{const t=s=>{const e=document.querySelector(s);return e?e.textContent.replace(/[\\s|]+/g," ").slice(0,300):""};location.href="${origin}/libri#link="+encodeURIComponent(location.href)+"&title="+encodeURIComponent((document.title+" "+t("h1")).slice(0,300))+"&price="+encodeURIComponent(t("#kindle-price")+"|"+t("#tmm-grid-swatch-KINDLE"))})()`;
