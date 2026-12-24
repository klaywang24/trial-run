"""Offline checks for a price source that drops a finished session. Run: python -m tests.test_gaps
Case: on 2026-12-23 Yahoo had no 2026-12-22 row, the last recorded day, and the run crashed with KeyError."""
import csv, io, contextlib, pathlib, shutil, tempfile
import pandas as pd
from src import daily

T = pd.Timestamp
S = daily.nyse_sessions(T("2026-12-18"), T("2026-12-28"))


def frame(days):
    return pd.DataFrame({"SPY": 1.0}, index=pd.DatetimeIndex(days))


def test_christmas_and_weekend_are_not_gaps():
    assert T("2026-12-25") not in S and T("2026-12-19") not in S and T("2026-12-24") in S
    P = frame([T("2026-12-24"), T("2026-12-28")])
    assert daily.missing_sessions(P, T("2026-12-24"), T("2026-12-28"), S) == []


def test_last_recorded_day_dropped():
    P = frame([T("2026-12-21"), T("2026-12-23")])
    assert daily.missing_sessions(P, T("2026-12-22"), T("2026-12-23"), S) == ["2026-12-22"]


def test_unrecorded_day_dropped_is_not_skipped():
    P = frame([T("2026-12-22"), T("2026-12-24")])
    assert daily.missing_sessions(P, T("2026-12-22"), T("2026-12-24"), S) == ["2026-12-23"]


def run_main(drop=(), blank=()):
    """Run daily.main on a copy of the ledger with synthetic prices: last recorded day plus the next session."""
    tmp = pathlib.Path(tempfile.mkdtemp())
    shutil.copytree(daily.LEDGER, tmp / "ledger")
    names = ("LEDGER", "POS", "NAV", "TRD", "STATE", "PRE", "RANK", "PNL", "download", "et_today")
    old = {k: getattr(daily, k) for k in names}
    try:
        for k in names[:8]:
            setattr(daily, k, tmp / "ledger" / old[k].name if k != "LEDGER" else tmp / "ledger")
        prev = daily.last_date()
        nxt = [s for s in daily.nyse_sessions(prev, prev + pd.Timedelta(days=10)) if s > prev][0]
        days = daily.nyse_sessions(prev - pd.Timedelta(days=500), nxt)
        last = {r["ticker"]: float(r["close"]) for r in csv.DictReader(open(old["LEDGER"] / "last_close.csv"))}
        P = pd.DataFrame({t: last.get(t, 100.0) for t in daily.all_tickers()}, index=pd.DatetimeIndex(days))
        for t in {r["ticker"] for r in csv.DictReader(open(old["PRE"]))} - {"CASH"} - set(P.columns):
            P[t] = 100.0
        sel = {"prev": prev, "next": nxt}
        P = P.drop([sel[k] for k in drop])
        for k in blank:
            P.loc[sel[k], "KO"] = float("nan")
        daily.download = lambda *a, **k: P
        daily.et_today = lambda: (nxt + pd.Timedelta(days=1)).date().isoformat()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            daily.main()
        return daily.last_date() == nxt, buf.getvalue()
    finally:
        for k, v in old.items():
            setattr(daily, k, v)
        shutil.rmtree(tmp)


def test_normal_day_is_recorded():
    ok, out = run_main(); assert ok, out


def test_dropped_previous_row_waits_without_crashing():
    ok, out = run_main(drop=["prev"]); assert not ok and "dropped" in out, out


def test_blank_previous_close_waits():
    ok, out = run_main(blank=["prev"]); assert not ok and "missing" in out, out


def test_blank_close_today_waits():
    ok, out = run_main(blank=["next"]); assert not ok and "missing closes" in out, out


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f(); print("ok", k)
