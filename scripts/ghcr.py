"""Read-only GHCR preflight. Never log response bodies or credentials."""

import base64
import json
import os
import sys
from http.client import HTTPException, HTTPSConnection

REPO = "ivan3707/stock-analytics"
ROOT = f"/v2/{REPO}"
ACCEPT = ", ".join(
    [
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.oci.image.manifest.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.docker.distribution.manifest.v2+json",
    ]
)


def get(path, auth):
    connection = HTTPSConnection("ghcr.io", timeout=10)
    try:
        connection.request("GET", path, headers={"Authorization": auth, "Accept": ACCEPT})
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


def reject(operation, status):
    reason = "authorization denied" if status in (401, 403) else "unconfirmed registry state"
    raise SystemExit(f"GHCR {operation}: HTTP {status}, {reason}. Publication blocked.")


def check(tag, user, password):
    basic = base64.b64encode(f"{user}:{password}".encode()).decode()
    status, data = get(f"/token?service=ghcr.io&scope=repository:{REPO}:pull", f"Basic {basic}")
    if status != 200:
        reject("token", status)
    token = json.loads(data)["token"]
    if not isinstance(token, str) or not token.strip():
        raise ValueError
    auth = f"Bearer {token}"
    status, data = get(f"{ROOT}/manifests/{tag}", auth)
    if status == 200:
        raise SystemExit(
            f"GHCR tag {tag} already exists. Use LOAD_ONLY for deployed main "
            "or ROLLBACK_SHA to redeploy. Push refused."
        )
    if status != 404:
        reject("manifest", status)
    errors = json.loads(data)["errors"]
    if not isinstance(errors, list) or len(errors) != 1 or errors[0]["code"] != "MANIFEST_UNKNOWN":
        reject("manifest", status)
    # A hidden repository or insufficient token scope must not count as absence.
    status, data = get(f"{ROOT}/tags/list?n=1", auth)
    if status != 200:
        reject("repository", status)
    listing = json.loads(data)
    if listing["name"] != REPO or not isinstance(listing["tags"], list) or tag in listing["tags"]:
        reject("repository", status)
    print(f"GHCR confirmed missing tag {tag}")


def main():
    try:
        check(os.environ["IMAGE_TAG"], os.environ["GHCR_USER"], os.environ["GHCR_TOKEN"])
    except TimeoutError:
        sys.exit("GHCR timeout. Publication blocked.")
    except (OSError, HTTPException):
        sys.exit("GHCR network or protocol error. Publication blocked.")
    except (KeyError, TypeError, ValueError):
        sys.exit("Invalid GHCR credentials or response. Publication blocked.")


if __name__ == "__main__":
    main()
