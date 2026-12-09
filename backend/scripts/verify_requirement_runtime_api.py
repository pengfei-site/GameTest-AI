from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import UUID, uuid4

import asyncpg


BASE_URL = "http://127.0.0.1:8000/api/v1"
ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT / ".env.local-e2e"


def read_env(path: Path) -> dict[str, str]:
    if not path.is_file():
        raise RuntimeError(f"Missing private environment file: {path.name}")
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


class Api:
    def __init__(self, token: str) -> None:
        self.token = token

    def request(self, method: str, path: str, payload: dict | None = None):
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Accept": "application/json", "Authorization": f"Bearer {self.token}"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(BASE_URL + path, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                raw = response.read()
                return response.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            # Keep diagnostics secret-free: do not print payloads, headers, or response body.
            return exc.code, None


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


async def verify_runtime_database_guards(
    env: dict[str, str], version_id: str, original_text: str, expected_hash: str
) -> None:
    """Verify the live Runtime DB ACL and immutable-version trigger without changing data."""
    password = env.get("LOCAL_E2E_POSTGRES_PASSWORD", "")
    require(bool(password), "LOCAL_E2E_POSTGRES_PASSWORD must be configured locally.")
    connection = await asyncpg.connect(
        host="127.0.0.1",
        port=int(env.get("LOCAL_E2E_POSTGRES_PORT", "55432")),
        database=env.get("LOCAL_E2E_POSTGRES_DB", "gametest_ai_e2e"),
        user=env.get("LOCAL_E2E_POSTGRES_USER", "gametest_e2e"),
        password=password,
        timeout=10,
    )
    try:
        privileges = await connection.fetchrow(
            """
            SELECT
                has_table_privilege(current_user, 'public.requirement_document_versions', 'UPDATE') AS can_update,
                has_table_privilege(current_user, 'public.requirement_document_versions', 'DELETE') AS can_delete
            """
        )
        require(
            privileges is not None and not privileges["can_update"] and not privileges["can_delete"],
            "Runtime role unexpectedly has UPDATE or DELETE privilege on requirement_document_versions.",
        )
        trigger = await connection.fetchrow(
            """
            SELECT tgname, tgenabled
            FROM pg_trigger
            WHERE tgrelid = 'public.requirement_document_versions'::regclass
              AND NOT tgisinternal
              AND tgname = 'trg_requirement_document_versions_immutable'
            """
        )
        require(
            trigger is not None and trigger["tgenabled"] in (b"O", b"A", "O", "A"),
            "Requirement version immutable trigger is missing or disabled.",
        )
        print("RUNTIME_DB_APPEND_ONLY_ACL_AND_TRIGGER_PRESENT_PASS")

        for operation, statement in (
            (
                "UPDATE",
                "UPDATE public.requirement_document_versions SET extracted_text=$1 WHERE id=$2",
            ),
            ("DELETE", "DELETE FROM public.requirement_document_versions WHERE id=$1"),
        ):
            try:
                if operation == "UPDATE":
                    await connection.execute(statement, "tampered by runtime SQL", UUID(version_id))
                else:
                    await connection.execute(statement, UUID(version_id))
            except asyncpg.InsufficientPrivilegeError:
                continue
            raise RuntimeError(f"Runtime SQL {operation} unexpectedly succeeded.")

        unchanged = await connection.fetchrow(
            """
            SELECT extracted_text, content_sha256
            FROM public.requirement_document_versions
            WHERE id=$1
            """,
            UUID(version_id),
        )
        require(
            unchanged is not None
            and unchanged["extracted_text"] == original_text
            and unchanged["content_sha256"] == expected_hash,
            "Runtime SQL mutation attempt changed or removed the original requirement version.",
        )
        print("RUNTIME_DB_DIRECT_UPDATE_DELETE_DENIED_PASS")
    finally:
        await connection.close()


