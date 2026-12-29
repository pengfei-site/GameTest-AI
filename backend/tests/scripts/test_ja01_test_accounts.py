from __future__ import annotations

from argon2 import PasswordHasher
from pydantic import EmailStr, TypeAdapter

from scripts.postgres.e2e.create_ja01_test_accounts import (
    ACCOUNT_SPECS,
    generate_initial_credentials,
    hash_initial_password,
    validate_account_specs,
)


def test_ja01_account_matrix_uses_the_approved_email_and_role_pairs() -> None:
    validate_account_specs()
    assert [(item.email, item.role_code) for item in ACCOUNT_SPECS] == [
        ("ja01.admin@gametest-ai.example.com", "admin"),
        ("ja01.testlead@gametest-ai.example.com", "test_lead"),
        ("ja01.tester@gametest-ai.example.com", "tester"),
        ("ja01.viewer@gametest-ai.example.com", "viewer"),
    ]


def test_ja01_emails_pass_pydantic_emailstr_validation() -> None:
    adapter = TypeAdapter(EmailStr)
    assert [str(adapter.validate_python(item.email)) for item in ACCOUNT_SPECS] == [
        item.email for item in ACCOUNT_SPECS
    ]


def test_initial_passwords_are_unique_and_not_shared_between_accounts() -> None:
    passwords = [item["password"] for item in generate_initial_credentials()]
    assert len(passwords) == 4
    assert len(set(passwords)) == 4
    assert all(len(password) >= 32 for password in passwords)


def test_initial_password_hashes_are_argon2id_and_verify() -> None:
    password = generate_initial_credentials()[0]["password"]
    password_hash = hash_initial_password(password)
    assert password_hash.startswith("$argon2id$")
    assert password_hash != password
    assert PasswordHasher().verify(password_hash, password)
