"""Cataloghi dei servizi attivi, dall'API GraphQL non ufficiale di JustWatch."""

import datetime
import json
import re
import time
import urllib.error
import urllib.request

API_URL = "https://apis.justwatch.com/graphql"
PAGE_SIZE = 100
MAX_RESULTS = 1800  # oltre circa 1900 risultati l'API restituisce pagine vuote
FIRST_YEAR = 1900
MAX_ATTEMPTS = 6
REQUEST_PAUSE_SECONDS = 1  # JustWatch limita le richieste ravvicinate
RATE_LIMIT_WAIT_SECONDS = 30
MAX_WAIT_SECONDS = 300
MEDIA_TYPES = {"MOVIE": "movie", "SHOW": "tv"}

PACKAGES_QUERY = "query($country: Country!) { packages(country: $country, platform: WEB) { packageId shortName } }"
CATALOG_QUERY = """
query($country: Country!, $packages: [String!], $types: [ObjectType!], $years: IntFilter, $first: Int!, $offset: Int) {
  popularTitles(country: $country, first: $first, offset: $offset, filter: {
    packages: $packages, objectTypes: $types, releaseYear: $years, monetizationTypes: [FLATRATE, FREE, ADS]
  }) {
    totalCount
    edges { node {
      content(country: $country, language: "it") {
        title originalReleaseYear externalIds { tmdbId } scoring { imdbScore imdbVotes }
      }
      offers(country: $country, platform: WEB, filter: {
        packages: $packages, monetizationTypes: [FLATRATE, FREE, ADS]
      }) { standardWebURL audioLanguages subtitleLanguages }
    } }
  }
}"""

# L'app HBO Max apre il titolo solo da indirizzi /movie/<id> e /show/<id>, senza paese e lingua.
HBO_URL = re.compile(r"https://www\.hbomax\.com/.*?/(movie|show)s?/(?:[^/]+/)*?([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})")


def app_url(url: str) -> str:
    """Link da usare dove c'è l'app del servizio; da un browser senza app può non funzionare."""
    match = HBO_URL.match(url)
    return f"https://play.hbomax.com/{match[1]}/{match[2]}" if match else url


def is_included(service: dict, media_type: str) -> bool:
    return media_type in service.get("media_types", MEDIA_TYPES.values())


def query(text: str, variables: dict) -> dict:
    request = urllib.request.Request(
        API_URL,
        json.dumps({"query": text, "variables": variables}).encode(),
        {"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
    )
    for attempt in range(1, MAX_ATTEMPTS + 1):
        wait = 2**attempt
        time.sleep(REQUEST_PAUSE_SECONDS)
        try:
            with urllib.request.urlopen(request, timeout=40) as response:
                payload = json.load(response)
            if payload.get("errors"):
                raise RuntimeError(f"JustWatch ha rifiutato la richiesta: {payload['errors'][0].get('message')}")
            return payload["data"]
        except urllib.error.HTTPError as error:
            if (error.code != 429 and error.code < 500) or attempt == MAX_ATTEMPTS:
                raise
            if error.code == 429:
                asked = error.headers.get("Retry-After", "")
                wait = min(int(asked) if asked.isdigit() else RATE_LIMIT_WAIT_SECONDS * attempt, MAX_WAIT_SECONDS)
                print(f"  troppe richieste a JustWatch: attendo {wait} s", flush=True)
        except (urllib.error.URLError, TimeoutError):
            if attempt == MAX_ATTEMPTS:
                raise
        time.sleep(wait)
    raise AssertionError("irraggiungibile")


def fetch_titles(country: str, package: str, object_type: str) -> list[dict]:
    """Scarica un catalogo intero, dividendolo per anni quando supera il limite dell'API."""

    def fetch_years(first_year: int, last_year: int) -> list[dict]:
        variables = {
            "country": country,
            "packages": [package],
            "types": [object_type],
            "years": {"min": first_year, "max": last_year},
            "first": PAGE_SIZE,
        }
        page = query(CATALOG_QUERY, {**variables, "offset": 0})["popularTitles"]
        total, edges = page["totalCount"], page["edges"]
        if total > MAX_RESULTS and first_year < last_year:
            middle = (first_year + last_year) // 2
            return fetch_years(first_year, middle) + fetch_years(middle + 1, last_year)
        for offset in range(PAGE_SIZE, min(total, MAX_RESULTS), PAGE_SIZE):
            edges += query(CATALOG_QUERY, {**variables, "offset": offset})["popularTitles"]["edges"]
        return [edge["node"] for edge in edges]

    return fetch_years(FIRST_YEAR, datetime.date.today().year + 1)


def fetch_catalog(config: dict) -> dict[str, dict]:
    """Restituisce i titoli con chiave "movie:<id TMDB>" o "tv:<id TMDB>" e le offerte per servizio."""
    country = config["country"]
    short_names = {p["packageId"]: p["shortName"] for p in query(PACKAGES_QUERY, {"country": country})["packages"]}
    catalog: dict[str, dict] = {}
    for service in config["services"]:
        count = 0
        for object_type, media_type in MEDIA_TYPES.items():
            if not is_included(service, media_type):
                continue
            for node in fetch_titles(country, short_names[service["id"]], object_type):
                content = node["content"]
                tmdb_id = content["externalIds"]["tmdbId"]
                if not tmdb_id or not node["offers"]:
                    continue
                scoring = content["scoring"]
                title = catalog.setdefault(
                    f"{media_type}:{tmdb_id}",
                    {
                        "title": content["title"],
                        "year": content["originalReleaseYear"],
                        "imdb_score": scoring["imdbScore"],
                        "imdb_votes": scoring["imdbVotes"] or 0,
                        "offers": {},
                    },
                )
                title["offers"][str(service["id"])] = {
                    "url": node["offers"][0]["standardWebURL"],
                    "audio": sorted({code for offer in node["offers"] for code in offer["audioLanguages"]}),
                    "subtitles": sorted({code for offer in node["offers"] for code in offer["subtitleLanguages"]}),
                }
                count += 1
        if not count:
            raise RuntimeError(f"Catalogo vuoto per {service['name']}: JustWatch potrebbe essere cambiato")
        print(f"  {service['name']}: {count} titoli", flush=True)
    return catalog
