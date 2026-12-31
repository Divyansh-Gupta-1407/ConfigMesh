"""Prepares ConfigMesh for the Order Service in Docker.

Creates an organization, a flag and an API key, and saves the key where the Order Service
reads it. Running it again replaces the key and leaves everything else as it is.
"""

import os
from functools import partial
from pathlib import Path
from typing import Any

from run_demo import FLAG_KEY, log_in, send

KEY_NAME = "Order Service (Docker)"
KEY_FILE = "order_service_configmesh_api_key"


def main() -> None:
    api = f"{os.environ['CONFIGMESH_URL']}/api/v1"
    manage = partial(send, headers=log_in(api))

    def find_or_create(url: str, data: dict[str, Any]) -> Any:
        offset = 0
        while (page := manage("GET", f"{url}?limit=100&offset={offset}"))["items"]:
            for item in page["items"]:
                if item["key"] == data["key"]:
                    return item
            offset += len(page["items"])
        return manage("POST", url, data)

    organization = find_or_create(f"{api}/organizations", {"key": "demo", "name": "Demo"})
    base = f"{api}/organizations/{organization['id']}"
    find_or_create(f"{base}/environments", {"key": "production", "name": "Production"})
    find_or_create(f"{base}/flags", {"key": FLAG_KEY, "name": "New payment gateway"})

    keys = f"{base}/environments/production/api-keys"
    old = [
        key
        for key in manage("GET", f"{keys}?limit=100")["items"]
        if key["name"] == KEY_NAME and key["revoked_at"] is None
    ]
    key = manage("POST", keys, {"name": KEY_NAME})["key"]
    file = Path(os.environ["KEY_DIRECTORY"]) / KEY_FILE
    file.touch(mode=0o600)
    file.write_text(key)
    # Last, so that a failure before this leaves a working key.
    for previous in old:
        manage("DELETE", f"{keys}/{previous['id']}")
    print("Ready. The organization is called Demo.")


if __name__ == "__main__":
    main()
