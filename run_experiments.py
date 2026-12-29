"""
mcap_top20_dca.py 의 매도 규칙 비교 실험을 한 번에 실행

  python run_experiments.py            # 기간 3개 × 종목 수(5, 10) × 규칙 4개, 세전·세후
  python run_experiments.py --starts   # 시작 연도를 2000, 2003, ... 로 바꿔 가며 (2025년까지, 5종목)

결과: results/summary.csv 또는 results/summary_starts.csv, 실행별 로그와 CSV 는 results/ 안에 저장
"""
import contextlib
import os
import sys

import pandas as pd

import mcap_top20_dca as bt

RULES = {
    "SPY미달매도": dict(YEAREND_SPY_SELL=True, YEAREND_REPLACE=False, READD_BAN_YEARS=0),   # 현재 규칙
    "재편입1년금지": dict(YEAREND_SPY_SELL=True, YEAREND_REPLACE=False, READD_BAN_YEARS=1),
    "매도없음": dict(YEAREND_SPY_SELL=False, YEAREND_REPLACE=False, READD_BAN_YEARS=0),
    "순위교체": dict(YEAREND_SPY_SELL=False, YEAREND_REPLACE=True, READD_BAN_YEARS=0),
}
SLUG = {"SPY미달매도": "spysell", "재편입1년금지": "ban1", "매도없음": "hold", "순위교체": "replace"}


def run(first, last, n, mode, rule, tax):
    tag = f"n{n}_{SLUG[rule]}{'_skip' if mode == 'skip' else ''}{'_tax' if tax else ''}"
    for k, v in dict(FIRST_YEAR=first, LAST_YEAR=last, MAX_HOLDINGS=n, MISSING_MODE=mode, TAX=tax,
                     OUT_TAG=tag, **RULES[rule]).items():
        setattr(bt, k, v)
    with open(f"log_{first}_{last}_{tag}.txt", "w", encoding="utf-8") as f, contextlib.redirect_stdout(f):
        return bt.main()


def main():
    starts = "--starts" in sys.argv
    bt.PRICE_CACHE = os.path.abspath(bt.PRICE_CACHE)
    bt.LAST_YEAR = 2025
    bt.download_prices()                       # 가격 문제(빈 종목 경고)를 화면에 먼저 보여 줌
    os.makedirs("results", exist_ok=True)
    os.chdir("results")
    if starts:
        cases = [(y, 2025, 5, "zero") for y in range(2000, 2019, 3)]
    else:
        cases = [(a, b, n, m) for a, b in ((2000, 2010), (2011, 2025), (2000, 2025)) for n in (5, 10)
                 for m in (("zero", "skip") if n > 5 and a < 2011 else ("zero",))]   # 상장폐지 종목이 끼는 경우만 둘 다
    rows = []
    for first, last, n, mode in cases:
        for rule in RULES:
            pre, post = run(first, last, n, mode, rule, False), run(first, last, n, mode, rule, True)
            pre.update({k: post[k] for k in ("납부세금", "세후최종", "세후SPY", "세후SPY대비")})
            rows.append({"기간": f"{first}~{last}", "종목수": n, "상폐처리": mode, "규칙": rule, **pre})
            print(f"{first}~{last} {n}종목({mode}) {rule}: SPY 대비 {pre['SPY대비']:.2f}배 "
                  f"(세후 {pre['세후SPY대비']:.2f}배), MDD {pre['MDD%']:.0f}%, 매도 {pre['매도수']}회", flush=True)
    out = "summary_starts.csv" if starts else "summary.csv"
    pd.DataFrame(rows).round(3).to_csv(out, index=False, encoding="utf-8-sig")
    print(f"\n저장: results/{out}")


if __name__ == "__main__":
    main()
