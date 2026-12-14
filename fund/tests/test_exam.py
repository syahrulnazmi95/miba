import pandas as pd

from fund.bot import exam


def test_windows_cover_2022_and_never_overlap():
    w = list(exam.windows(pd.Timestamp("2026-12-13", tz="UTC")))
    for (lo, s, e), (_, s2, _) in zip(w, w[1:]):
        assert lo < s < e == s2                          # train before test, test windows back to back
        assert lo == s - pd.DateOffset(years=2)          # tuning only sees the 2 years before
    assert any(s.year == 2022 for _, s, _ in w)
    assert (w[-1][2] - w[0][1]).days / 365.25 >= 5


def test_stitch_chains_returns():
    a = pd.Series([200.0, 220.0])                        # +10%
    b = pd.Series([200.0, 180.0])                        # -10% (fresh $200 window)
    assert exam.stitch([a, b]).iloc[-1] == 200 * 1.1 * 0.9
