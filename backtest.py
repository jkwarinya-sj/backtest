"""
시가총액 상위 종목 백테스트: case 를 하나씩 추가하며 같은 조건으로 비교

  python backtest.py            # 모든 case 실행
  python backtest.py case1      # 하나만 실행
  python backtest.py --refresh  # 가격을 새로 받아 실행

공통 조건
- 순위: 전년도 마지막 거래일 순위(data/top20_market_cap.csv)를 그해에 사용 → 미래 정보를 쓰지 않음
- 매매: 매년 첫 거래일 종가. 처음에 한 번에 투자하고 추가 납입 없음
- 가격: yfinance 수정주가 (배당 재투자, 분할 반영). 세금은 반영하지 않음
- 비용: 살 때와 팔 때 각각 COST (SPY 는 처음 살 때만)
- 상장폐지로 가격이 없는 종목은 두 가지로 계산해 범위로 봄
    제외    : 그 종목을 빼고 나머지로 비중을 맞춤 (낙관적)
    전액손실: 그 종목에 넣은 돈을 사자마자 전부 잃음 (비관적)
- 최대 낙폭: 일별 종가 기준

결과: results/summary.csv, results/<case>_yearly.csv, results/<case>_equity.csv
"""
import os
import sys

import numpy as np
import pandas as pd

TABLE = "data/top20_market_cap.csv"
PRICES = "data/prices.pkl"
COST = 0.0015                                    # 편도 0.15%
PERIODS = [(1999, 2025), (2000, 2010), (2011, 2025)]
DELISTED_MODES = ["제외", "전액손실"]


# ---------------------------------------------------------------- 비중
def equal_weight(members):
    return pd.Series(1 / len(members), index=members["ticker"])


# ---------------------------------------------------------------- case 정의
CASES = {
    "case1": dict(범위="top20", 매수조건="매년 모두 교체", 매도조건="매년 모두 교체", 비중="동일 비중",
                  top_n=20, weight=equal_weight),
}


# ---------------------------------------------------------------- 데이터
def load_prices(table, refresh=False):
    import yfinance as yf
    tickers = sorted(table.loc[table["delisted"] == 0, "ticker"].unique()) + ["SPY"]
    start = f"{table['year'].min()}-12-01"
    px = None
    if os.path.exists(PRICES) and not refresh:
        px = pd.read_pickle(PRICES).reindex(columns=tickers)
        print(f"가격 캐시 사용: {PRICES} (~{px.index[-1].date()})")
    if px is None:
        print(f"가격 다운로드: {len(tickers)}종목")
        px = yf.download(tickers, start=start, auto_adjust=True, progress=False)["Close"].reindex(columns=tickers)
    for t in [t for t in tickers if px[t].dropna().empty]:        # 실패한 종목은 한 번 더
        s = yf.Ticker(t).history(start=start, auto_adjust=True)
        if len(s):
            s = s["Close"]
            s.index = s.index.tz_localize(None).normalize()
            px = px.reindex(px.index.union(s.index))
            px[t] = s
    empty = [t for t in tickers if px[t].dropna().empty]
    if empty:
        raise SystemExit(f"가격을 받지 못한 종목: {empty}. 잠시 뒤 다시 실행하세요.")
    px.to_pickle(PRICES)
    return px[px["SPY"].notna()].ffill()


# ---------------------------------------------------------------- 계산
def run(case, table, px, first, last, mode):
    """매년 첫 거래일 종가에 전부 팔고 그해 순위대로 다시 매수. 하루 단위 평가금액(시작 = 1)과 연도별 기록을 돌려줌"""
    days = px.index
    starts = {y: days[days.year == y][0] for y in range(first, last + 1)}
    end = days[days.year == last][-1]
    cash, equity, rows = 1.0, {}, []
    for y in range(first, last + 1):
        buy = starts[y]
        sell = starts.get(y + 1, end)
        m = table[(table["year"] == y - 1) & (table["rank"] <= case["top_n"])]
        if len(m) != case["top_n"]:
            raise SystemExit(f"{y - 1}년 말 순위가 {len(m)}개뿐입니다")
        gone = m.loc[m["delisted"] == 1, "ticker"].tolist()
        if mode == "제외":
            m = m[m["delisted"] == 0]
        w = case["weight"](m)
        live = [t for t in w.index if t not in gone]
        p0 = px.loc[buy, live]
        if p0.isna().any():
            raise SystemExit(f"{buy.date()} 가격 없음: {p0.index[p0.isna()].tolist()}")
        path = (px.loc[buy:sell, live] / p0).mul(w[live], axis=1).sum(axis=1) * cash * (1 - COST)
        begin = cash
        cash = path.iloc[-1] * (1 - COST) if y < last else path.iloc[-1]
        equity.update(path.iloc[:-1] if y < last else path)       # 교체일은 새 종목을 산 뒤의 값으로 기록
        rows.append({"year": y, "종목수": len(live), "상장폐지": ",".join(gone), "수익률%": (cash / begin - 1) * 100})
    return pd.Series(equity).sort_index(), pd.DataFrame(rows).set_index("year")


