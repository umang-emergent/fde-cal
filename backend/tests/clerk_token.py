import os, json, sys, urllib.request
from dotenv import load_dotenv
load_dotenv("/app/backend/.env")
SK = os.environ["CLERK_SECRET_KEY"]


def bapi(path, body=None, method="POST"):
    req = urllib.request.Request("https://api.clerk.com/v1" + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                                 headers={"Authorization": "Bearer " + SK, "Content-Type": "application/json", "User-Agent": "emergent-test"})
    return json.load(urllib.request.urlopen(req))


def get_user(email, password="Test-pass-12345!", first="Test", last="Host"):
    found = bapi(f"/users?email_address={urllib.parse.quote(email)}", method="GET")
    if found:
        return found[0]
    return bapi("/users", {"email_address": [email], "password": password, "first_name": first, "last_name": last, "skip_password_checks": True})


if __name__ == "__main__":
    import urllib.parse
    email = sys.argv[1] if len(sys.argv) > 1 else "host+clerk_test@example.com"
    mode = sys.argv[2] if len(sys.argv) > 2 else "token"
    u = get_user(email)
    if mode == "ticket":
        print(bapi("/sign_in_tokens", {"user_id": u["id"], "expires_in_seconds": 3600})["token"])
    else:
        s = bapi("/sessions", {"user_id": u["id"]})
        print(bapi(f"/sessions/{s['id']}/tokens", {"expires_in_seconds": 3600})["jwt"])
