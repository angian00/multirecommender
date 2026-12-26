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

const EURO = /(?:€|EUR)\s*(\d{1,4}(?:[.,]\d{2})?)(?!\d)|(\d{1,4}[.,]\d{2})\s*(?:€|EUR)/g;
const cents = text => Math.round(parseFloat(text.replace(",", ".")) * 100);

// Prezzo in centesimi scritto a mano: "4,99", "€ 4.99", "0".
export function parsePrice(text) {
  const value = text.replace(/[€\s]/g, "");
  return /^\d{1,3}([.,]\d{1,2})?$/.test(value) ? cents(value) : null;
}

// Dove può stare il prezzo dell'ebook, dal posto più sicuro; gli altri formati e i prezzi barrati non contano.
const PRICE_PLACES = [/kindle-?_?price/i, /kindle/i, /buy-?box|core-?price|price|swatch/i];
const OTHER_PRICES = /list-?price|saving|paper|hardcover|audio|mass_market|other|carousel|sims|similar|sponsored|bundle|series/i;

// Prezzo dell'ebook dai testi letti dal segnalibro, nella forma "id~testo|id~testo".
// Accanto a Kindle Unlimited compare anche "0,00 €": un libro è gratuito solo se non c'è nessun altro prezzo.
export function pagePrice(text) {
  const entries = text.split("|").map(entry => entry.split("~")).filter(([place, value]) => value && !OTHER_PRICES.test(place));
  for (const wanted of PRICE_PLACES) {
    const prices = entries.filter(([place]) => wanted.test(place)).flatMap(([, value]) => [...value.matchAll(EURO)].map(match => cents(match[1] ?? match[2])));
    const price = prices.find(value => value > 0);
    if (price) return price;
    if (wanted === PRICE_PLACES[0] && prices.length) return 0;
  }
  return null;
}

// Il segnalibro legge solo indirizzo, titolo e, su Amazon, i prezzi della pagina aperta, ognuno con
// gli id degli elementi che lo contengono. Dopo "#" non arrivano a nessun server. La scelta del prezzo
// si fa qui, così correggerla non obbliga a reinstallare il segnalibro.
function readPage(home) {
  const heading = document.querySelector("h1"), prices = new Set();
  if (/amazon/.test(location.hostname)) {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (walker.nextNode() && prices.size < 40) {
      const node = walker.currentNode, ids = [];
      if (!/€|EUR/.test(node.data) || node.data.length > 300 || /^(SCRIPT|STYLE|NOSCRIPT)$/.test(node.parentElement.tagName)) continue;
      // Simbolo e cifre possono stare in elementi separati.
      let box = node.parentElement;
      for (let i = 0; i < 3 && !/\d/.test(box.textContent); i++) box = box.parentElement;
      if (!/\d/.test(box.textContent) || box.textContent.length > 300) continue;
      for (let element = box; element && ids.length < 4; element = element.parentElement) if (element.id) ids.push(element.id.slice(0, 50));
      prices.add(ids.join(" ") + "~" + box.textContent.replace(/[\s|~]+/g, " ").trim().slice(0, 80));
    }
  }
  location.href = home + "/libri#link=" + encodeURIComponent(location.href) + "&title=" + encodeURIComponent((document.title + " " + (heading ? heading.innerText : "")).slice(0, 300)) +
    "&prices=" + encodeURIComponent([...prices].join("|").slice(0, 4000));
}
// Senza commenti, perché il codice va su una riga sola, e con % codificato, perché è un indirizzo.
const compact = readPage.toString().replace(/^\s*\/\/.*$/gm, "").replace(/\s*\n\s*/g, " ").replace(/%/g, "%25");
export const bookmarklet = origin => `javascript:(${compact})("${origin}")`;
