from __future__ import annotations

import pytest
from argon2 import PasswordHasher
from pydantic import EmailStr, TypeAdapter

from scripts.postgres.e2e.create_ja01_test_accounts import (
    ACCOUNT_SPECS,
    generate_initial_credentials,
    hash_initial_password,
    parse_expected_owner_user_id,
    validate_account_specs,
    validate_owner_identity,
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


def test_expected_owner_user_id_requires_a_canonical_uuid() -> None:
    from scripts.postgres.e2e.create_ja01_test_accounts import PreflightError

    expected = "8e7fe89e-3b79-4f13-afff-e8162c151da1"
    assert str(parse_expected_owner_user_id(expected)) == expected
    with pytest.raises(PreflightError):
        parse_expected_owner_user_id(None)
    with pytest.raises(PreflightError):
        parse_expected_owner_user_id("not-a-uuid")


def test_owner_identity_must_match_the_confirmed_user_id() -> None:
    from scripts.postgres.e2e.create_ja01_test_accounts import PreflightError

    expected = parse_expected_owner_user_id("8e7fe89e-3b79-4f13-afff-e8162c151da1")
    validate_owner_identity(expected, expected)
    with pytest.raises(PreflightError):
        validate_owner_identity(
            parse_expected_owner_user_id("8e7fe89e-3b79-4f13-afff-e8162c151da2"),
            expected,
        )
