import subprocess
import sys
import urllib.request

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from moshimo.api import create_app
from moshimo.data import PriceStore

from conftest import FakeDownloader, make_px

TOKEN = "t0ken"
H = {"Authorization": f"Bearer {TOKEN}"}


def series(n=400, seed=0, base=100.0, start="2020-01-01"):
    rng = np.random.default_rng(seed)
    c = base + np.cumsum(rng.normal(0, 1, n))
    return make_px(list(np.maximum(c, 1)), start=start)


TABLE = {"7203.T": series(), "AAPL": series(seed=1), "USDJPY=X": make_px([150.0] * 400, start="2020-01-01"), "1306.T": series(seed=2)}


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(PriceStore(tmp_path / "p.db", FakeDownloader(TABLE)), TOKEN))


def body(**kw):
    b = {
        "assets": [{"kind": "jp_stock", "code": "7203", "weight": 1.0}],
        "start": "2019-06-01",
        "end": "2021-06-30",
        "strategy": "ma_cross",
        "params": {"short": 5, "long": 20},
        "use_lot": False,
    }
    b.update(kw)
    return b


def test_requires_token(client):
    assert client.get("/health").status_code == 401
    assert client.get("/health", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/health", headers=H).json()["ok"] is True


def test_preflight_without_token(client):
    r = client.options("/backtest", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization,content-type"})
    assert r.status_code == 200


def test_meta_has_strategies_and_disclaimer(client):
    j = client.get("/meta", headers=H).json()
    assert len(j["strategies"]) == 7
    assert "投資助言ではありません" in j["disclaimer"]
    assert {p["code"] for p in j["index_presets"]} >= {"N225", "SPX"}
    assert j["fx_pairs"][0] == "USDJPY"


def test_backtest_happy(client):
    r = client.post("/backtest", headers=H, json=body())
    assert r.status_code == 200, r.text
    j = r.json()
    for k in ["metrics", "benchmark_metrics", "equity", "benchmark", "drawdown", "price", "trades", "notes"]:
        assert k in j
    assert j["period"][0] == "2020-01-01"  # データのある期間に切り詰め
    assert j["equity"][0][1] == 1_000_000
    assert j["trades"] and j["trades"][0]["entry_date"]


def test_unknown_symbol_404(client):
    r = client.post("/backtest", headers=H, json=body(assets=[{"kind": "jp_stock", "code": "9999"}]))
    assert r.status_code == 404 and "銘柄が見つかりません" in r.json()["error"]


def test_offline_503(tmp_path):
    c = TestClient(create_app(PriceStore(tmp_path / "p.db", FakeDownloader(error=ConnectionError())), TOKEN))
    r = c.post("/backtest", headers=H, json=body())
    assert r.status_code == 503 and "通信" in r.json()["error"]


def test_invalid_input_400(client):
    r = client.post("/backtest", headers=H, json=body(params={"short": 50, "long": 20}))
    assert r.status_code == 400 and r.json()["error"]


def test_short_ignored_for_stock(client):
    r = client.post("/backtest", headers=H, json=body(direction="both"))
    assert all(t["side"] == "long" for t in r.json()["trades"])


def test_fx_both_directions(client):
    r = client.post("/backtest", headers=H, json=body(assets=[{"kind": "jp_stock", "code": "7203"}], direction="both"))
    assert r.status_code == 200
    fx_body = body(assets=[{"kind": "fx", "code": "USDJPY"}], direction="both")
    TABLE["USDJPY=X"] = series(seed=4, base=150)
    try:
        j = client.post("/backtest", headers=H, json=fx_body).json()
        assert {t["side"] for t in j["trades"]} == {"long", "short"}
        assert any("スワップ" in n for n in j["notes"])
    finally:
        TABLE["USDJPY=X"] = make_px([150.0] * 400, start="2020-01-01")


def test_us_stock_converted_to_jpy(client):
    jp = client.post("/backtest", headers=H, json=body(assets=[{"kind": "us_stock", "code": "AAPL"}], strategy="buy_and_hold", params={}, currency="JPY")).json()
    loc = client.post("/backtest", headers=H, json=body(assets=[{"kind": "us_stock", "code": "AAPL"}], strategy="buy_and_hold", params={}, currency="LOCAL")).json()
    assert jp["price"][0][1] == pytest.approx(loc["price"][0][1] * 150)
    assert any("円換算" in n for n in jp["notes"])


def test_dca(client):
    j = client.post("/backtest", headers=H, json=body(strategy="dca", params={"monthly": 30000, "day": 1}, initial_cash=0)).json()
    assert j["invested"][-1][1] == 30000 * len(j["trades"])
    assert j["benchmark"][0][1] == pytest.approx(j["invested"][-1][1])


def test_rebalance(client):
    j = client.post(
        "/backtest",
        headers=H,
        json=body(assets=[{"kind": "jp_stock", "code": "7203", "weight": 0.5}, {"kind": "index", "code": "TOPIX", "weight": 0.5}], strategy="rebalance", params={"freq": "Q"}),
    ).json()
    assert {t["symbol"] for t in j["trades"]} == {"7203", "TOPIX"}


def test_multiple_assets_only_for_rebalance(client):
    r = client.post("/backtest", headers=H, json=body(assets=[{"kind": "jp_stock", "code": "7203"}, {"kind": "index", "code": "TOPIX"}]))
    assert r.status_code == 400


def test_too_short_period_400(client):
    r = client.post("/backtest", headers=H, json=body(start="2019-12-01", end="2020-01-01"))
    assert r.status_code == 400 and "足りません" in r.json()["error"]


def test_main_prints_ready(tmp_path):
    p = subprocess.Popen([sys.executable, "-m", "moshimo", "--port", "0", "--token", TOKEN, "--data-dir", str(tmp_path)], stdout=subprocess.PIPE, text=True)
    try:
        line = p.stdout.readline().strip()
        assert line.startswith("READY ")
        port = int(line.split()[1])
        req = urllib.request.Request(f"http://127.0.0.1:{port}/health", headers=H)
        assert urllib.request.urlopen(req, timeout=10).status == 200
    finally:
        p.terminate()
        p.wait(10)


def test_use_lot_false_still_respects_index_min_unit(client):
    from moshimo.api import unit_for
    from moshimo.symbols import resolve as r

    assert unit_for(r("jp_stock", "7203"), False) == 1
    assert unit_for(r("jp_stock", "7203"), True) == 100
    assert unit_for(r("index", "SPX"), False) == 0.001


def test_single_asset_trades_have_name(client):
    j = client.post("/backtest", headers=H, json=body()).json()
    assert j["trades"][0]["name"] == "7203"


def test_unadjusted_split_is_fixed_and_noted(tmp_path):
    closes = [1000.0 + i for i in range(30)] + [103.0 + i * 0.1 for i in range(30)]
    table = {"1306.T": make_px(closes, start="2020-01-01")}
    c = TestClient(create_app(PriceStore(tmp_path / "p.db", FakeDownloader(table)), TOKEN))
    j = c.post("/backtest", headers=H, json=body(assets=[{"kind": "index", "code": "TOPIX"}], strategy="buy_and_hold", params={})).json()
    assert any("分割" in n and "TOPIX" in n for n in j["notes"])
    assert j["price"][0][1] == pytest.approx(1000.0 * 103.0 / 1029.0, rel=1e-6)


def test_stock_real_jump_not_rewritten(tmp_path):
    closes = [100.0 + i for i in range(30)] + [260.0 + i for i in range(30)]  # 本物の +100% 急騰
    c = TestClient(create_app(PriceStore(tmp_path / "p.db", FakeDownloader({"7203.T": make_px(closes, start="2020-01-01")})), TOKEN))
    j = c.post("/backtest", headers=H, json=body(strategy="buy_and_hold", params={})).json()
    assert j["price"][0][1] == 100.0
    assert not any("分割" in n for n in j["notes"])


def test_local_currency_reports_usd(client):
    j = client.post("/backtest", headers=H, json=body(assets=[{"kind": "us_stock", "code": "AAPL"}], strategy="buy_and_hold", params={}, currency="LOCAL", initial_cash=10000)).json()
    assert j["display_currency"] == "USD"
    assert j["equity"][0][1] == 10000
    jp = client.post("/backtest", headers=H, json=body()).json()
    assert jp["display_currency"] == "JPY"


def test_local_currency_ignored_for_jpy_assets(client):
    j = client.post("/backtest", headers=H, json=body(currency="LOCAL")).json()
    assert j["display_currency"] == "JPY"


def test_rebalance_mixed_currency_local_rejected(client):
    r = client.post(
        "/backtest",
        headers=H,
        json=body(assets=[{"kind": "jp_stock", "code": "7203", "weight": 0.5}, {"kind": "us_stock", "code": "AAPL", "weight": 0.5}], strategy="rebalance", params={"freq": "Y"}, currency="LOCAL"),
    )
    assert r.status_code == 400 and "円" in r.json()["error"]


import base64  # noqa: E402

FUND_CSV = "年月日,基準価額(円),純資産総額（百万円）,分配金,決算期\n" + "".join(
    f"{d.year}年{d.month:02d}月{d.day:02d}日,{10000 + i * 5},{100},{'300' if i == 200 else ''},\n" for i, d in enumerate(pd.bdate_range("2020-01-01", periods=400))
)


def import_fund(client, name="サンプル投信", csv_text=FUND_CSV, **kw):
    return client.post("/funds/import", headers=H, json={"filename": "sample.csv", "content_b64": base64.b64encode(csv_text.encode("cp932")).decode(), "name": name, **kw})


def test_fund_import_list_backtest_delete(client):
    r = import_fund(client)
    assert r.status_code == 200, r.text
    fid = r.json()["id"]
    assert client.get("/funds", headers=H).json()["funds"][0]["name"] == "サンプル投信"
    j = client.post("/backtest", headers=H, json=body(assets=[{"kind": "fund", "code": fid}], strategy="dca", params={"monthly": 30000, "day": 1}, initial_cash=0)).json()
    assert j["trades"] and j["trades"][0]["name"] == "サンプル投信"
    raw = client.post("/backtest", headers=H, json=body(assets=[{"kind": "fund", "code": fid}], strategy="buy_and_hold", params={}, adjusted=False)).json()
    assert any("分配金を含まない" in n for n in raw["notes"])
    assert client.delete(f"/funds/{fid}", headers=H).json()["ok"] is True
    assert client.post("/backtest", headers=H, json=body(assets=[{"kind": "fund", "code": fid}], strategy="buy_and_hold", params={})).status_code == 404


def test_fund_import_need_mapping(client):
    r = import_fund(client, csv_text="a,b\n2024/01/04,1\n2024/01/05,2\n")
    assert r.status_code == 422
    j = r.json()
    assert j["need_mapping"] is True and j["columns"] == ["a", "b"]
    r2 = import_fund(client, csv_text="a,b\n2024/01/04,1\n2024/01/05,2\n", mapping={"date": "a", "price": "b", "distribution": None})
    assert r2.status_code == 200


def test_fund_rebalance_with_stock(client):
    fid = import_fund(client).json()["id"]
    j = client.post("/backtest", headers=H, json=body(assets=[{"kind": "fund", "code": fid, "weight": 0.5}, {"kind": "jp_stock", "code": "7203", "weight": 0.5}], strategy="rebalance", params={"freq": "Y"})).json()
    assert {t["name"] for t in j["trades"]} >= {"サンプル投信"}


def test_fund_import_same_name_conflict_then_overwrite(client):
    assert import_fund(client).status_code == 200
    r = import_fund(client)
    assert r.status_code == 409 and r.json()["exists"] is True
    assert import_fund(client, overwrite=True).status_code == 200


def test_fund_trades_quantity_in_kuchi(client):
    fid = import_fund(client).json()["id"]
    j = client.post("/backtest", headers=H, json=body(assets=[{"kind": "fund", "code": fid}], strategy="dca", params={"monthly": 30000, "day": 1}, initial_cash=0)).json()
    t = j["trades"][0]
    assert t["qty_unit"] == "口" and t["qty"] >= 1 and float(t["qty"]).is_integer()
    assert t["price_unit"] == "1万口あたり"
    s = client.post("/backtest", headers=H, json=body()).json()["trades"][0]
    assert s.get("qty_unit") in (None, "株")


RAKUTEN_JP = (
    "約定日,受渡日,銘柄コード,銘柄名,市場名称,口座区分,取引区分,売買区分,信用区分,弁済期限,数量［株］,単価［円］,手数料［円］,税金等［円］,諸費用［円］,税区分,受渡金額［円］\r\n"
    '"2020/1/6","2020/1/8","7203","トヨタ","東証","特定","現物","買付","-","-","100","100.0","0","0","0","-","10,000"\r\n'
    '"2020/3/2","2020/3/4","7203","トヨタ","東証","特定","現物","売付","-","-","50","110.0","0","0","0","-","5,500"\r\n'
).encode("cp932")


@pytest.fixture
def aclient(tmp_path):
    st = PriceStore(tmp_path / "p.db", FakeDownloader(TABLE), split_downloader=lambda s: pd.Series(dtype=float))
    return TestClient(create_app(st, TOKEN))


def test_actual_analyze_ok(aclient):
    import base64

    f = {"filename": "tradehistory(JP).csv", "content_b64": base64.b64encode(RAKUTEN_JP).decode()}
    r = aclient.post("/actual/analyze", headers=H, json={"files": [f], "benchmark": "TOPIX"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["trade_count"] == 2 and j["curve"] and j["summary"]["sells"] == 1
    assert j["by_symbol"][0]["code"] == "7203"


def test_actual_analyze_bad_csv_400(aclient):
    import base64

    f = {"filename": "x.csv", "content_b64": base64.b64encode(b"a,b\n1,2\n").decode()}
    r = aclient.post("/actual/analyze", headers=H, json={"files": [f], "benchmark": "TOPIX"})
    assert r.status_code == 400 and "楽天証券の取引履歴" in r.json()["error"]


def test_actual_analyze_requires_files(aclient):
    assert aclient.post("/actual/analyze", headers=H, json={"files": []}).status_code in (400, 422)
