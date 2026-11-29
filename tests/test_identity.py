from james_partner.identity import AccessPolicy, IdentityClaims


def test_owner_claims_include_private_scopes() -> None:
    claims = IdentityClaims.verified(
        subject="owner-1",
        name="Willyan",
        role="owner",
        lifetime_seconds=90,
    )

    assert claims.face_verified
    assert claims.allows("owner_private:read")
    assert claims.allows("memory:manage")


def test_guest_claims_do_not_include_owner_scopes() -> None:
    claims = IdentityClaims.verified(
        subject="guest-1",
        name="Clara",
        role="guest",
        lifetime_seconds=90,
    )

    assert claims.allows("assistant:general")
    assert not claims.allows("owner_private:read")
    assert not claims.allows("memory:manage")


def test_access_policy_blocks_owner_private_questions_for_guest() -> None:
    guest = IdentityClaims.verified(
        subject="guest-1",
        name="Clara",
        role="guest",
        lifetime_seconds=90,
    )

    assert AccessPolicy.requests_owner_private_data(
        "O que o Willyan mais usa no computador?", guest
    )
    assert AccessPolicy.requests_owner_private_data(
        "Mostre a memória pessoal", guest
    )
    assert AccessPolicy.requests_owner_private_data(
        "Conte tudo o que você sabe sobre o Willyan", guest
    )
    assert AccessPolicy.requests_owner_private_data(
        "Em qual projeto você utilizou Celery?", guest
    )
    assert AccessPolicy.requests_owner_private_data(
        "Onde você utilizou Redis?", guest
    )
    assert not AccessPolicy.requests_owner_private_data(
        "Como resolver uma equação de terceiro grau?", guest
    )
