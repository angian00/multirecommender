// Esecuzione: node --test tests/*.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { findKnown, fromOpenLibrary, manualKey, parseBook, readingTitles, searchLinks } from "../web/book-add.js";

const queries = (...given) => parseBook(...given).queries;

test("capisce testo, ISBN e indirizzi", () => {
  assert.deepEqual(queries("La strada: McCarthy"), ["La strada McCarthy"]);
  assert.deepEqual(queries("978-88-06-21941-3"), ["isbn:9788806219413"]);
  assert.deepEqual(queries("https://openlibrary.org/works/OL45804W/Fantastic_Mr_Fox")[0], "key:/works/OL45804W");
  assert.deepEqual(queries("https://openlibrary.org/books/OL7353617M")[0], "edition_key:OL7353617M");
  assert.deepEqual(queries("https://www.goodreads.com/book/show/4671.The_Great_Gatsby"), ["The Great Gatsby"]);
  assert.deepEqual(queries("https://www.goodreads.com/it/book/show/6288-the-road?from_search=true"), ["the road"]);
  assert.deepEqual(queries("https://www.ibs.it/castello-libro-franz-kafka/e/9788804485995"), ["isbn:9788804485995", "castello libro franz kafka"]);
  assert.deepEqual(queries("https://www.goodreads.com/book/show/1.The_Third_Policeman", "The Third Policeman by Flann O'Brien | Goodreads"), ["The Third Policeman Flann O Brien", "The Third Policeman"]);
  assert.deepEqual(queries("   "), []);
});

test("conserva i link di MLOL e Kindle", () => {
  const kindle = parseBook("https://www.amazon.it/Down-There-English-David-Goodis-ebook/dp/B004ABCDEF/ref=x");
  assert.deepEqual(kindle, { queries: ["Down There David Goodis"], text: "Down There David Goodis", link: { service: "kindle", url: "https://www.amazon.it/dp/B004ABCDEF" } });
  const paper = parseBook("https://www.amazon.it/dp/0679735771");
  assert.deepEqual([paper.queries, paper.link], [["isbn:0679735771"], null]);
  const mlol = parseBook("https://milano.medialibrary.it/media/scheda.aspx?id=150123456789");
  assert.deepEqual([mlol.queries, mlol.link.service], [[], "mlol"]);
  assert.deepEqual(queries("https://milano.medialibrary.it/media/scheda.aspx?id=150", "MLOL Il castello Il castello"), ["Il castello"]);
  assert.throws(() => parseBook("https://milano.medialibrary.it/search?q=levi"));
});

test("costruisce il libro e riconosce quelli che ho già", () => {
  const road = fromOpenLibrary({ key: "/works/OL40873W", title: "The Road", author_name: ["Cormac McCarthy"], first_publish_year: 2006, cover_i: 1, language: ["eng", "ita"], editions: { docs: [{ title: "La strada", language: ["ita"] }] } });
  assert.deepEqual(road, { key: "openlibrary:OL40873W", title: "The Road", title_it: "La strada", author: "Cormac McCarthy", year: 2006, cover: 1, language: null });
  assert.equal(findKnown(road, [{ key: "goodreads:1", title: "La strada (Einaudi)", author: "Cormac McCarthy" }])?.key, "goodreads:1");
  assert.equal(findKnown(road, [{ key: "goodreads:1", title: "La strada", author: "Jack London" }]), undefined);
  assert.deepEqual(readingTitles({ ...road, language: "en" }), ["The Road", "La strada"]);
  assert.equal(searchLinks({ ...road, language: "en" }).mlol, "https://milano.medialibrary.it/search?q=La+strada+Cormac+McCarthy");
  assert.equal(manualKey("Perché no?", "Élia"), "title:perche-no-elia");
});
