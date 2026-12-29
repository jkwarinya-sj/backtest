"""
미국 시가총액 상위 종목 백테스트

  python backtest.py            # 모든 case 실행
  python backtest.py case1      # 하나만 실행
  python backtest.py --refresh  # 가격을 새로 받아 실행

규칙을 범위 / 편입 / 매수 / 매도 로 나누고, case 는 그 조합으로 정의한다. 규칙 설명은 아래 RULES 참고.

공통
- 매년 마지막 거래일 시가총액으로 순위를 정하고, 다음 해 말에 다시 정할 때까지 그대로 사용 (미래 정보 없음)
- 매매는 종가. 소수점 매수 가능. 비용·세금 없음
- 가격은 yfinance 수정주가 (분할 반영, 배당은 같은 종목에 재투자)
- 비교: 같은 날 같은 금액을 SPY 에 적립
- 가격을 구할 수 없는 상장폐지 종목(DELISTED): 폐지일 전까지는 산 금액 그대로 평가하고, 폐지일에 0원 처리
  '폐지 종목 제외'는 이 종목들을 처음부터 편입하지 않은 참고 결과

지표
- 수익률(IRR)   : 돈을 넣은 시점까지 따진 내 돈 기준 연수익률
- 시간가중(TWR) : 적립 영향을 뺀 연수익률
- 최대 낙폭     : 적립금을 뺀 일별 수익률로 계산 (새 돈이 들어와 낙폭이 가려지는 것을 막음)
"""
import os
import sys

import numpy as np
import pandas as pd

TABLE = "data/top20_market_cap.csv"
PRICES = "data/prices.pkl"
WEEKLY = 50.0                                    # 매주 적립 금액 (달러)
FMT = "{:.2f}".format                            # 화면 출력은 반올림해 소수점 둘째 자리까지
PERIODS = [(1999, 2025), (2000, 2010), (2011, 2025)]

# 거래소에서 사라진 날 (이날부터 0원). 월드컴 외에는 인수·합병이라 실제 주주는 현금이나 주식을 받았음
DELISTED = {
    "WCOM": "2002-07-30",     # 파산, 나스닥 상장폐지
    "RDS": "2005-07-20",      # 로열더치셸로 통합
    "T_OLD": "2005-11-18",    # SBC 가 인수 (현 AT&T)
    "LU": "2006-11-30",       # 알카텔과 합병
    "DELL": "2013-10-29",     # 비상장 전환
    "TYC": "2016-09-02",      # 존슨컨트롤스와 합병
    "EMC": "2016-09-07",      # 델이 인수
    "AOL": "2018-06-14",      # AOL 타임워너 → 타임워너, AT&T 가 인수
}

RULES = {
    "범위": {"A": "Top 20", "B": "Top 15"},
    "편입": {"A": "매년 첫 거래일에 순위가 범위 안인 종목을 계좌에 추가 (이미 있는 종목은 유지)"},
    "매수": {"A": "매주 첫 거래일에 50달러를 계좌의 모든 종목에 균등 매수",
           "B": "매주 첫 거래일에 50달러를 계좌에서 평가금액이 가장 낮은 5종목에 균등 매수 (같으면 시총 순위가 높은 종목부터)",
           "C": "매주 첫 거래일에 50달러를 올해 순위가 범위 안인 종목에만 균등 매수 (밀려난 종목은 추가 매수 없이 보유)",
           "D": "매주 첫 거래일에 50달러를 올해 순위가 범위 안인 종목 중 평가금액이 가장 낮은 5종목에 균등 매수 (같으면 시총 순위가 높은 종목부터)"},
    "매도": {"A": "매도 없음 (상장폐지 시 폐지일에 전액 손실 처리하고 계좌에서 제거)"},
}
TOP_N = {"A": 20, "B": 15}

CASES = {
    "case1": {"범위": "A", "편입": "A", "매수": "A", "매도": "A"},
    "case2": {"범위": "A", "편입": "A", "매수": "B", "매도": "A"},
    "case3": {"범위": "A", "편입": "A", "매수": "C", "매도": "A"},
    "case4": {"범위": "A", "편입": "A", "매수": "D", "매도": "A"},
}


# ---------------------------------------------------------------- 규칙
def enter_a(account, ranked):
    """편입 A"""
    return account | ranked


# 매수 규칙은 {종목 번호: 금액} 을 돌려줌. worth: 그날 종가로 계산한 종목별 평가금액, rank: 올해 시총 순위(범위 밖은 999)
def buy_a(account, money, worth, rank):
    return {j: money / len(account) for j in account}


def buy_b(account, money, worth, rank, n=5):
    low = sorted(account, key=lambda j: (worth[j], rank.get(j, 999), j))[:n]
    return {j: money / len(low) for j in low}


ENTER = {"A": enter_a}
def buy_c(account, money, worth, rank):
    now = [j for j in rank if j in account]
    return {j: money / len(now) for j in now}


