import pytest

from karma_web.config import Settings

VARS = ("KARMA_MATHS_MIN_CONF", "KARMA_MATHS_MIN_TOKEN")


@pytest.mark.parametrize("var", VARS)
@pytest.mark.parametrize("bad", ["nan", "inf", "-inf", "-0.1", "1.5", "abc", ""])
def test_bad_gate_rejected(monkeypatch, var, bad):
    monkeypatch.setenv(var, bad)
    with pytest.raises(ValueError, match=var):
        Settings()


@pytest.mark.parametrize("var", VARS)
def test_valid_gate_accepted(monkeypatch, var):
    monkeypatch.setenv(var, "0.95")
    s = Settings()
    assert getattr(s, "maths_min_conf" if var == VARS[0] else "maths_min_token") == 0.95


def test_defaults(monkeypatch):
    for v in VARS:
        monkeypatch.delenv(v, raising=False)
    s = Settings()
    assert (s.maths_min_conf, s.maths_min_token) == (0.99, 0.90)
