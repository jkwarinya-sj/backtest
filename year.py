"""
최종 후보의 한 해 성적 (수익률이 높은 순)

  python year.py 2026                  # 최종 후보 9개
  python year.py 2026 case228 case553  # 고른 case 만 (t1~t5 도 가능)

1. 그해에 새로 시작  : 그해 첫 거래일에 빈 계좌로 시작해 매주 50달러씩 투자
2. 1999년부터 이어온 계좌 : 1999년부터 같은 규칙으로 투자해 온 계좌가 그해에 낸 성적 (적립 영향을 뺀 수익률)

순위는 전년도 말 기준. 가격은 필요하면 새로 받고, 아직 장이 끝나지 않은 날은 뺀다. 비용은 backtest.py 의 COST 와 같다.
"""
import os
import sys

import pandas as pd

import backtest as b

FINAL = [228, 553, 227, 229, 641, 518, 211, 358, 306]      # 누적 수익률 20%, 시험 A 40%, 시험 B 40% 로 고른 최종 후보 (종합 순위 순)


def closed_day():
    """종가가 확정된 가장 최근 날짜 (뉴욕 시간 기준)"""
    now = pd.Timestamp.now(tz="America/New_York")
    day = now.normalize().tz_localize(None)
    return day if now.hour >= 17 else day - pd.Timedelta(days=1)


def prices(table):
    day = closed_day()
    stale = not os.path.exists(b.PRICES) or pd.read_pickle(b.PRICES).index[-1] < pd.offsets.BDay().rollback(day)
    px = b.load_prices(table, refresh=stale)
    return {k: v[v.index <= day] for k, v in px.items()}


def fresh(case, table, px, year, cost, skip=False):
    """그해에 새로 시작한 계좌"""
    v, f, _, _, end = b.run(case, table, px, year, year, skip, cost)
    s, s_end = b.spy_run(px, f, cost)
    mine, spy = b.stats(v, f, end), b.stats(s, f, s_end)
    return {"수익률": mine["irr"], "최대 낙폭": mine["mdd"], "SPY": spy["irr"], "SPY 낙폭": spy["mdd"],
            "투입": mine["invested"], "최종": end, "SPY 최종": s_end}


def within(value, flow, year):
    """이어온 계좌의 그해 수익률과 그해 안에서의 최대 낙폭. 전년도 마지막 날을 출발점으로 함"""
    g = b.growth_index(value, flow)
    g = pd.concat([g[g.index.year < year].iloc[-1:], g[g.index.year == year]])
    return (g.iloc[-1] / g.iloc[0] - 1) * 100, (g / g.cummax() - 1).min() * 100


def carried(case, table, px, year, cost):
    v, f, yearly, _, _ = b.run(case, table, px, b.PERIODS[0][0], year, False, cost)
    s, _ = b.spy_run(px, f, cost)
    (r, d), (sr, sd) = within(v, f, year), within(s, f, year)
    return {"수익률": r, "최대 낙폭": d, "SPY": sr, "SPY 낙폭": sd, "종목 수": int(yearly.loc[year, "계좌종목수"]), "매도 수": int(yearly.loc[year, "매도수"])}


def show(rows):
    """수익률이 높은 순으로 표시"""
    t = pd.DataFrame(rows).T.sort_values("수익률", ascending=False, kind="stable")
    t.insert(0, "순위", t["수익률"].round(2).rank(ascending=False, method="min").astype(int))
    head = list(t.columns[1:])
    print("\t".join(["순위", "case", "범위", *head, "PASS"]))
    for name, r in t.iterrows():
        cells = [f"{r[k]:.2f}%" if i < 4 else f"{r[k]:,.0f}" for i, k in enumerate(head)]
        print("\t".join([f"{r['순위']:.0f}", name, f"Top {b.TOP_N[b.CASES[name]['범위']]}", *cells, "O" if round(r["수익률"], 2) > round(r["SPY"], 2) else "X"]))
    return t


def main():
    year = int(sys.argv[1]) if len(sys.argv) > 1 else 2026
    names = [b.PICKS.get(a, a) for a in sys.argv[2:]] or [f"case{i}" for i in FINAL]
    unknown = [n for n in names if n not in b.CASES]
    if unknown:
        raise SystemExit(f"없는 case: {unknown}")
    table = pd.read_csv(b.TABLE)
    if year - 1 not in set(table["year"]):
        raise SystemExit(f"{year - 1}년 말 순위가 표에 없습니다.")
    px = prices(table)
    days = px["종가"].index[px["종가"].index.year == year]
    if not len(days):
        raise SystemExit(f"{year}년 가격이 없습니다.")
    print(f"\n기간: {days[0].date()} ~ {days[-1].date()} (매수 {int(b.buy_days(days).sum())}번)")

    pool = table[(table["year"] == year - 1) & (table["rank"] <= max(b.TOP_N[b.CASES[c]["범위"]] for c in names))].sort_values("rank")
    stocks = [t for t in pool["ticker"] if t in px["종가"].columns] + ["SPY"]
    idx = pd.DataFrame(b.total_return(px["종가"][stocks].to_numpy(), px["배당률"][stocks].fillna(0.0).to_numpy()), px["종가"].index, stocks)
    gain = (idx.loc[days[-1]] / idx[idx.index < days[0]].iloc[-1] - 1) * 100
    print(f"\n[{year}년 대상 종목과 그해 수익률: 배당 포함, 비용 전]")
    rank = dict(zip(pool["ticker"], pool["rank"]))
    for t in stocks:
        print(f"{rank.get(t, '-')}\t{t}\t{gain[t]:.2f}%")

    os.makedirs("results", exist_ok=True)
    save = []
    for cost in (True, False):
        for title, job in ((f"{year}년에 새로 시작 (돈을 넣은 시점까지 따진 연수익률)", fresh), (f"{b.PERIODS[0][0]}년부터 이어온 계좌의 {year}년 성적 (적립 영향을 뺀 수익률)", carried)):
            print(f"\n[{title}: 비용 {'반영' if cost else '없음'}]")
            t = show({n: job(b.CASES[n], table, px, year, cost) for n in names}).round(2)
            t.insert(0, "비용", "반영" if cost else "없음")
            t.insert(0, "방식", "새로 시작" if job is fresh else "이어온 계좌")
            save.append(t.rename_axis("case").reset_index())
    pd.concat(save).to_csv(f"results/year_{year}.csv", index=False, encoding="utf-8-sig")
    print(f"\n저장: results/year_{year}.csv")


if __name__ == "__main__":
    main()
