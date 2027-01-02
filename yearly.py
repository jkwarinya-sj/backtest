"""
시험 B: 1999~2025년을 1년씩 끊어 SPY 를 몇 번 이겼는지 비교

  python yearly.py                  # 후보 18개
  python yearly.py case228 case553  # 고른 case 만 (t1~t5 도 가능)

1999년부터 같은 규칙으로 계속 투자한 계좌가 그해에 낸 수익률만 같은 해 SPY 와 비교한다.
- 그해 수익률 = 전년도 마지막 날부터 그해 마지막 날까지의 수익률. 그 전까지 쌓인 수익은 넣지 않고, 새로 넣은 돈의 영향도 뺌 (1999년은 첫 매수일부터)
- 낙폭도 그해 안에서만 계산

순위: SPY 를 이긴 횟수가 많은 순, 같으면 가장 큰 낙폭(한 해 안에서)이 작은 순. 비용 반영
"""
import os
import sys

import pandas as pd

import backtest as b
from start import CANDIDATES, ranking
from year import prices, within

FIRST, LAST = 1999, 2025


def test(name, table, px):
    """한 case 의 해마다 성적"""
    case, rows = b.CASES[name], []
    for skip in (False, True):
        v, f, _, _, _ = b.run(case, table, px, FIRST, LAST, skip, True)
        s, _ = b.spy_run(px, f, True)
        for y in range(FIRST, LAST + 1):
            (r, d), (sr, sd) = within(v, f, y), within(s, f, y)
            rows.append([name, case["범위"], "제외(참고)" if skip else "전액손실", y, r, sr, r - sr, d, sd])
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
    runs = pd.DataFrame(rows, columns=["case", "범위", "폐지종목", "연도", "수익률%", "SPY수익률%", "차이%p", "최대낙폭%", "SPY최대낙폭%"])
    os.makedirs("results", exist_ok=True)
    runs.round(2).to_csv("results/yearly_runs.csv", index=False, encoding="utf-8-sig")

    save = []
    for dead in ("전액손실", "제외(참고)"):
        part = runs[runs["폐지종목"] == dead]
        t = summarize(part)
        print(f"\n[그해 수익률로 SPY 를 이긴 횟수, 폐지 종목 {dead}: {FIRST}~{LAST}년 {LAST - FIRST + 1}번]")
        show(t)
        save.append(t.assign(폐지종목=dead))
        if dead == "전액손실":
            diff = part.pivot(index="연도", columns="case", values="차이%p")[t["case"].tolist()]
            spy = part.drop_duplicates("연도").set_index("연도")["SPY수익률%"]
            print("\n[해마다 SPY 를 이겼는지]")
            print("\t".join(["case", *(f"{y % 100:02d}" for y in diff.index)]))
            for name in diff.columns:
                print("\t".join([name, *("O" if x > 0 else "." for x in diff[name])]))
            print("\n[해마다 SPY 와의 수익률 차이(%p)]")
            print("\t".join(["연도", "SPY", *diff.columns]))
            for y, r in diff.iterrows():
                print("\t".join([str(y), f"{spy[y]:.2f}%", *(f"{x:+.2f}" for x in r)]))
    pd.concat(save).round(2).to_csv("results/yearly_summary.csv", index=False, encoding="utf-8-sig")
    print("\n저장: results/yearly_runs.csv, results/yearly_summary.csv")


if __name__ == "__main__":
    main()
