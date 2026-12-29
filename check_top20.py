"""
연도별 시가총액 상위 20 표(data/top20_market_cap.csv)를 yfinance 로 검증

  pip install -U yfinance pandas
  python check_top20.py

1. 가격: 표의 종목에 연말 가격이 있는지 확인 → data/check_prices.csv
2. 주식 수: 시가총액 ÷ 연말 주가로 주식 수를 역산해 해마다 이어지는지 확인 (1998년부터 전 기간)
   → data/check_shares.csv. 갑자기 변하면 합병·대규모 발행이거나 표의 오류
3. 시가총액: 2016년 말 이후를 Yahoo 시가총액과 비교 → data/check_market_cap.csv
   (Yahoo 가 과거 값을 주지 않으면 이유를 출력하고 건너뜀)

year 는 연말 기준. 2024 행 = 2024년 마지막 거래일 순위 = 2025년 초에 쓰는 순위.
"""
import os
import time

import pandas as pd
import yfinance as yf

TABLE = "data/top20_market_cap.csv"
FIRST_CAP_YEAR = 2016
TOLERANCE_PCT = 5.0          # 표와 Yahoo 차이가 이보다 크면 표시
SHARE_JUMP_PCT = 15.0        # 역산한 주식 수가 1년에 이보다 크게 변하면 표시


def year_end_caps(ticker, years):
    """{연도: 시가총액(십억 달러)}. 연말(12/25~1/5)에 가장 가까운 값을 사용. 월별 값이 없으면 분기 값"""
    caps = {}
    for freq in ("monthly", "quarterly"):
        try:
            df = yf.Ticker(ticker).get_valuation_measures(freq=freq, periods=None)
        except AttributeError:
            raise SystemExit("yfinance 가 오래된 버전입니다: pip install -U yfinance")
        except Exception as e:
            print(f"  {ticker} {freq}: {type(e).__name__} {e}")
            continue
        if "Market Cap" not in df.index:
            continue
        row = df.loc["Market Cap"].drop("Current", errors="ignore")
        row = pd.to_numeric(row, errors="coerce")
        row.index = pd.to_datetime(row.index, format="%m/%d/%Y")
        row = row.dropna()
        for y in years:
            if y in caps:
                continue
            near = row[(row.index >= f"{y}-12-25") & (row.index <= f"{y + 1}-01-05")]
            if len(near):
                gap = abs(near.index - pd.Timestamp(f"{y}-12-31"))
                caps[y] = near.iloc[gap.argmin()] / 1e9
    return caps


def caps_available():
    """AAPL 로 먼저 시험. 과거 시가총액이 없으면 원인을 볼 수 있게 받은 내용을 출력"""
    ok = False
    for freq in ("monthly", "quarterly", "yearly"):
        try:
            df = yf.Ticker("AAPL").get_valuation_measures(freq=freq, periods=None)
        except Exception as e:
            print(f"  AAPL {freq}: {type(e).__name__} {e}")
            continue
        dates = [c for c in df.columns if c != "Current"]
        n = int(df.loc["Market Cap", dates].notna().sum()) if "Market Cap" in df.index and dates else 0
        print(f"  AAPL {freq}: 표 크기 {df.shape}, 과거 시가총액 {n}개"
              + (f" ({dates[-1]} ~ {dates[0]})" if dates else ""))
        ok = ok or (n > 0 and freq != "yearly")
    return ok


def check_caps(table):
    print(f"\n[Yahoo 시가총액] yfinance {yf.__version__}")
    if not caps_available():
        print("  → Yahoo 가 과거 시가총액을 주지 않아 이 비교는 건너뜀")
        return
    years = [y for y in sorted(table["year"].unique()) if y >= FIRST_CAP_YEAR]
    recent = table[table["year"].isin(years)]
    tickers = sorted(recent["ticker"].unique())
    print(f"  {len(tickers)}종목, {years[0]}~{years[-1]}년 말")
    rows = []
    for t in tickers:
        caps = year_end_caps(t, years)
        rows += [{"year": y, "ticker": t, "yahoo_bn": caps.get(y)} for y in years]
        time.sleep(0.3)
    out = pd.DataFrame(rows).merge(recent[["year", "ticker", "rank", "market_cap_bn"]], how="left", on=["year", "ticker"])
    out["yahoo_bn"] = pd.to_numeric(out["yahoo_bn"])
    out["diff_pct"] = (out["yahoo_bn"] / out["market_cap_bn"] - 1) * 100
    cut = recent[recent["rank"] == 20].set_index("year")["market_cap_bn"]

    def note(r):
        if pd.isna(r["rank"]):
            return "표에 없지만 20위보다 큼" if r["yahoo_bn"] > cut[r["year"]] * (1 + TOLERANCE_PCT / 100) else ""
        if pd.isna(r["yahoo_bn"]):
            return "Yahoo 값 없음"
        return f"차이 {TOLERANCE_PCT:.0f}% 초과" if abs(r["diff_pct"]) > TOLERANCE_PCT else ""

    out["note"] = out.apply(note, axis=1)
    out = out[out["rank"].notna() | (out["note"] != "")].sort_values(["year", "rank"])
    out.round(2).to_csv("data/check_market_cap.csv", index=False, encoding="utf-8-sig")

    inside = out[out["rank"].notna()]
    print(inside.groupby("year").agg(비교된종목=("yahoo_bn", "count"),
                                     차이중앙값=("diff_pct", lambda s: s.abs().median()),
                                     최대차이=("diff_pct", lambda s: s.abs().max())).round(1).to_string())
    bad = out[out["note"] != ""]
    print(f"확인이 필요한 항목 {len(bad)}개")
    if len(bad):
        print(bad[["year", "rank", "ticker", "market_cap_bn", "yahoo_bn", "diff_pct", "note"]].round(1).to_string(index=False))
    print("('표에 없지만 20위보다 큼'은 당시 S&P 500 에 없던 종목일 수 있음. 표에 한 번이라도 나온 종목만 검사)")


