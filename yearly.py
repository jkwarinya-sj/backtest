"""
시험 B: 1999~2025년을 1년씩 끊어 SPY 를 몇 번 이겼는지 비교

  python yearly.py                  # 후보 18개
  python yearly.py case228 case553  # 고른 case 만 (t1~t5 도 가능)

1. 매년 새로 시작 : 해마다 첫 거래일에 빈 계좌로 시작해 그해 마지막 날 모두 팔았을 때의 수익률 (돈을 넣은 시점까지 따진 값)
                    첫해에는 팔 종목이 없어서 매도 조건이 쓰이지 않음. 범위와 매수 조건이 같으면 결과도 같음
2. 이어온 계좌    : 1999년부터 같은 규칙으로 계속 투자한 계좌가 해마다 낸 수익률 (적립 영향을 뺀 값). 매도 조건까지 반영됨

순위: SPY 를 이긴 횟수가 많은 순, 같으면 가장 큰 낙폭(한 해 안에서)이 작은 순. 비용 반영
"""
import os
import sys

import pandas as pd

import backtest as b
from start import CANDIDATES, ranking
from year import fresh, prices, within

FIRST, LAST = 1999, 2025
MODES = ["매년 새로 시작", "이어온 계좌"]


def test(name, table, px):
    """한 case 의 해마다 성적"""
    case, rows = b.CASES[name], []
    for skip in (False, True):
        v, f, _, _, _ = b.run(case, table, px, FIRST, LAST, skip, True)
        s, _ = b.spy_run(px, f, True)
        for y in range(FIRST, LAST + 1):
            a = fresh(case, table, px, y, True, skip)
            (r, d), (sr, sd) = within(v, f, y), within(s, f, y)
            for mode, x in ((MODES[0], [a["수익률"], a["SPY"], a["최대 낙폭"], a["SPY 낙폭"]]), (MODES[1], [r, sr, d, sd])):
                rows.append([name, case["범위"], mode, "제외(참고)" if skip else "전액손실", y, x[0], x[1], x[0] - x[1], x[2], x[3]])
    return rows


def summarize(runs):
    rows = []
    for name, g in runs.groupby("case", sort=False):
        d = g["차이%p"]
        rows.append({"case": name, "범위": g["범위"].iloc[0], "이긴 횟수": int((d > 0).sum()), "전체": len(g),
                     "가장 큰 낙폭": g["최대낙폭%"].min(), "차이 평균": d.mean(), "차이 중앙값": d.median(),
                     "가장 크게 짐": d.min(), "그해": int(g.loc[d.idxmin(), "연도"]),
                     "1999~2010": int((d[g["연도"] <= 2010] > 0).sum()), "2011~2025": int((d[g["연도"] >= 2011] > 0).sum())})
    return ranking(pd.DataFrame(rows))


def show(t):
    print("\t".join(t.columns))
    for r in t.to_dict("records"):
        print("\t".join(f"{v:.2f}%" if k == "가장 큰 낙폭" else f"{v:+.2f}%p" if k in ("차이 평균", "차이 중앙값", "가장 크게 짐") else str(v) for k, v in r.items()))


def main():
    names = [b.PICKS.get(a, a) for a in sys.argv[1:]] or [f"case{i}" for i in CANDIDATES]
    unknown = [n for n in names if n not in b.CASES]
    if unknown:
        raise SystemExit(f"없는 case: {unknown}")
    table = pd.read_csv(b.TABLE)
    px = prices(table)
    rows = []
    for i, name in enumerate(names, 1):
        print(f"{i}/{len(names)} {name}", flush=True)
        rows += test(name, table, px)
    runs = pd.DataFrame(rows, columns=["case", "범위", "방식", "폐지종목", "연도", "수익률%", "SPY수익률%", "차이%p", "최대낙폭%", "SPY최대낙폭%"])
    os.makedirs("results", exist_ok=True)
    runs.round(2).to_csv("results/yearly_runs.csv", index=False, encoding="utf-8-sig")

    save = []
    for mode in MODES:
        for dead in ("전액손실", "제외(참고)"):
            part = runs[(runs["방식"] == mode) & (runs["폐지종목"] == dead)]
            t = summarize(part)
            print(f"\n[{mode}, 폐지 종목 {dead}: {FIRST}~{LAST}년 {LAST - FIRST + 1}번]")
            show(t)
            save.append(t.assign(방식=mode, 폐지종목=dead))
            if dead == "전액손실":
                win = part.pivot(index="case", columns="연도", values="차이%p").loc[t["case"]] > 0
                print(f"\n[{mode}: 해마다 SPY 를 이겼는지]")
                print("\t".join(["case", *(f"{y % 100:02d}" for y in win.columns)]))
                for name, r in win.iterrows():
                    print("\t".join([name, *("O" if x else "." for x in r)]))
    pd.concat(save).round(2).to_csv("results/yearly_summary.csv", index=False, encoding="utf-8-sig")
    print("\n저장: results/yearly_runs.csv, results/yearly_summary.csv")


if __name__ == "__main__":
    main()
