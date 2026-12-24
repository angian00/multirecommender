"""Autorizza la pipeline a scrivere sull'account TMDB e salva le credenziali in .env.

Uso, da un terminale interattivo: python3 -m pipeline.tmdb_login

Un'unica approvazione dà il token utente v4 (liste) e la sessione v3 (voti e watchlist).
"""

import urllib.error

from pipeline.tmdb import TmdbClient, save_settings


def main() -> None:
    client = TmdbClient()
    request_token = client.v4("POST", "/auth/request_token", {})["request_token"]
    print(f"Apri questa pagina e approva l'accesso:\n\n  https://www.themoviedb.org/auth/access?request_token={request_token}\n")
    input("Dopo aver approvato, premi Invio... ")
    try:
        user_token = client.v4("POST", "/auth/access_token", {"request_token": request_token})["access_token"]
        session_id = client.post("/authentication/session/convert/4", {"access_token": user_token})["session_id"]
    except urllib.error.HTTPError as error:
        raise SystemExit(f"TMDB non ha dato l'accesso (HTTP {error.code}): richiesta non approvata o scaduta")
    save_settings({"TMDB_SESSION_ID": session_id, "TMDB_USER_TOKEN": user_token})
    print(f"Accesso salvato in .env per l'account {TmdbClient(session_id).account()['username']}")


if __name__ == "__main__":
    main()
