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
