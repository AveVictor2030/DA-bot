from reelscan.formatters import format_number, format_pct, format_vs_median


def test_format_pct_one_decimal():
    assert format_pct(0.099) == "9.9%"
    assert format_pct(0.478) == "47.8%"
    assert format_pct(1.0) == "100%"


def test_format_vs_median_multiple_when_large():
    # views/median - 1 = 358 → 359×
    assert format_vs_median(358.0) == "359×"
    assert format_vs_median(8.0) == "+800%"
    assert format_vs_median(0.5) == "+50%"
    assert format_vs_median(-0.25) == "-25%"


def test_format_number_whole_above_100():
    assert format_number(120.4) == "120"
    assert format_number(3.33) == "3.3"
