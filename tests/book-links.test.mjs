// Esecuzione: node --test tests/
import assert from "node:assert/strict";
import test from "node:test";
import { candidates, parseLink } from "../web/book-links.js";

test("riconosce e semplifica i link", () => {
  assert.deepEqual(parseLink("https://www.amazon.it/Down-There-English-David-Goodis-ebook/dp/B004ABCDEF/ref=sr_1_1?tag=x"), { service: "kindle", url: "https://www.amazon.it/dp/B004ABCDEF" });
  assert.deepEqual(parseLink("Guarda questo libro https://amzn.eu/d/0aBcD12"), { service: "kindle", url: "https://amzn.eu/d/0aBcD12" });
  assert.deepEqual(parseLink("https://milano.medialibrary.it/media/scheda.aspx?id=150#x"), { service: "mlol", url: "https://milano.medialibrary.it/media/scheda.aspx?id=150" });
});

test("rifiuta ricerche e altri siti", () => {
  for (const text of ["https://milano.medialibrary.it/search?q=levi", "https://www.amazon.it/s?k=levi", "https://amazon.it.example.com/dp/B004ABCDEF", "javascript:alert(1)", "", "https://medialibrary.it.example.com/x"]) assert.throws(() => parseLink(text));
});

test("trova il libro della pagina, in entrambe le lingue", () => {
  const books = [
    { key: "a", title: "Down There", other_title: "Non sparate sul pianista", author: "David Goodis" },
    { key: "b", title: "The Hunter", other_title: "Il cacciatore", author: "Tana French" },
    { key: "d", title: "It", author: "Stephen King" },
    { key: "c", title: "Il castello", author: "Franz Kafka" },
  ];
  assert.equal(candidates(books, "Non sparate sul pianista - David Goodis - MLOL")[0].key, "a");
  assert.equal(candidates(books, "The Hunter (English Edition) eBook : French, Tana: Amazon.it").map(book => book.key).join(), "b");
  assert.deepEqual(candidates(books, "MLOL", "c").map(book => book.key), ["c"]);
  assert.deepEqual(candidates(books, "MLOL"), []);
});
