"""銘柄名の候補一覧を作り直す（リリース前に実行）。

日本株: 金融庁 EDINET の提出者一覧（公共データ利用規約 第1.0版）。出典はアプリのフッターに表示する。
米国株: 環境変数 SEC_USER_AGENT（例: "会社名 連絡先メール"）があるときだけ SEC の company_tickers.json を取り込む。
        無いときは既存の symbols-us.json を残す。日本語の別名は us-aliases.json（手作業）。

使い方: python scripts/update-symbols.py
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import sys
import urllib.request
import zipfile
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "app" / "src" / "renderer" / "src" / "data"
EDINET = "https://disclosure2dl.edinet-fsa.go.jp/searchdocument/codelist/Edinetcode.zip"
SEC = "https://www.sec.gov/files/company_tickers.json"

_NAME_DROP = re.compile(r"株式会社|（株）|\(株\)|有限会社|合同会社")
# EDINET のヨミは小書き文字を大きく書く会社（カブシキガイシヤ）や誤記（カブキシ・カプシキ・ガブシキ等）がある。
# 社名の途中を消さないよう、先頭か末尾にあるときだけ除く。
_KAISHA = r"(?:[カガ]イ?[ブプ](?:シキ|キシ|シ)イ?|ユウゲン|ゴウドウ)[ガカ]イシ[ャヤ]"
_YOMI_DROP = re.compile(rf"^[\s　]*{_KAISHA}|{_KAISHA}[\s　]*$")


def clean(s: str, drop: re.Pattern) -> str:
    return re.sub(r"[\s　]+", " ", drop.sub("", s or "")).strip()


def edinet_rows(data: bytes) -> list[dict]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        name = next(n for n in z.namelist() if n.lower().endswith(".csv"))
        text = z.read(name).decode("cp932")
    lines = text.splitlines()[1:]  # 1行目は「ダウンロード実行日」
    out: dict[str, dict] = {}
    for r in csv.DictReader(io.StringIO("\n".join(lines))):
        code = (r.get("証券コード") or "").strip()
        if (r.get("上場区分") or "").strip() != "上場" or len(code) != 5:
            continue
        c = code[:4]
        try:
            cap = float((r.get("資本金") or "0").replace(",", ""))
        except ValueError:
            cap = 0.0
        out[c] = {"c": c, "n": clean(r["提出者名"], _NAME_DROP), "y": clean(r["提出者名（ヨミ）"], _YOMI_DROP), "i": (r.get("提出者業種") or "").strip(), "_cap": cap}
    # 名前で探したときに大きい会社から出るよう、資本金の大きい順に並べておく（画面側は名前一致をこの順で出す）
    rows = sorted(out.values(), key=lambda x: (-x["_cap"], x["c"]))
    for x in rows:
        del x["_cap"]
    return rows


def sec_user_agent() -> str | None:
    """SEC に名乗る連絡先。環境変数 SEC_USER_AGENT（Windows はユーザー・システム環境変数の登録値も読む）。"""
    ua = os.environ.get("SEC_USER_AGENT")
    if ua or sys.platform != "win32":
        return ua
    import winreg

    for root, path in ((winreg.HKEY_CURRENT_USER, "Environment"), (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
        try:
            with winreg.OpenKey(root, path) as k:
                v = winreg.QueryValueEx(k, "SEC_USER_AGENT")[0]
                if v:
                    return v
        except OSError:
            continue
    return None


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(EDINET, timeout=60) as res:
        jp = edinet_rows(res.read())
    if len(jp) < 3000:
        print(f"EDINET の上場会社が {len(jp)} 件しかありません。中止します", file=sys.stderr)
        return 1
    (OUT / "symbols-jp.json").write_text(json.dumps(jp, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"symbols-jp.json: {len(jp)} 件")

    ua = sec_user_agent()
    if ua:
        req = urllib.request.Request(SEC, headers={"User-Agent": ua})
        with urllib.request.urlopen(req, timeout=60) as res:
            raw = json.load(res)
        # SEC の一覧はおおむね時価総額の大きい順。その順番のまま残す（名前で探したとき大きい会社から出る）
        seen: dict[str, dict] = {}
        for v in raw.values():
            c = v["ticker"].upper().replace("-", ".")
            # 種類株（BRK.B など）は残し、ワラント・ユニット・ライツ（.WT／末尾 W・U・R の5文字）は除く
            if not re.fullmatch(r"[A-Z]{1,5}(\.[A-C])?", c) or (len(c) == 5 and c[-1] in "WUR"):
                continue
            if c not in seen:
                seen[c] = {"c": c, "n": v["title"]}
        us = list(seen.values())
        (OUT / "symbols-us.json").write_text(json.dumps(us, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"symbols-us.json: {len(us)} 件")
    else:
        print("SEC_USER_AGENT が無いため、米国株の一覧は更新しません")
    return 0


if __name__ == "__main__":
    sys.exit(main())
