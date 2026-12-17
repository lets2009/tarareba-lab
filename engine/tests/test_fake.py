import os
import subprocess
import sys
import urllib.request
import json
from datetime import date

from moshimo.fake import fake_downloader


def test_fake_deterministic_and_ranged():
    a = fake_downloader("7203.T", date(2020, 1, 1), date(2020, 12, 31), True)
    b = fake_downloader("7203.T", date(2020, 1, 1), date(2020, 12, 31), True)
    assert len(a) > 200 and a.equals(b)
    assert a.index.min().date() >= date(2020, 1, 1) and a.index.max().date() <= date(2020, 12, 31)
    assert (a["close"] > 0).all()


def test_fake_unknown_symbol_empty():
    assert fake_downloader("9999.T", date(2020, 1, 1), date(2020, 12, 31), True).empty


def test_main_uses_fake_data_when_env_set(tmp_path):
    env = {**os.environ, "MOSHIMO_FAKE_DATA": "1", "MOSHIMO_TOKEN": "tk"}
    p = subprocess.Popen([sys.executable, "-m", "moshimo", "--data-dir", str(tmp_path)], stdout=subprocess.PIPE, text=True, env=env)
    try:
        port = int(p.stdout.readline().split()[1])
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/backtest",
            data=json.dumps({"assets": [{"kind": "jp_stock", "code": "7203"}], "start": "2015-01-01", "end": "2020-12-31", "strategy": "ma_cross"}).encode(),
            headers={"Authorization": "Bearer tk", "Content-Type": "application/json"},
        )
        j = json.load(urllib.request.urlopen(req, timeout=30))
        assert j["trades"]
    finally:
        p.terminate()
        p.wait(10)
