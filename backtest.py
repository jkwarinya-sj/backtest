"""
시가총액 상위 종목 백테스트: case 를 하나씩 추가하며 같은 조건으로 비교

  python backtest.py            # 모든 case 실행
  python backtest.py case1      # 하나만 실행
  python backtest.py --refresh  # 가격을 새로 받아 실행

공통 조건
- 순위: 전년도 마지막 거래일 순위(data/top20_market_cap.csv)를 그해에 사용 → 미래 정보를 쓰지 않음
- 적립: 매주 첫 거래일 종가에 WEEKLY 달러를 그때 보유 종목에 비중대로 나눠 매수
- 교체: 매년 첫 거래일 종가에 전부 팔고 그해 종목을 비중대로 다시 매수
- 가격: yfinance 수정주가 (배당 재투자, 분할 반영). 매매 비용과 세금은 반영하지 않음
- 비교: 같은 날 같은 금액을 SPY 에 적립
- 상장폐지로 가격이 없는 종목은 두 가지로 계산해 범위로 봄
    제외    : 그 종목을 빼고 나머지로 비중을 맞춤 (낙관적)
    전액손실: 그 종목에 넣은 돈을 사자마자 전부 잃음 (비관적)

지표
- 연수익률(IRR) : 돈을 넣은 시점까지 따진 내 돈 기준 수익률. 적립식의 대표 지표
- 시간가중(TWR) : 적립 영향을 뺀 운용 수익률. 처음에 한 번에 넣었을 때의 수익률과 같은 뜻
- 최대 낙폭     : 적립금을 뺀 일별 수익률로 계산 (새 돈이 들어와 낙폭이 가려지는 것을 막음)

결과: results/summary.csv, results/<case>_yearly.csv, results/<case>_equity.csv
"""
import os
import sys

import numpy as np
import pandas as pd

TABLE = "data/top20_market_cap.csv"
PRICES = "data/prices.pkl"
WEEKLY = 50.0                                    # 매주 적립 금액 (달러)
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
def deposits(days):
    """날짜별 적립 금액. 시작일과 매주 첫 거래일에 WEEKLY"""
    iso = days.isocalendar()
    week = (iso["year"] * 100 + iso["week"]).to_numpy()
    first = np.concatenate([[True], week[1:] != week[:-1]])
    return pd.Series(np.where(first, WEEKLY, 0.0), index=days)


def run(case, table, px, first, last, mode):
    """하루 단위 평가금액(적립 후)과 연도별 종목 기록을 돌려줌"""
    px = px[(px.index.year >= first) & (px.index.year <= last)]
    flow = deposits(px.index)
    value, rows, carry = [], [], 0.0                 # carry: 교체일에 옛 종목을 판 돈
    for y in range(first, last + 1):
        m = table[(table["year"] == y - 1) & (table["rank"] <= case["top_n"])]
        if len(m) != case["top_n"]:
            raise SystemExit(f"{y - 1}년 말 순위가 {len(m)}개뿐입니다")
        gone = m.loc[m["delisted"] == 1, "ticker"].tolist()
        if mode == "제외":
            m = m[m["delisted"] == 0]
        w = case["weight"](m)
        live = [t for t in w.index if t not in gone]
        days = px.index[px.index.year == y]
        p = px.loc[days, live]
        if p.iloc[0].isna().any():
            raise SystemExit(f"{days[0].date()} 가격 없음: {p.columns[p.iloc[0].isna()].tolist()}")
        money = flow[days].copy()
        money.iloc[0] += carry
        shares = (1 / p).mul(money, axis=0).mul(w[live], axis=1).cumsum()
        value.append((shares * p).sum(axis=1))
        rows.append({"year": y, "종목수": len(live), "상장폐지": ",".join(gone)})
        after = px.index[px.index > days[-1]]
        if len(after):                               # 다음 해 첫 거래일 종가에 전부 매도
            carry = float((shares.iloc[-1] * px.loc[after[0], live]).sum())
    return pd.concat(value), flow, pd.DataFrame(rows).set_index("year")


def spy_run(px, first, last):
    s = px.loc[(px.index.year >= first) & (px.index.year <= last), "SPY"]
    flow = deposits(s.index)
    return (flow / s).cumsum() * s, flow


def growth_index(value, flow):
    """적립 영향을 뺀 누적 수익 지수 (시작 = 1). 적립은 종가에 하므로 그날 수익에는 영향이 없음"""
    prev = value.shift(1)
    g = (value - flow) / prev
    g.iloc[0] = value.iloc[0] / flow.iloc[0]
    return g.cumprod()


