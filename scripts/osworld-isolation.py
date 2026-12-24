"""Verify concurrent writes and resets in disposable benchmark sessions."""

import concurrent.futures
import secrets
import sys

import requests


def check(site, port):
    url = f"http://127.0.0.1:{port}/api/state"
    headers = {"Host": f"{site}.127.0.0.1.nip.io:{port}"}
    with requests.Session() as a, requests.Session() as b:

        def api(session, method="GET", **kwargs):
            session.trust_env = False
            result = session.request(
                method, url, headers=headers, timeout=10, allow_redirects=False, **kwargs
            )
            result.raise_for_status()
            return result.json()

        users = [api(s)["user_id"] for s in (a, b)]
        if users[0] == users[1] or not all(
            u and s.cookies.get("user_id") == u for s, u in zip((a, b), users, strict=True)
        ):
            raise ValueError("Shared session")
        markers = [secrets.token_hex(12) for _ in users]

        def write(pair):
            session, marker = pair
            api(session, "PUT", json={"data": {"probe": marker}, "note": marker})

        def verify(session, marker):
            if api(session)["state"]["data"].get("probe") != marker:
                raise ValueError(f"{site} session mismatch")

        try:
            with concurrent.futures.ThreadPoolExecutor(2) as pool:
                list(pool.map(write, zip((a, b), markers, strict=True)))
            verify(a, markers[0])
            verify(b, markers[1])
            api(a, "DELETE")
            verify(b, markers[1])
            print(site, "independent writes and reset")
        finally:
            for session, user in zip((a, b), users, strict=True):
                if session.cookies.get("user_id") == user:
                    api(session, "DELETE")


if __name__ == "__main__":
    for site in ("mailhub", "calendar", "streamview", "teamchat"):
        check(site, int(sys.argv[1]))
