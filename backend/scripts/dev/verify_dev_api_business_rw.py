from __future__ import annotations

import getpass
import json
import secrets
import sys
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from typing import Any

BASE_URL = "http://127.0.0.1:8000"
API_PREFIX = "/api/v1"


class ApiError(RuntimeError):
    def __init__(self, method: str, path: str, status: int, detail: str) -> None:
        super().__init__(f"{method} {path} returned HTTP {status}: {detail}")
        self.status = status


class DevApiClient:
    def __init__(self) -> None:
        self.cookies = CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cookies)
        )
        self.access_token: str | None = None

    def request(
        self, method: str, path: str, payload: dict[str, Any] | None = None,
        *, authenticated: bool = True,
    ) -> tuple[int, Any]:
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if authenticated and self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"
        request = urllib.request.Request(
            BASE_URL + API_PREFIX + path, data=body, headers=headers, method=method
        )
        try:
            with self.opener.open(request, timeout=15) as response:
                raw = response.read()
                return response.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            try:
                detail = json.loads(raw.decode("utf-8")).get("detail", "")
            except (ValueError, AttributeError):
                detail = "non-JSON response"
            # Never include request payloads, credentials, or response headers.
            raise ApiError(method, path, exc.code, str(detail)[:300]) from None

    def login(self, email: str, password: str) -> None:
        _, result = self.request(
            "POST", "/auth/login",
            {"email": email, "password": password}, authenticated=False,
        )
        self.access_token = result["data"]["access_token"]


def main() -> int:
    client = DevApiClient()
    project_id: str | None = None
    organization_id: str | None = None
    deleted = False

    print("Dev API business read/write verification")
    email = input("Dev account email: ").strip()
    password = getpass.getpass("Dev account password (input hidden): ")
    if not email or not password:
        print("DEV_API_RW_VERIFY_FAIL: Email and password are required")
        return 1

    try:
        client.login(email, password)
        _, me = client.request("GET", "/me")
        print(f"AUTHENTICATION_PASS user_id={me['data']['id']}")

        _, organizations = client.request("GET", "/me/organizations")
        rows = organizations.get("data", [])
        if not rows:
            print("DEV_API_RW_VERIFY_BLOCKED: Account has no active organization")
            return 2

        # The first active organization is returned by the authenticated membership query.
        organization_id = str(rows[0]["id"])
        print(f"ORGANIZATION_READ_PASS organization_id={organization_id}")

        suffix = secrets.token_hex(5).upper()
        project_key = f"DV{suffix}"
        project_name = f"Dev DB RW Verification {suffix}"
        _, created = client.request(
            "POST", f"/organizations/{organization_id}/projects",
            {
                "name": project_name,
                "key": project_key,
                "description": "Temporary Dev API database read/write verification; soft-deleted after test.",
            },
        )
        project = created["data"]
        project_id = str(project["id"])
        if project["key"] != project_key:
            raise RuntimeError("Created project key did not match the requested key")
        print(f"PROJECT_CREATE_PASS project_id={project_id}")

        _, fetched = client.request("GET", f"/projects/{project_id}")
        if fetched["data"]["name"] != project_name:
            raise RuntimeError("Project read-back did not match the created record")
        print("PROJECT_READBACK_PASS")

        updated_name = project_name + " Updated"
        _, updated = client.request(
            "PATCH", f"/projects/{project_id}",
            {"name": updated_name, "description": "Verified update; scheduled for soft deletion."},
        )
        if updated["data"]["name"] != updated_name:
            raise RuntimeError("Project update response did not contain the updated value")
        _, fetched_again = client.request("GET", f"/projects/{project_id}")
        if fetched_again["data"]["name"] != updated_name:
            raise RuntimeError("Updated project value was not persisted")
        print("PROJECT_UPDATE_AND_PERSISTENCE_PASS")

        client.request("DELETE", f"/projects/{project_id}")
        deleted = True
        _, deleted_rows = client.request(
            "GET", f"/organizations/{organization_id}/projects/deleted"
        )
        if not any(str(item["id"]) == project_id for item in deleted_rows.get("data", [])):
            raise RuntimeError("Soft-deleted project was not present in the deleted-project listing")
        print("PROJECT_SOFT_DELETE_AND_READBACK_PASS")
        print("DEV_API_RW_VERIFY_PASS")
        print("NOTE: One verification project remains as a soft-deleted audit record.")
        return 0

    except ApiError as exc:
        print(f"DEV_API_RW_VERIFY_FAIL: {exc}")
        if exc.status == 404 and project_id is None:
            print("HINT: The first active organization may not grant project.create permission.")
        return 1
    except Exception as exc:
        print(f"DEV_API_RW_VERIFY_FAIL: {type(exc).__name__}: {str(exc)[:300]}")
        return 1
    finally:
        if project_id is not None and not deleted and organization_id is not None:
            try:
                client.request("DELETE", f"/projects/{project_id}")
                print("CLEANUP_PASS: Verification project was soft-deleted after an incomplete run.")
            except Exception as cleanup_exc:
                print(
                    "CLEANUP_REQUIRED: Could not soft-delete verification project; "
                    f"project_id={project_id}; error={type(cleanup_exc).__name__}"
                )
        if client.access_token:
            try:
                client.request("POST", "/auth/logout")
            except Exception:
                print("NOTE: API logout failed; access token expires according to Dev auth settings.")


if __name__ == "__main__":
    sys.exit(main())
