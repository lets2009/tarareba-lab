import pytest

from moshimo.symbols import FX_PAIRS, INDEX_PRESETS, resolve


def test_jp_stock():
    a = resolve("jp_stock", "7203")
    assert (a.yahoo, a.currency, a.lot) == ("7203.T", "JPY", 100)


def test_jp_stock_alnum():
    assert resolve("jp_stock", "130a").yahoo == "130A.T"


def test_us_stock():
    a = resolve("us_stock", "aapl")
    assert (a.yahoo, a.currency, a.lot) == ("AAPL", "USD", 1)


def test_us_stock_with_dot():
    assert resolve("us_stock", "brk.b").yahoo == "BRK-B"


def test_index():
    assert resolve("index", "N225").yahoo == "^N225"
    assert resolve("index", "SPX").currency == "USD"
    assert resolve("index", "TOPIX").yahoo == "1306.T"


def test_fx():
    a = resolve("fx", "usdjpy")
    assert (a.yahoo, a.pip, a.currency) == ("USDJPY=X", 0.01, "JPY")


def test_presets_listed():
    assert set(INDEX_PRESETS) == {"N225", "TOPIX", "SPX", "DJI", "NDX"}
    assert FX_PAIRS == ["USDJPY", "EURJPY", "GBPJPY", "AUDJPY"]


@pytest.mark.parametrize(
    "k,c", [("jp_stock", "72"), ("jp_stock", ""), ("fx", "EURUSD"), ("index", "XXX"), ("us_stock", "TOOLONGX"), ("bond", "1")]
)
def test_invalid(k, c):
    with pytest.raises(ValueError):
        resolve(k, c)


def test_index_allows_fractional_units():
    assert resolve("index", "SPX").lot == 0.001
    assert resolve("index", "N225").lot == 0.001
    assert resolve("index", "TOPIX").lot == 1  # 実在の ETF