def stats(eq):
    """시작 금액 1 기준. 첫날 매수 비용도 포함"""
    years = (eq.index[-1] - eq.index[0]).days / 365.25
    a = np.concatenate([[1.0], eq.to_numpy()])
    dd = a / np.maximum.accumulate(a) - 1
    i = int(dd.argmin())
    return dict(cagr=(a[-1] ** (1 / years) - 1) * 100, mdd=dd.min() * 100, mdd_date=eq.index[max(i - 1, 0)].date(),
                multiple=a[-1])


def spy_equity(px, first, last):
    s = px.loc[(px.index.year >= first) & (px.index.year <= last), "SPY"]
    return s / s.iloc[0] * (1 - COST)


def main():
    args = sys.argv[1:]
    names = [a for a in args if not a.startswith("-")] or list(CASES)
    unknown = [n for n in names if n not in CASES]
    if unknown:
        raise SystemExit(f"없는 case: {unknown}. 가능한 값: {list(CASES)}")
    if not os.path.exists(TABLE):
        raise SystemExit(f"{TABLE} 이 없습니다. README 의 '데이터 준비'를 보세요.")
    table = pd.read_csv(TABLE)
    px = load_prices(table, "--refresh" in args)
    os.makedirs("results", exist_ok=True)

    summary = []
    for name in names:
        case = CASES[name]
        info = {k: case[k] for k in ("범위", "매수조건", "매도조건", "비중")}
        print(f"\n===== {name}: " + " / ".join(f"{k} {v}" for k, v in info.items()) + " =====")
        for first, last in PERIODS:
            s = stats(spy_equity(px, first, last))
            for mode in DELISTED_MODES:
                eq, yearly = run(case, table, px, first, last, mode)
                r = stats(eq)
                summary.append({"case": name, **info, "기간": f"{first}~{last}", "상장폐지": mode,
                                "연수익률%": r["cagr"], "최대낙폭%": r["mdd"], "낙폭저점": r["mdd_date"], "배수": r["multiple"],
                                "SPY연수익률%": s["cagr"], "SPY최대낙폭%": s["mdd"], "SPY배수": s["multiple"]})
                if (first, last) == PERIODS[0]:
                    spy = spy_equity(px, first, last)
                    if mode == DELISTED_MODES[0]:
                        out, curve = yearly[["종목수", "상장폐지"]].copy(), pd.DataFrame({"SPY": spy})
                    out[f"수익률%({mode})"] = yearly["수익률%"]
                    curve[mode] = eq
                    # SPY 도 같은 날짜(첫 거래일 ~ 다음 해 첫 거래일)로 비교
                    ds = [spy.index[spy.index.year == y][0] for y in out.index] + [spy.index[-1]]
                    out["SPY%"] = [(spy[b] / spy[a] - 1) * 100 for a, b in zip(ds, ds[1:])]
        cols = ["기간", "상장폐지", "연수익률%", "최대낙폭%", "낙폭저점", "배수", "SPY연수익률%", "SPY최대낙폭%", "SPY배수"]
        print(pd.DataFrame([r for r in summary if r["case"] == name])[cols].round(1).to_string(index=False))
        print(f"\n[연도별 수익률, 그해 첫 거래일 ~ 다음 해 첫 거래일]\n{out.round(1).to_string()}")
        out.round(2).to_csv(f"results/{name}_yearly.csv", encoding="utf-8-sig")
        curve.round(5).to_csv(f"results/{name}_equity.csv", encoding="utf-8-sig")

    new = pd.DataFrame(summary).round(2)
    path = "results/summary.csv"
    if os.path.exists(path):                       # 하나만 실행해도 다른 case 의 결과는 남김
        old = pd.read_csv(path)
        new = pd.concat([old[~old["case"].isin(names)], new.astype({"낙폭저점": str})])
        new = new.sort_values("case", kind="stable")
    new.to_csv(path, index=False, encoding="utf-8-sig")
    print("\n저장: results/")


if __name__ == "__main__":
    main()