def main() -> int:
    env = read_env(ENV_FILE)
    email = env.get("E2E_EMAIL", "").strip()
    password = env.get("E2E_PASSWORD", "")
    require(bool(email and password), "E2E_EMAIL / E2E_PASSWORD must be configured locally.")

    login_req = urllib.request.Request(
        BASE_URL + "/auth/login",
        data=json.dumps({"email": email, "password": password}).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(login_req, timeout=30) as response:
            login = json.loads(response.read())
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Login failed with HTTP {exc.code}; check local E2E account configuration.") from None

    token = login["data"]["access_token"]
    api = Api(token)
    created_projects: list[str] = []
    created_documents: list[str] = []
    try:
        status, org_response = api.request("GET", "/me/organizations")
        require(status == 200, f"Organization listing failed: HTTP {status}.")
        orgs = org_response["data"]
        require(bool(orgs), "E2E account has no active organization.")
        primary_org = str(orgs[0]["id"])
        secondary_org = str(orgs[1]["id"]) if len(orgs) > 1 else primary_org

        suffix = uuid4().hex[:8].upper()
        project_ids: list[str] = []
        for index, org_id in enumerate([primary_org, secondary_org]):
            status, result = api.request(
                "POST",
                f"/organizations/{org_id}/projects",
                {
                    "name": f"Runtime Requirement API {suffix} {index + 1}",
                    "key": f"R{suffix}{index + 1}",
                    "description": "Temporary real Runtime API acceptance project.",
                },
            )
            require(status == 201, f"Project setup failed: HTTP {status}.")
            project_id = str(result["data"]["id"])
            project_ids.append(project_id)
            created_projects.append(project_id)

        project_a = project_ids[0]
        project_b = project_ids[1] if len(project_ids) > 1 else project_ids[0]
        title = f"Runtime API requirement {suffix}"
        status, document_response = api.request(
            "POST",
            f"/projects/{project_a}/requirement-documents",
            {"title": title, "description": "Real Runtime Role API acceptance."},
        )
        require(status == 201, f"Document creation failed: HTTP {status}.")
        document_id = str(document_response["data"]["id"])
        created_documents.append(document_id)
        print("DOCUMENT_CREATE_PASS")

        original_text = f"Runtime API initial requirement {suffix}: refunds are idempotent."
        status, first = api.request(
            "POST",
            f"/projects/{project_a}/requirement-documents/{document_id}/versions",
            {
                "extracted_text": original_text,
                "original_filename": "runtime-requirement.txt",
                "content_type": "text/plain",
                "parser_name": "manual",
                "parser_version": "1",
            },
        )
        require(status == 201, f"First version append failed: HTTP {status}.")
        first_data = first["data"]
        first_id = str(first_data["id"])
        expected_hash = hashlib.sha256(original_text.encode("utf-8")).hexdigest()
        require(first_data["version_no"] == 1, "First version number is not 1.")
        require(first_data["content_sha256"] == expected_hash, "First version SHA-256 mismatch.")
        print("VERSION_1_APPEND_AND_SHA256_PASS")

        def append_concurrent(label: str):
            content = f"Concurrent Runtime API revision {label} {suffix}."
            return content, api.request(
                "POST",
                f"/projects/{project_a}/requirement-documents/{document_id}/versions",
                {
                    "extracted_text": content,
                    "original_filename": f"concurrent-{label}.txt",
                    "content_type": "text/plain",
                    "parser_name": "manual",
                    "parser_version": "1",
                },
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            concurrent = list(pool.map(append_concurrent, ["A", "B"]))
        numbers = []
        for content, (append_status, result) in concurrent:
            require(append_status == 201, f"Concurrent append failed: HTTP {append_status}.")
            data = result["data"]
            numbers.append(data["version_no"])
            require(
                data["content_sha256"] == hashlib.sha256(content.encode("utf-8")).hexdigest(),
                "Concurrent version SHA-256 mismatch.",
            )
        require(sorted(numbers) == [2, 3], f"Concurrent version allocation mismatch: {numbers}.")
        print("CONCURRENT_APPEND_VERSION_ALLOCATION_PASS")

        status, history = api.request(
            "GET", f"/projects/{project_a}/requirement-documents/{document_id}/versions"
        )
        require(status == 200, f"Version history read failed: HTTP {status}.")
        history_rows = history["data"]
        require(len(history_rows) == 3, "Version history does not contain exactly three versions.")
        original = next((row for row in history_rows if str(row["id"]) == first_id), None)
        require(original is not None, "Original version disappeared from history.")
        require(original["extracted_text"] == original_text, "Original version content changed.")
        require(original["content_sha256"] == expected_hash, "Original version hash changed.")
        print("APPEND_ONLY_HISTORY_PRESERVATION_PASS")

        # No version update/delete route is exposed by the Runtime API.
        for method in ("PATCH", "PUT", "DELETE"):
            mutation_status, _ = api.request(
                method,
                f"/projects/{project_a}/requirement-documents/{document_id}/versions/{first_id}",
                {"extracted_text": "tampered"} if method != "DELETE" else None,
            )
            require(
                mutation_status in (404, 405),
                f"Version mutation route unexpectedly responded HTTP {mutation_status}.",
            )
        print("VERSION_MUTATION_API_REJECTED_PASS")

        asyncio.run(verify_runtime_database_guards(env, first_id, original_text, expected_hash))

        # The same document ID must not be usable through a different project scope.
        isolation_status, _ = api.request(
            "POST",
            f"/projects/{project_b}/requirement-documents/{document_id}/versions",
            {"extracted_text": "cross-scope attempt"},
        )
        require(isolation_status == 404, f"Cross-project/org isolation returned HTTP {isolation_status}, expected 404.")
        scope_label = "organization" if secondary_org != primary_org else "project"
        print(f"{scope_label.upper()}_SCOPE_ISOLATION_PASS")

        print("RUNTIME_REQUIREMENT_API_ACCEPTANCE_PASS")
        print("NOTE: Requirement documents/versions remain as audit data; temporary projects are soft-deleted.")
        return 0
    finally:
        for project_id in reversed(created_projects):
            status, _ = api.request("DELETE", f"/projects/{project_id}")
            if status not in (204, 404):
                print(f"CLEANUP_WARNING: project soft-delete returned HTTP {status}; project_id={project_id}")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"RUNTIME_REQUIREMENT_API_ACCEPTANCE_FAIL: {type(exc).__name__}: {exc}")
        sys.exit(1)
