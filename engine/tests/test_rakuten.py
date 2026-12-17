from datetime import date

import pytest

from moshimo.rakuten import parse_rakuten

JP_HEAD = "約定日,受渡日,銘柄コード,銘柄名,市場名称,口座区分,取引区分,売買区分,信用区分,弁済期限,数量［株］,単価［円］,手数料［円］,税金等［円］,諸費用［円］,税区分,受渡金額［円］,建約定日,建単価［円］,建手数料［円］,建手数料消費税［円］,金利（支払）〔円〕,金利（受取）〔円〕,逆日歩／特別空売り料（支払）〔円〕,逆日歩（受取）〔円〕,貸株料,事務管理費〔円〕（税抜）,名義書換料〔円〕（税抜）"
US_HEAD = "約定日,受渡日,ティッカー,銘柄名,口座,取引区分,売買区分,信用区分,弁済期限,決済通貨,数量［株］,単価［USドル］,約定代金［USドル］,為替レート,手数料［USドル］,税金［USドル］,受渡金額［USドル］,受渡金額［円］"
FUND_HEAD = "約定日,受渡日,ファンド名,分配金,口座,取引,買付方法,数量［口］,単価,経費,為替レート,受付金額[現地通貨],受渡金額/(ポイント利用)[円],決済通貨"


def q(*cells):
    return ",".join(f'"{c}"' for c in cells)


def jp_row(d, code, name, side, qty, price, amount, credit="-"):
    return q(d, d, code, name, "東証", "特定", "現物" if credit == "-" else "信用", side, credit, "-", qty, price, "500", "25", "0", "-", amount, "-", "0.0", "0", "0", "0", "0", "0", "0", "0", "0", "0")


def us_row(d, tic, side, qty, price, gross, rate, fee, tax, yen):
    return q(d, d, tic, "TEST " + tic, "特定", "現物", side, "-", "-", "円", qty, price, gross, rate, fee, tax, "-", yen)


def csv(head, *rows):
    return ("\r\n".join([head, *rows]) + "\r\n").encode("cp932")


JP = csv(
    JP_HEAD,
    jp_row("2006/3/27", "1808", "テスト建設", "売付", "500", "455.0", "227,166"),
    jp_row("2006/3/22", "1808", "テスト建設", "買付", "500", "435.0", "218,025"),
    jp_row("2006/3/27", "4842", "ＴＥＳＴ", "買付", "50", "2,620.0", "131,191"),
)


def test_parse_jp_rows():
    h = parse_rakuten([("tradehistory(JP)_1.csv", JP)])
    assert len(h.trades) == 3
    t = h.trades[0]
    assert (t.date, t.market, t.code, t.name, t.side, t.qty, t.price, t.amount_jpy) == (date(2006, 3, 22), "jp", "1808", "テスト建設", "buy", 500, 435.0, 218025)
    # 同じ日は買付を先に並べる（時刻が無いので、日計りの売りが保有0から始まらないように）
    assert [(t.code, t.side) for t in h.trades[1:]] == [("4842", "buy"), ("1808", "sell")]
    assert h.trades[1].price == 2620.0


def test_sorted_by_date():
    h = parse_rakuten([("a.csv", JP)])
    assert [t.date for t in h.trades] == sorted(t.date for t in h.trades)


def test_parse_us_rows_yen_amount():
    h = parse_rakuten([("us.csv", csv(US_HEAD, us_row("2025/8/19", "AAPB", "買付", "20", "25.0000", "500.00", "148.030", "2.25", "0.22", "74,381.00")))])
    t = h.trades[0]
    assert (t.market, t.code, t.side, t.qty, t.price, t.amount_jpy) == ("us", "AAPB", "buy", 20, 25.0, 74381.0)


def test_us_dollar_settled_amount_converted():
    buy = us_row("2025/8/19", "AAPB", "買付", "20", "25.0000", "500.00", "148.030", "2.25", "0.22", "-")
    sell = us_row("2025/9/17", "AAPB", "売付", "20", "26.2200", "524.40", "146.220", "2.35", "0.23", "-")
    h = parse_rakuten([("us.csv", csv(US_HEAD, buy, sell))])
    assert h.trades[0].amount_jpy == pytest.approx((500 + 2.25 + 0.22) * 148.03)
    assert h.trades[1].amount_jpy == pytest.approx((524.40 - 2.35 - 0.23) * 146.22)


def test_credit_rows_excluded_with_note():
    data = csv(JP_HEAD, jp_row("2020/1/6", "7203", "トヨタ", "買付", "100", "1,000.0", "100,000"), jp_row("2020/1/7", "7203", "トヨタ", "買付", "100", "1,000.0", "100,000", credit="制度"))
    h = parse_rakuten([("jp.csv", data)])
    assert len(h.trades) == 1
    assert any("信用取引" in n and "1 件" in n for n in h.notes)


def test_fund_file_skipped_with_note():
    fund = csv(FUND_HEAD, q("2019/11/1", "2019/11/5", "テスト投信", "再投資型", "NISA", "買付", "積立", "2,859", "10,495", "0", "-", "-", "3,000", "円"))
    h = parse_rakuten([("invst.csv", fund), ("jp.csv", JP)])
    assert len(h.trades) == 3
    assert any("投資信託は今回は対象外" in n for n in h.notes)


def test_unknown_csv_raises_when_nothing_readable():
    with pytest.raises(ValueError, match="楽天証券の取引履歴 CSV ではないようです"):
        parse_rakuten([("x.csv", "a,b\n1,2\n".encode())])


def test_duplicate_file_deduped():
    h = parse_rakuten([("a.csv", JP), ("a (1).csv", JP)])
    assert len(h.trades) == 3


def test_unparsed_rows_counted_in_note():
    data = csv(JP_HEAD, jp_row("2020/1/6", "7203", "トヨタ", "買付", "100", "1,000.0", "100,000"), jp_row("2020/1/7", "7203", "トヨタ", "入庫", "100", "1,000.0", "100,000"))
    h = parse_rakuten([("jp.csv", data)])
    assert len(h.trades) == 1
    assert any("読み取れなかった行 1 件" in n for n in h.notes)
