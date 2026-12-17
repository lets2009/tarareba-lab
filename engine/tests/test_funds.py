import pandas as pd
import pytest

from moshimo.funds import NeedMapping, parse_fund_csv

KYOKAI = (
    "年月日,基準価額(円),純資産総額（百万円）,分配金,決算期\n"
    "2024年01月04日,10000,10,,\n"
    "2024年01月05日,10100,11,,\n"
    "2024年01月09日,9600,11,500,1\n"
    "2024年01月10日,9700,12,,\n"
)


def test_kyokai_shift_jis():
    p = parse_fund_csv(KYOKAI.encode("cp932"))
    assert list(p.nav.values) == [10000, 10100, 9600, 9700]
    assert p.nav.index[0] == pd.Timestamp("2024-01-04")
    assert p.distribution[pd.Timestamp("2024-01-09")] == 500
    assert p.distribution.sum() == 500


def test_utf8_bom_slash_dates_and_commas():
    csv = '\ufeff日付,基準価額,分配金\n2024/01/04,"10,000",-\n2024/01/05,"10,250",0\n'
    p = parse_fund_csv(csv.encode("utf-8"))
    assert list(p.nav.values) == [10000, 10250]
    assert (p.distribution == 0).all()


def test_sorted_and_deduplicated_last_wins():
    csv = "年月日,基準価額\n2024-01-05,101\n2024-01-04,100\n2024-01-05,102\n"
    p = parse_fund_csv(csv.encode())
    assert list(p.nav.index.strftime("%Y-%m-%d")) == ["2024-01-04", "2024-01-05"]
    assert p.nav.iloc[-1] == 102


def test_trailing_note_lines_ignored():
    csv = KYOKAI + "\n※ 基準価額は1万口あたり\n"
    assert len(parse_fund_csv(csv.encode("cp932")).nav) == 4


def test_unknown_columns_need_mapping():
    csv = "a,b,c\n2024/01/04,1,x\n2024/01/05,2,y\n"
    with pytest.raises(NeedMapping) as e:
        parse_fund_csv(csv.encode())
    assert e.value.columns == ["a", "b", "c"]
    assert e.value.preview[0] == ["2024/01/04", "1", "x"]


def test_mapping_used():
    csv = "a,b,c\n2024/01/04,1,x\n2024/01/05,2,y\n"
    p = parse_fund_csv(csv.encode(), {"date": "a", "price": "b", "distribution": None})
    assert list(p.nav.values) == [1, 2]


def test_no_valid_rows():
    with pytest.raises(ValueError):
        parse_fund_csv("年月日,基準価額\n".encode())


from datetime import date  # noqa: E402

from moshimo.data import DataUnavailable  # noqa: E402
from moshimo.funds import FundStore  # noqa: E402


@pytest.fixture
def fs(tmp_path):
    return FundStore(tmp_path / "funds.db")


def test_save_and_get_reinvest_adjusted(fs):
    info = fs.save("テスト投信", parse_fund_csv(KYOKAI.encode("cp932")), "kyokai.csv")
    assert info["id"] == "F1" and info["rows"] == 4 and info["distributions"] == 1
    df = fs.get("F1", date(2024, 1, 1), date(2024, 1, 31), reinvest=True)
    # 決算日 1/9: NAV_d=9600, D=500 → それより前は 9600/10100 倍
    assert df["close"].iloc[0] == pytest.approx(10000 * 9600 / 10100)
    assert df["close"].iloc[2] == 9600
    assert (df["open"] == df["close"]).all()


def test_get_raw_nav(fs):
    fs.save("テスト投信", parse_fund_csv(KYOKAI.encode("cp932")), "k.csv")
    assert fs.get("F1", date(2024, 1, 1), date(2024, 1, 31), reinvest=False)["close"].iloc[0] == 10000


def test_same_name_overwrites(fs):
    fs.save("A", parse_fund_csv(KYOKAI.encode("cp932")), "1.csv")
    info = fs.save("A", parse_fund_csv("年月日,基準価額\n2025/01/06,200\n2025/01/07,201\n".encode()), "2.csv", overwrite=True)
    assert info["id"] == "F1" and len(fs.list()) == 1
    df = fs.get("F1", date(2020, 1, 1), date(2030, 1, 1), reinvest=True)
    assert list(df["close"]) == [200, 201]


def test_delete_and_missing(fs):
    fs.save("A", parse_fund_csv(KYOKAI.encode("cp932")), "1.csv")
    fs.delete("F1")
    assert fs.list() == []
    with pytest.raises(DataUnavailable):
        fs.get("F1", date(2024, 1, 1), date(2024, 1, 31), reinvest=True)


# --- 最終レビュー指摘 ---

def test_reinvest_nav_column_not_taken_as_distribution():
    csv = "基準日,基準価額(円),分配金再投資基準価額(円),純資産総額,分配金(円)\n2024/01/04,10000,12000,5,0\n2024/01/05,10100,12100,5,0\n"
    p = parse_fund_csv(csv.encode())
    assert list(p.nav.values) == [10000, 10100]
    assert (p.distribution == 0).all()


def test_price_prefers_kijunkagaku_over_change_columns():
    csv = "日付,前日比,基準価額,騰落率\n2024/01/04,10,10000,0.1\n2024/01/05,100,10100,1.0\n"
    assert list(parse_fund_csv(csv.encode()).nav.values) == [10000, 10100]


def test_ambiguous_price_columns_need_mapping():
    csv = "日付,基準価額A,基準価額B\n2024/01/04,1,2\n2024/01/05,1,2\n"
    with pytest.raises(NeedMapping):
        parse_fund_csv(csv.encode())


def test_distribution_on_most_rows_is_suspicious():
    csv = "日付,基準価額,分配金\n2024/01/04,10000,12000\n2024/01/05,10100,12100\n2024/01/09,10200,12200\n"
    with pytest.raises(NeedMapping):
        parse_fund_csv(csv.encode())


def test_title_rows_above_table():
    csv = "ファンド名：テスト投信\n\n基準価額一覧\n日付,基準価額\n2024/01/04,10000\n2024/01/05,10100\n"
    assert list(parse_fund_csv(csv.encode()).nav.values) == [10000, 10100]


def test_title_rows_need_mapping_returns_real_header():
    csv = "ファンド名：テスト\n\na,b\n2024/01/04,1\n2024/01/05,2\n"
    with pytest.raises(NeedMapping) as e:
        parse_fund_csv(csv.encode())
    assert e.value.columns == ["a", "b"]


def test_excel_resaved_dates_with_time():
    csv = "日付,基準価額\n2024/01/04 0:00,10000\n2024/1/5 0:00,10100\n"
    assert len(parse_fund_csv(csv.encode()).nav) == 2


def test_same_name_requires_overwrite_flag(fs):
    from moshimo.funds import FundExists

    fs.save("A", parse_fund_csv(KYOKAI.encode("cp932")), "1.csv")
    with pytest.raises(FundExists):
        fs.save("A", parse_fund_csv(KYOKAI.encode("cp932")), "2.csv", overwrite=False)