def irr(value, flow):
    """매주 넣은 돈이 연 몇 % 로 불어나야 최종 금액이 되는지"""
    yrs = ((value.index[-1] - value.index).days / 365.25).to_numpy()
    f, lo, hi = flow.to_numpy(), -0.99, 5.0
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if (f * (1 + mid) ** yrs).sum() < value.iloc[-1] else (lo, mid)
    return mid * 100


def stats(value, flow):
    idx = growth_index(value, flow)
    years = (idx.index[-1] - idx.index[0]).days / 365.25
    a = np.concatenate([[1.0], idx.to_numpy()])
    dd = a / np.maximum.accumulate(a) - 1
    i = int(dd.argmin())
    return dict(invested=flow.sum(), final=value.iloc[-1], irr=irr(value, flow), twr=(a[-1] ** (1 / years) - 1) * 100,
                mdd=dd.min() * 100, mdd_date=str(idx.index[max(i - 1, 0)].date()))


def by_year(value, flow):
    """달력 연도별 수익률 (전년 마지막 거래일 ~ 그해 마지막 거래일, 적립 영향 제외)"""
    e = growth_index(value, flow)
    e = e.groupby(e.index.year).last()
    return (e / e.shift(1).fillna(1.0) - 1) * 100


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
        print(f"\n===== {name}: " + " / ".join(f"{k} {v}" for k, v in info.items())
              + f" / 매주 ${WEEKLY:.0f} 적립, 비용·세금 없음 =====")
        for first, last in PERIODS:
            sv, sf = spy_run(px, first, last)
            s = stats(sv, sf)
            for mode in DELISTED_MODES:
                v, f, info_y = run(case, table, px, first, last, mode)
                r = stats(v, f)
                summary.append({"case": name, **info, "기간": f"{first}~{last}", "상장폐지": mode,
                                "연수익률%": r["irr"], "최대낙폭%": r["mdd"], "낙폭저점": r["mdd_date"], "시간가중%": r["twr"],
                                "투입": r["invested"], "최종": r["final"],
                                "SPY연수익률%": s["irr"], "SPY최대낙폭%": s["mdd"], "SPY시간가중%": s["twr"],
                                "SPY최종": s["final"], "SPY대비배수": r["final"] / s["final"]})
                if (first, last) == PERIODS[0]:
                    if mode == DELISTED_MODES[0]:
                        out = info_y.copy()
                        curve = pd.DataFrame({"누적투입": sf.cumsum(), "SPY": sv})
                        out["SPY%"] = by_year(sv, sf)
                    out[f"수익률%({mode})"] = by_year(v, f)
                    out[f"연말평가({mode})"] = v.groupby(v.index.year).last()
                    curve[mode] = v
        out["연말SPY평가"] = curve["SPY"].groupby(curve.index.year).last()
        mine = pd.DataFrame([r for r in summary if r["case"] == name])
        print(mine[["기간", "상장폐지", "연수익률%", "최대낙폭%", "낙폭저점", "시간가중%", "투입", "최종"]].round(1).to_string(index=False))
        spy = mine[["기간", "SPY연수익률%", "SPY최대낙폭%", "SPY시간가중%", "SPY최종"]].drop_duplicates("기간")
        print("\n[같은 돈을 SPY 에 적립]\n" + spy.round(1).to_string(index=False))
        print("\n[SPY 대비 최종 금액]  " + ", ".join(f"{a} {b} {c:.2f}배" for a, b, c in
              zip(mine["기간"], mine["상장폐지"], mine["SPY대비배수"])))
        print(f"\n[연도별]\n{out.round(1).to_string()}")
        out.round(2).to_csv(f"results/{name}_yearly.csv", encoding="utf-8-sig")
        curve.round(2).to_csv(f"results/{name}_equity.csv", encoding="utf-8-sig")

    new = pd.DataFrame(summary).round(2)
    path = "results/summary.csv"
    if os.path.exists(path):                       # 하나만 실행해도 다른 case 의 결과는 남김
        old = pd.read_csv(path)
        if list(old.columns) == list(new.columns):  # 계산 조건이 바뀐 옛 결과와는 섞지 않음
            new = pd.concat([old[~old["case"].isin(names)], new]).sort_values("case", kind="stable")
    new.to_csv(path, index=False, encoding="utf-8-sig")
    print("\n저장: results/")


if __name__ == "__main__":
    main()
