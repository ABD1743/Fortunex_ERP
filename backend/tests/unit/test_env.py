import pytest
from django.core.exceptions import ImproperlyConfigured

from config.env import Env


def test_typed_values():
    env = Env({"A": "5", "B": "true", "C": "x, y ,", "D": "off"})
    assert env.int("A") == 5
    assert env.bool("B") is True
    assert env.bool("D") is False
    assert env.list("C") == ["x", "y"]
    assert env.str("MISSING", "dflt") == "dflt"


def test_missing_required_fails_fast():
    with pytest.raises(ImproperlyConfigured):
        Env({}).str("DJANGO_SECRET_KEY")


def test_bad_bool():
    with pytest.raises(ImproperlyConfigured):
        Env({"X": "maybe"}).bool("X")
