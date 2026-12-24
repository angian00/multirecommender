"""Autorizza la pipeline a scrivere sull'account TMDB e salva la sessione in .env.

Uso, da un terminale interattivo: python3 -m pipeline.tmdb_login
"""

import urllib.error

from pipeline.tmdb import ENV_FILE, TmdbClient


def save_session(session_id: str) -> None:
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    lines = [line for line in lines if line.strip() and not line.startswith("TMDB_SESSION_ID=")]
    lines.append(f"TMDB_SESSION_ID={session_id}")
    ENV_FILE.touch(mode=0o600)
    ENV_FILE.chmod(0o600)
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    client = TmdbClient()
    request_token = client.get("/authentication/token/new")["request_token"]
    print(f"Apri questa pagina e approva l'accesso:\n\n  https://www.themoviedb.org/authenticate/{request_token}\n")
    input("Dopo aver approvato, premi Invio... ")
    try:
        session_id = client.post("/authentication/session/new", {"request_token": request_token})["session_id"]
    except urllib.error.HTTPError as error:
        raise SystemExit(f"TMDB non ha creato la sessione (HTTP {error.code}): accesso non approvato o scaduto")
    save_session(session_id)
    print(f"Sessione salvata in .env per l'account {TmdbClient(session_id).account()['username']}")


if __name__ == "__main__":
    main()
