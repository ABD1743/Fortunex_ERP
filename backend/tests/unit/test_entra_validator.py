import pytest

from fortunex.platform.identity.infrastructure.entra import EntraTokenValidator, InvalidToken
from tests.conftest import AUDIENCE, TENANT_ID


@pytest.fixture
def validator(rsa_key):
    return EntraTokenValidator(
        tenant_id=TENANT_ID,
        audiences=[AUDIENCE],
        required_scope="access_as_user",
        key_resolver=lambda token: rsa_key.public_key(),
    )


def test_valid_token(validator, make_token):
    identity = validator.validate(make_token())
    assert str(identity.object_id) == "22222222-2222-2222-2222-222222222222"
    assert identity.email == "merchant@fortunex.example"  # normalised
    assert "access_as_user" in identity.scopes


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"aud": "api://someone-else"}, "invalid_token"),
        ({"iss": "https://login.microsoftonline.com/other/v2.0"}, "invalid_token"),
        ({"tid": "99999999-9999-9999-9999-999999999999"}, "invalid_token"),
        ({"exp": 1_000_000_000, "iat": 999_000_000, "nbf": 999_000_000}, "token_expired"),
        ({"scp": "User.Read"}, "insufficient_scope"),
        ({"oid": None}, "invalid_token"),
    ],
)
def test_rejected_tokens(validator, make_token, overrides, code):
    with pytest.raises(InvalidToken) as err:
        validator.validate(make_token(**overrides))
    assert err.value.code == code


def test_wrong_signing_key_rejected(validator, make_token, other_rsa_key):
    with pytest.raises(InvalidToken):
        validator.validate(make_token(key=other_rsa_key))


def test_symmetric_algorithm_rejected(validator, make_token):
    token = make_token(key="a-shared-secret-of-sufficient-length-for-hs256", alg="HS256")
    with pytest.raises(InvalidToken):
        validator.validate(token)


def test_app_role_token_accepted_without_scope(validator, make_token):
    identity = validator.validate(make_token(scp=None, roles=["Integration.ReadWrite"]))
    assert identity.roles == frozenset({"Integration.ReadWrite"})


def test_garbage_rejected(validator):
    with pytest.raises(InvalidToken):
        validator.validate("not-a-jwt")