def buy_d(account, money, worth, rank):
    return buy_b([j for j in rank if j in account], money, worth, rank)


BUY = {"A": buy_a, "B": buy_b, "C": buy_c, "D": buy_d}
# 매도 A 는 상장폐지 처리뿐이라 run() 안에서 공통으로 처리


# ---------------------------------------------------------------- 데이터
def load_prices(table, refresh=False):
    import yfinance as yf
    tickers = sorted(set(table["ticker"]) - set(DELISTED)) + ["SPY"]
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


# ---------------------------------------------------------------- 시뮬레이션
def deposits(days):
    """날짜별 적립 금액. 시뮬레이션 첫날과 매주 첫 거래일에 WEEKLY"""
    iso = days.isocalendar()
    week = (iso["year"] * 100 + iso["week"]).to_numpy()
    first = np.concatenate([[True], week[1:] != week[:-1]])
    return pd.Series(np.where(first, WEEKLY, 0.0), index=days)


def run(case, table, px, first, last, skip_delisted=False):
    """하루씩 진행. 돌려주는 값: 평가금액(적립 후), 적립금, 연말 기록, 종목별 최종 상태"""
    px = px[(px.index.year >= first) & (px.index.year <= last)]
    days = px.index
    flow = deposits(days)
    names = [t for t in px.columns if t != "SPY"] + ([] if skip_delisted else list(DELISTED))
    col = {t: j for j, t in enumerate(names)}
    P = px.reindex(columns=names).to_numpy(copy=True)
    dead_from = {}
    for t, d in DELISTED.items():
        if t in col:
            P[:, col[t]] = 1.0                       # 가격을 1로 두면 산 금액 그대로 평가됨
            dead_from[col[t]] = np.datetime64(d)
    top = table[table["rank"] <= TOP_N[case["범위"]]]
    ranked = {y: {col[t]: k for t, k in top.loc[top["year"] == y - 1, ["ticker", "rank"]].itertuples(index=False)
                  if t in col} for y in range(first, last + 1)}                          # {연도: {종목 번호: 순위}}
    units, paid = np.zeros(len(names)), np.zeros(len(names))
    account, value, rows = set(), np.zeros(len(days)), []
    F, years, stamps = flow.to_numpy(), days.year.to_numpy(), days.to_numpy()
    for i in range(len(days)):
        for j in [j for j in account if j in dead_from and stamps[i] >= dead_from[j]]:   # 매도: 상장폐지
            units[j] = 0.0
            account.remove(j)
        if i == 0 or years[i] != years[i - 1]:                                           # 편입
            new = {j for j in ranked[years[i]] if not (j in dead_from and stamps[i] >= dead_from[j])}
            account = ENTER[case["편입"]](account, new)
        if F[i] > 0:                                                                     # 매수
            for j, money in BUY[case["매수"]](account, F[i], units * P[i], ranked[years[i]]).items():
                if not P[i, j] > 0:
                    raise SystemExit(f"{days[i].date()} {names[j]} 가격 없음")
                units[j] += money / P[i, j]
                paid[j] += money
        held = np.flatnonzero(units)
        worth = units[held] * P[i, held]
        value[i] = worth.sum()
        if i == len(days) - 1 or years[i + 1] != years[i]:
            k = int(worth.argmax())
            rows.append({"year": years[i], "계좌종목수": len(account), "최대종목": names[held[k]],
                         "최대비중%": worth[k] / value[i] * 100, "상위5비중%": np.sort(worth)[-5:].sum() / value[i] * 100})
    last_px = np.where(units > 0, P[-1], 0.0)
    hold = pd.DataFrame({"종목": names, "넣은돈": paid, "평가금액": units * last_px})
    hold = hold[hold["넣은돈"] > 0].sort_values("평가금액", ascending=False)
    hold["비중%"] = hold["평가금액"] / hold["평가금액"].sum() * 100
    hold["배수"] = hold["평가금액"] / hold["넣은돈"]
    return pd.Series(value, index=days), flow, pd.DataFrame(rows).set_index("year"), hold.reset_index(drop=True)


def spy_run(px, first, last):
    s = px.loc[(px.index.year >= first) & (px.index.year <= last), "SPY"]
    flow = deposits(s.index)
    return (flow / s).cumsum() * s, flow


# ---------------------------------------------------------------- 지표
def growth_index(value, flow):
    """적립 영향을 뺀 누적 수익 지수 (첫날 = 1). 적립은 종가에 하므로 그날 수익에는 영향이 없음"""
    g = (value - flow) / value.shift(1)
    g.iloc[0] = 1.0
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
    dd = idx / idx.cummax() - 1
    return dict(invested=flow.sum(), final=value.iloc[-1], irr=irr(value, flow),
                twr=(idx.iloc[-1] ** (1 / years) - 1) * 100, mdd=dd.min() * 100, mdd_date=str(dd.idxmin().date()))


