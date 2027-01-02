"""
시작 연도를 바꿔 가며 시험: 매년 첫 거래일에 빈 계좌로 시작해 5년, 10년 동안 투자

  python start.py                  # 후보 18개
  python start.py case229 case553  # 고른 case 만 (t1~t5 도 가능)

- 비용 반영. 기간이 끝나는 날 모두 팔아 세금까지 낸 수익률을 같은 돈을 넣은 SPY 와 비교
- 상장폐지 종목은 전액손실로 계산하고, 폐지 종목을 뺀 결과도 함께 저장
- 점수(10년 투자, 전액손실 기준): SPY 를 이긴 비율, 가장 크게 진 차이, 가장 컸던 낙폭의 순위를 더한 값 (작을수록 좋음)
"""
import os
import sys

import pandas as pd

import backtest as b
from year import prices

CANDIDATES = [306, 298, 302, 354, 353, 358, 211, 157, 171, 228, 227, 229, 518, 533, 534, 642, 641, 553]
YEARS = [5, 10]


def windows(first, last, n):
    return [(y, y + n - 1) for y in range(first, last - n + 2)]


def test(name, table, px, first, last):
    """한 case 를 모든 시작 연도에 대해 실행"""
    rows = []
    for n in YEARS:
        for start, end in windows(first, last, n):
            for skip in (False, True):
                v, f, _, _, final = b.run(b.CASES[name], table, px, start, end, skip, True)
                s, s_final = b.spy_run(px, f, True)
                mine, spy = b.stats(v, f, final), b.stats(s, f, s_final)
                rows.append({"case": name, "범위": b.CASES[name]["범위"], "투자기간": n, "시작": start, "끝": end, "폐지종목": "제외(참고)" if skip else "전액손실",
                             "수익률%": mine["irr"], "SPY수익률%": spy["irr"], "차이%p": mine["irr"] - spy["irr"],
                             "최대낙폭%": mine["mdd"], "SPY최대낙폭%": spy["mdd"]})
    return rows


def summarize(runs):
    """case 별 요약"""
    rows = []
    for name, g in runs.groupby("case", sort=False):
        d = g["차이%p"]
        rows.append({"case": name, "범위": g["범위"].iloc[0], "이긴 횟수": int((d > 0).sum()), "전체": len(g), "이긴 비율": (d > 0).mean() * 100,
                     "차이 중앙값": d.median(), "가장 크게 짐": d.min(), "그때 시작": int(g.loc[d.idxmin(), "시작"]),
                     "수익률 최저": g["수익률%"].min(), "가장 큰 낙폭": g["최대낙폭%"].min()})
    return pd.DataFrame(rows)


def score(t):
    """세 항목의 순위 합. 같으면 평균 순위"""
    return sum(t[k].round(2).rank(ascending=False) for k in ("이긴 비율", "가장 크게 짐", "가장 큰 낙폭"))


def show(title, t):
    print(f"\n[{title}]")
    print("\t".join(t.columns))
    for r in t.to_dict("records"):
        print("\t".join(f"{r[k]:.0f}%" if k == "이긴 비율" else f"{r[k]:+.2f}%p" if k in ("차이 중앙값", "가장 크게 짐") else
                        f"{r[k]:.2f}%" if k in ("수익률 최저", "가장 큰 낙폭") else f"{r[k]:.1f}" if k == "점수" else str(r[k]) for k in t.columns))


def main():
    names = [b.PICKS.get(a, a) for a in sys.argv[1:]] or [f"case{i}" for i in CANDIDATES]
    unknown = [n for n in names if n not in b.CASES]
    if unknown:
        raise SystemExit(f"없는 case: {unknown}")
    table = pd.read_csv(b.TABLE)
    px = prices(table)
    day = px["종가"].index[-1]
    last = day.year if (day.month, day.day) >= (12, 28) else day.year - 1          # 거의 끝난 해까지만 사용
    last = min(last, int(table["year"].max()) + 1)
    first = b.PERIODS[0][0]
    print(f"가격: ~{day.date()}, 시작 연도 {first}년부터, 마지막 해 {last}년")

    rows = []
    for i, name in enumerate(names, 1):
        print(f"{i}/{len(names)} {name}", flush=True)
        rows += test(name, table, px, first, last)
    runs = pd.DataFrame(rows)
    os.makedirs("results", exist_ok=True)
    runs.round(2).to_csv("results/start_runs.csv", index=False, encoding="utf-8-sig")

    save = []
    for n in sorted(YEARS, reverse=True):
        for mode in ("전액손실", "제외(참고)"):
            t = summarize(runs[(runs["투자기간"] == n) & (runs["폐지종목"] == mode)])
            show(f"{n}년 투자, 폐지 종목 {mode}", t)
            if n == max(YEARS) and mode == "전액손실":
                main_table = t
            save.append(t.assign(투자기간=n, 폐지종목=mode))
    pd.concat(save).round(2).to_csv("results/start_summary.csv", index=False, encoding="utf-8-sig")

    t = main_table.copy()
    t["점수"] = t.groupby("범위", group_keys=False)[t.columns.tolist()].apply(score)
    t = t.sort_values(["범위", "점수", "차이 중앙값"], ascending=[True, True, False])
    keep = ["case", "범위", "점수", "이긴 비율", "차이 중앙값", "가장 크게 짐", "가장 큰 낙폭"]
    show("범위 안에서 비교: 점수가 작을수록 좋음", t[keep])
    best = t.drop_duplicates("범위").copy()
    if len(best) > 1:
        best["점수"] = score(best)
        show("범위별 1위끼리 비교", best.sort_values(["점수", "차이 중앙값"], ascending=[True, False])[keep])
    print("\n저장: results/start_runs.csv, results/start_summary.csv")


if __name__ == "__main__":
    main()