def check_prices(table):
    live = table[table["delisted"] == 0]
    tickers = sorted(live["ticker"].unique())
    print(f"[가격] {len(tickers)}종목")
    px = yf.download(tickers, start=f"{table['year'].min()}-12-01", auto_adjust=False, progress=False)["Close"]
    px = px.reindex(columns=tickers)
    for t in [t for t in tickers if px[t].dropna().empty]:       # 묶음 다운로드에서 실패한 종목은 한 번 더
        again = yf.Ticker(t).history(start=f"{table['year'].min()}-12-01", auto_adjust=False)
        if len(again):
            s = again["Close"]
            s.index = s.index.tz_localize(None).normalize()
            px = px.reindex(px.index.union(s.index))
            px[t] = s
    rows = []
    for r in table.itertuples():
        if r.delisted:
            status = "상장폐지: 가격 없음"
        else:
            s = px[r.ticker].dropna()
            has = len(s[(s.index >= f"{r.year}-12-20") & (s.index <= f"{r.year}-12-31")]) > 0
            status = "" if has else ("가격 전혀 없음" if s.empty else f"그해 연말 가격 없음 (시작 {s.index[0].date()})")
        rows.append({"year": r.year, "rank": r.rank, "ticker": r.ticker, "note": status})
    out = pd.DataFrame(rows)
    out.to_csv("data/check_prices.csv", index=False, encoding="utf-8-sig")
    bad = out[out["note"] != ""]
    print(f"가격이 없는 항목 {len(bad)}개 / 전체 {len(out)}개")
    print(bad.to_string(index=False) if len(bad) else "모두 정상")
    return px


def check_shares(table, px):
    """분할만 반영된 주가(auto_adjust=False)로 나누므로 액면분할은 변화로 잡히지 않음"""
    rows = []
    for t, g in table[table["delisted"] == 0].sort_values("year").groupby("ticker"):
        s, prev = px[t].dropna(), None
        for r in g.itertuples():
            near = s[(s.index >= f"{r.year}-12-20") & (s.index <= f"{r.year}-12-31")]
            if near.empty:
                continue
            shares = r.market_cap_bn / near.iloc[-1]
            row = {"ticker": t, "year": r.year, "rank": r.rank, "market_cap_bn": r.market_cap_bn,
                   "close": near.iloc[-1], "shares_bn": shares}
            if prev:
                gap = r.year - prev[0]
                row.update(prev_year=prev[0], change_pct=(shares / prev[1] - 1) * 100,
                           per_year_pct=((shares / prev[1]) ** (1 / gap) - 1) * 100)
            rows.append(row)
            prev = (r.year, shares)
    out = pd.DataFrame(rows)
    out.round(3).to_csv("data/check_shares.csv", index=False, encoding="utf-8-sig")
    done = out["per_year_pct"].dropna()
    bad = out[out["per_year_pct"].abs() > SHARE_JUMP_PCT]
    print(f"\n[주식 수 역산] 비교 {len(done)}건, 연간 변화 절댓값의 중앙값 {done.abs().median():.1f}%")
    print(f"연 {SHARE_JUMP_PCT:.0f}% 넘게 변한 항목 {len(bad)}건 (합병·증자인지 표 오류인지 확인할 것)")
    if len(bad):
        bad = bad.astype({"prev_year": int}).sort_values(["year", "rank"])
        print(bad[["year", "prev_year", "rank", "ticker", "market_cap_bn", "close", "shares_bn", "change_pct"]]
              .round(2).to_string(index=False))


def main():
    if not os.path.exists(TABLE):
        raise SystemExit(f"{TABLE} 이 없습니다. README 의 '데이터 준비'를 보세요.")
    table = pd.read_csv(TABLE)
    n = table.groupby("year").size()
    if not (n == 20).all():
        raise SystemExit(f"20종목이 아닌 연도: {n[n != 20].to_dict()}")
    px = check_prices(table)
    check_shares(table, px)
    check_caps(table)
    print("\n결과 파일: data/check_*.csv")


if __name__ == "__main__":
    main()