def by_year(value, flow):
    """달력 연도별 수익률 (적립 영향 제외)"""
    e = growth_index(value, flow)
    e = e.groupby(e.index.year).last()
    return (e / e.shift(1).fillna(1.0) - 1) * 100


# ---------------------------------------------------------------- 실행
def main():
    args = sys.argv[1:]
    names = [a for a in args if not a.startswith("-")] or list(CASES)
    unknown = [n for n in names if n not in CASES]
    if unknown:
        raise SystemExit(f"없는 case: {unknown}. 가능한 값: {list(CASES)}")
    if not os.path.exists(TABLE):
        raise SystemExit(f"{TABLE} 이 없습니다. README 의 '데이터 준비'를 보세요.")
    table = pd.read_csv(TABLE)
    missing = set(table.loc[table["delisted"] == 1, "ticker"]) ^ set(DELISTED)
    if missing:
        raise SystemExit(f"상장폐지 목록이 표와 다릅니다: {missing}")
    px = load_prices(table, "--refresh" in args)
    os.makedirs("results", exist_ok=True)

    summary = []
    for name in names:
        case = CASES[name]
        print(f"\n===== {name} =====")
        for k, v in case.items():
            print(f"  {k} {v}: {RULES[k][v]}")
        for first, last in PERIODS:
            sv, sf = spy_run(px, first, last)
            s = stats(sv, sf)
            for skip in (False, True):
                v, f, yearly, hold = run(case, table, px, first, last, skip)
                r = stats(v, f)
                summary.append({"case": name, **case, "기간": f"{first}~{last}", "폐지종목": "제외(참고)" if skip else "전액손실",
                                "수익률%": r["irr"], "최대낙폭%": r["mdd"], "낙폭저점": r["mdd_date"], "시간가중%": r["twr"],
                                "투입": r["invested"], "최종": r["final"], "SPY수익률%": s["irr"], "SPY최대낙폭%": s["mdd"],
                                "SPY시간가중%": s["twr"], "SPY최종": s["final"], "SPY대비배수": r["final"] / s["final"]})
                if (first, last) == PERIODS[0] and not skip:
                    main_hold = hold
                    out = yearly
                    out["수익률%"], out["SPY%"] = by_year(v, f), by_year(sv, sf)
                    out["누적투입"] = f.cumsum().groupby(f.index.year).last()
                    out["평가금액"] = v.groupby(v.index.year).last()
                    out["SPY평가"] = sv.groupby(sv.index.year).last()
                    curve = pd.DataFrame({"누적투입": f.cumsum(), name: v, "SPY": sv})
        mine = pd.DataFrame([r for r in summary if r["case"] == name])
        print("\n[결과]\n" + mine[["기간", "폐지종목", "수익률%", "최대낙폭%", "낙폭저점", "시간가중%", "투입", "최종", "SPY대비배수"]]
              .to_string(index=False, float_format=FMT))
        print("\n[같은 돈을 SPY 에 적립]\n" + mine[["기간", "SPY수익률%", "SPY최대낙폭%", "SPY시간가중%", "SPY최종"]]
              .drop_duplicates("기간").to_string(index=False, float_format=FMT))
        span = f"{PERIODS[0][0]}~{PERIODS[0][1]}, 폐지 종목 전액손실"
        print(f"\n[연도별: {span}]\n{out.to_string(float_format=FMT)}")
        print(f"\n[마지막 날 평가금액 상위 10종목: {span}]\n{main_hold.head(10).to_string(index=False, float_format=FMT)}")
        out.round(2).to_csv(f"results/{name}_yearly.csv", encoding="utf-8-sig")
        curve.round(2).to_csv(f"results/{name}_equity.csv", encoding="utf-8-sig")
        main_hold.round(2).to_csv(f"results/{name}_holdings.csv", index=False, encoding="utf-8-sig")

    new = pd.DataFrame(summary).round(2)
    path = "results/summary.csv"
    if os.path.exists(path):                       # 하나만 실행해도 다른 case 의 결과는 남김
        old = pd.read_csv(path)
        if list(old.columns) == list(new.columns):  # 형식이 바뀐 옛 결과와는 섞지 않음
            new = pd.concat([old[~old["case"].isin(names)], new]).sort_values("case", kind="stable")
    new.to_csv(path, index=False, encoding="utf-8-sig")
    print("\n저장: results/")

    first, last = PERIODS[0]                       # 표에 옮겨 적을 요약 (탭으로 구분되어 시트에 바로 붙여넣기 가능)
    for r in summary:
        if r["기간"] == f"{first}~{last}" and r["폐지종목"] == "전액손실":
            print(f"\n[{r['case']} 요약: {r['기간']}, 폐지 종목 전액손실]")
            print("수익률\t최대 낙폭\tSPY\tPASS")
            print(f"{r['수익률%']:.2f}%\t{r['최대낙폭%']:.2f}%\t{r['SPY수익률%']:.2f}%\t"
                  f"{'O' if r['수익률%'] > r['SPY수익률%'] else 'X'}")


if __name__ == "__main__":
    main()
