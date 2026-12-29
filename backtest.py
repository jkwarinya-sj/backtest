"""
미국 시가총액 상위 종목 백테스트

  python backtest.py            # 모든 case 실행
  python backtest.py case1      # 하나만 실행
  python backtest.py --refresh  # 가격을 새로 받아 실행

규칙을 범위 / 편입 / 매수 / 매도 / 매도방식 / 현금 으로 나누고, case 는 그 조합으로 정의한다. 규칙 설명은 아래 RULES 참고.

공통
- 매년 마지막 거래일 시가총액으로 순위를 정하고, 다음 해 말에 다시 정할 때까지 그대로 사용 (미래 정보 없음)
- 매주 투입 기준금액: WEEKLY (50달러)
- 매매는 종가. 소수점 매수 가능
- 가격은 yfinance 종가 (분할 반영)
- 배당은 배당락일에 현금으로 받고, 다음 매수일부터 현금 규칙대로 사용. 놀고 있는 현금의 이자는 없음
- 비교: case 가 실제로 넣은 새 돈을 같은 날 SPY 에 넣은 경우. SPY 배당은 다음 매수일에 SPY 를 삼
  (현금 규칙에 따라 새로 넣는 돈이 달라지므로 SPY 수익률도 case 마다 다름)
- 가격을 구할 수 없는 상장폐지 종목(DELISTED): 폐지일 전까지는 산 금액 그대로 평가하고, 폐지일에 0원 처리
  매도 조건으로 폐지일 전에 팔게 되는 경우에도 가격을 모르므로 0원에 판 것으로 처리 (가장 보수적)
  '폐지 종목 제외'는 이 종목들을 처음부터 편입하지 않은 참고 결과

비용 (대략치. 아래 COST 에서 바꿀 수 있음. SPY 에도 똑같이 적용)
- 살 때: 매매 수수료 + 환전 비용 (배당금으로 살 때는 이미 달러라 수수료만)
- 배당: 미국 원천징수 15% 를 떼고 받음
- 팔 때: 매매 수수료. 양도세는 그해 실현 손익을 합쳐 계산해 판 돈에서 바로 뗌 (손실이 나면 그해 낸 세금 안에서 돌려받음)
- 끝: 마지막 날 전부 팔아 수수료·환전 비용을 내고, 이익에서 250만원을 뺀 나머지에 양도세 22%
- 넣지 않은 것: 환율 변동에 따른 손익, 금융소득종합과세, 상장폐지 손실의 공제, 매년 250만원 공제를 나눠 쓰는 절세
- 주가의 15% 를 넘는 배당은 분사 등으로 보고 과세하지 않음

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
PRICES = "data/prices_raw.pkl"                   # 분할만 반영한 종가와 배당까지 반영한 종가 (둘의 차이로 배당을 계산)
WEEKLY = 50.0                                    # 매주 투입 기준금액 (달러)
FMT = "{:.2f}".format                            # 화면 출력은 반올림해 소수점 둘째 자리까지
PERIODS = [(1999, 2025), (2000, 2010), (2011, 2025)]

COST = {
    "수수료": 0.001,              # 매매 수수료 0.1% (국내 증권사 기본 0.25%, 우대 0.07~0.1%)
    "환전": 0.001,                # 환전 비용 0.1% (스프레드 약 1%, 우대율 90% 가정)
    "배당세": 0.15,
    "양도세": 0.22,               # 지방소득세 포함
    "양도세공제_원": 2_500_000,
    "원달러": 1340.0,             # 공제액을 달러로 바꿀 때만 사용
}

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
    "범위": {"A": "Top 20", "B": "Top 15", "C": "Top 10", "D": "Top 5", "E": "Top 3", "F": "Top 7"},
    "편입": {"A": "매년 첫 거래일에 순위가 범위 안인 종목을 계좌에 추가 (이미 있는 종목은 유지). 종목 수 상한 없음",
           "B": "매년 첫 거래일에 순위가 범위 안인 종목을 시총이 높은 순으로 빈자리만큼 추가. 종목 수 상한은 범위 (Top 20 이면 20종목). "
                "매도방식 B 에서는 매도를 기다리는 종목 수만큼 상한을 넘겨 편입"},
    "매수": {"A": "매주 첫 거래일에 계좌의 모든 종목에 균등 매수",
           "B": "매주 첫 거래일에 계좌에서 평가금액이 가장 낮은 5종목에 균등 매수 (같으면 시총 순위가 높은 종목부터)",
           "C": "매주 첫 거래일에 올해 순위가 범위 안인 종목에만 균등 매수 (밀려난 종목은 추가 매수 없이 보유)",
           "D": "매주 첫 거래일에 올해 순위가 범위 안인 종목 중 평가금액이 가장 낮은 5종목에 균등 매수 (같으면 시총 순위가 높은 종목부터)",
           "E": "매주 첫 거래일에 계좌에서 평가금액이 가장 낮은 1종목 매수 (같으면 시총 순위가 높은 종목)",
           "F": "매주 첫 거래일에 올해 순위가 범위 안인 종목 중 평가금액이 가장 낮은 1종목 매수 (같으면 시총 순위가 높은 종목)"},
    "매도": {"A": "매도 없음 (상장폐지 시 폐지일에 전액 손실 처리하고 계좌에서 제거)",
           "B": "새 순위에서 범위 밖으로 벗어난 종목 (상장폐지 처리는 A 와 같음)",
           "C": "매년 말 기준, 그 종목에 넣은 돈의 수익이 같은 날 같은 금액을 SPY 에 넣었을 때보다 낮은 종목 (배당 포함, 상장폐지 처리는 A 와 같음). "
                "팔아도 바로 다시 편입될 종목은 팔지 않고 유지"},
    "매도방식": {"A": "연초 첫 거래일에 대상 종목 모두 매도",
             "B": "매월 첫 거래일에 대상 중 누적 수익률(산 금액 대비 평가금액)이 가장 낮은 1종목 매도. 12월에는 남은 대상을 모두 매도"},
    "현금": {"A": "다음 매수일에 현금 전부를 새 돈 기준금액에 더해서 매수 조건대로 매수",
           "B": "매주 기준금액 한도 안에서 현금을 먼저 쓰고, 모자란 만큼만 새 돈을 넣어 매수 조건대로 매수"},
}
TOP_N = {"A": 20, "B": 15, "C": 10, "D": 5, "E": 3, "F": 7}

CASES = {                                        # 매도방식 "-": 해당 없음
    "case1": {"범위": "A", "편입": "A", "매수": "A", "매도": "A", "매도방식": "-", "현금": "A"},
    "case2": {"범위": "A", "편입": "A", "매수": "A", "매도": "A", "매도방식": "-", "현금": "B"},
    "case3": {"범위": "A", "편입": "A", "매수": "B", "매도": "A", "매도방식": "-", "현금": "A"},
    "case4": {"범위": "A", "편입": "A", "매수": "B", "매도": "A", "매도방식": "-", "현금": "B"},
    "case5": {"범위": "A", "편입": "A", "매수": "C", "매도": "A", "매도방식": "-", "현금": "A"},
    "case6": {"범위": "A", "편입": "A", "매수": "C", "매도": "A", "매도방식": "-", "현금": "B"},
    "case7": {"범위": "A", "편입": "A", "매수": "D", "매도": "A", "매도방식": "-", "현금": "A"},
    "case8": {"범위": "A", "편입": "A", "매수": "D", "매도": "A", "매도방식": "-", "현금": "B"},
    "case9": {"범위": "A", "편입": "A", "매수": "C", "매도": "B", "매도방식": "A", "현금": "A"},
    "case10": {"범위": "A", "편입": "A", "매수": "D", "매도": "B", "매도방식": "A", "현금": "A"},
    "case11": {"범위": "A", "편입": "A", "매수": "A", "매도": "B", "매도방식": "B", "현금": "A"},
    "case12": {"범위": "A", "편입": "A", "매수": "B", "매도": "B", "매도방식": "B", "현금": "A"},
    "case13": {"범위": "A", "편입": "A", "매수": "C", "매도": "B", "매도방식": "B", "현금": "A"},
    "case14": {"범위": "A", "편입": "A", "매수": "D", "매도": "B", "매도방식": "B", "현금": "A"},
    "case15": {"범위": "A", "편입": "A", "매수": "C", "매도": "B", "매도방식": "A", "현금": "B"},
    "case16": {"범위": "A", "편입": "A", "매수": "D", "매도": "B", "매도방식": "A", "현금": "B"},
    "case17": {"범위": "A", "편입": "A", "매수": "A", "매도": "B", "매도방식": "B", "현금": "B"},
    "case18": {"범위": "A", "편입": "A", "매수": "B", "매도": "B", "매도방식": "B", "현금": "B"},
    "case19": {"범위": "A", "편입": "A", "매수": "C", "매도": "B", "매도방식": "B", "현금": "B"},
    "case20": {"범위": "A", "편입": "A", "매수": "D", "매도": "B", "매도방식": "B", "현금": "B"},
    "case21": {"범위": "A", "편입": "A", "매수": "A", "매도": "C", "매도방식": "A", "현금": "A"},
    "case22": {"범위": "A", "편입": "A", "매수": "B", "매도": "C", "매도방식": "A", "현금": "A"},
    "case23": {"범위": "A", "편입": "A", "매수": "C", "매도": "C", "매도방식": "A", "현금": "A"},
    "case24": {"범위": "A", "편입": "A", "매수": "D", "매도": "C", "매도방식": "A", "현금": "A"},
    "case25": {"범위": "A", "편입": "A", "매수": "A", "매도": "C", "매도방식": "B", "현금": "A"},
    "case26": {"범위": "A", "편입": "A", "매수": "B", "매도": "C", "매도방식": "B", "현금": "A"},
    "case27": {"범위": "A", "편입": "A", "매수": "C", "매도": "C", "매도방식": "B", "현금": "A"},
    "case28": {"범위": "A", "편입": "A", "매수": "D", "매도": "C", "매도방식": "B", "현금": "A"},
    "case29": {"범위": "A", "편입": "A", "매수": "A", "매도": "C", "매도방식": "A", "현금": "B"},
    "case30": {"범위": "A", "편입": "A", "매수": "B", "매도": "C", "매도방식": "A", "현금": "B"},
    "case31": {"범위": "A", "편입": "A", "매수": "C", "매도": "C", "매도방식": "A", "현금": "B"},
    "case32": {"범위": "A", "편입": "A", "매수": "D", "매도": "C", "매도방식": "A", "현금": "B"},
    "case33": {"범위": "A", "편입": "A", "매수": "A", "매도": "C", "매도방식": "B", "현금": "B"},
    "case34": {"범위": "A", "편입": "A", "매수": "B", "매도": "C", "매도방식": "B", "현금": "B"},
    "case35": {"범위": "A", "편입": "A", "매수": "C", "매도": "C", "매도방식": "B", "현금": "B"},
    "case36": {"범위": "A", "편입": "A", "매수": "D", "매도": "C", "매도방식": "B", "현금": "B"},
    "case37": {"범위": "A", "편입": "A", "매수": "A", "매도": "B", "매도방식": "A", "현금": "A"},
    "case38": {"범위": "A", "편입": "A", "매수": "B", "매도": "B", "매도방식": "A", "현금": "A"},
    "case39": {"범위": "A", "편입": "A", "매수": "A", "매도": "B", "매도방식": "A", "현금": "B"},
    "case40": {"범위": "A", "편입": "A", "매수": "B", "매도": "B", "매도방식": "A", "현금": "B"},
    "case41": {"범위": "A", "편입": "B", "매수": "A", "매도": "B", "매도방식": "A", "현금": "A"},
    "case42": {"범위": "A", "편입": "B", "매수": "B", "매도": "B", "매도방식": "A", "현금": "A"},
    "case43": {"범위": "A", "편입": "B", "매수": "C", "매도": "B", "매도방식": "A", "현금": "A"},
    "case44": {"범위": "A", "편입": "B", "매수": "D", "매도": "B", "매도방식": "A", "현금": "A"},
    "case45": {"범위": "A", "편입": "B", "매수": "A", "매도": "B", "매도방식": "A", "현금": "B"},
    "case46": {"범위": "A", "편입": "B", "매수": "B", "매도": "B", "매도방식": "A", "현금": "B"},
    "case47": {"범위": "A", "편입": "B", "매수": "C", "매도": "B", "매도방식": "A", "현금": "B"},
    "case48": {"범위": "A", "편입": "B", "매수": "D", "매도": "B", "매도방식": "A", "현금": "B"},
    "case49": {"범위": "A", "편입": "B", "매수": "A", "매도": "B", "매도방식": "B", "현금": "A"},
    "case50": {"범위": "A", "편입": "B", "매수": "B", "매도": "B", "매도방식": "B", "현금": "A"},
    "case51": {"범위": "A", "편입": "B", "매수": "C", "매도": "B", "매도방식": "B", "현금": "A"},
    "case52": {"범위": "A", "편입": "B", "매수": "D", "매도": "B", "매도방식": "B", "현금": "A"},
    "case53": {"범위": "A", "편입": "B", "매수": "A", "매도": "B", "매도방식": "B", "현금": "B"},
    "case54": {"범위": "A", "편입": "B", "매수": "B", "매도": "B", "매도방식": "B", "현금": "B"},
    "case55": {"범위": "A", "편입": "B", "매수": "C", "매도": "B", "매도방식": "B", "현금": "B"},
    "case56": {"범위": "A", "편입": "B", "매수": "D", "매도": "B", "매도방식": "B", "현금": "B"},
    "case57": {"범위": "A", "편입": "B", "매수": "A", "매도": "C", "매도방식": "A", "현금": "A"},
    "case58": {"범위": "A", "편입": "B", "매수": "B", "매도": "C", "매도방식": "A", "현금": "A"},
    "case59": {"범위": "A", "편입": "B", "매수": "C", "매도": "C", "매도방식": "A", "현금": "A"},
    "case60": {"범위": "A", "편입": "B", "매수": "D", "매도": "C", "매도방식": "A", "현금": "A"},
    "case61": {"범위": "A", "편입": "B", "매수": "A", "매도": "C", "매도방식": "A", "현금": "B"},
    "case62": {"범위": "A", "편입": "B", "매수": "B", "매도": "C", "매도방식": "A", "현금": "B"},
    "case63": {"범위": "A", "편입": "B", "매수": "C", "매도": "C", "매도방식": "A", "현금": "B"},
    "case64": {"범위": "A", "편입": "B", "매수": "D", "매도": "C", "매도방식": "A", "현금": "B"},
    "case65": {"범위": "A", "편입": "B", "매수": "A", "매도": "C", "매도방식": "B", "현금": "A"},
    "case66": {"범위": "A", "편입": "B", "매수": "B", "매도": "C", "매도방식": "B", "현금": "A"},
    "case67": {"범위": "A", "편입": "B", "매수": "C", "매도": "C", "매도방식": "B", "현금": "A"},
    "case68": {"범위": "A", "편입": "B", "매수": "D", "매도": "C", "매도방식": "B", "현금": "A"},
    "case69": {"범위": "A", "편입": "B", "매수": "A", "매도": "C", "매도방식": "B", "현금": "B"},
    "case70": {"범위": "A", "편입": "B", "매수": "B", "매도": "C", "매도방식": "B", "현금": "B"},
    "case71": {"범위": "A", "편입": "B", "매수": "C", "매도": "C", "매도방식": "B", "현금": "B"},
    "case72": {"범위": "A", "편입": "B", "매수": "D", "매도": "C", "매도방식": "B", "현금": "B"},
}
CASES.update({f"case{72 * k + i}": {**c, "범위": r} for k, r in ((1, "B"), (2, "C"), (3, "D"))      # 같은 순서로 case73~144: Top 15, case145~216: Top 10, case217~288: Top 5
              for i, c in enumerate(list(CASES.values())[:72], 1)})
# case289~432: 매수 E, F. 범위마다 36개 (289~324: Top 20, 325~360: Top 15, 361~396: Top 10, 397~432: Top 5), 홀수 번호가 E, 짝수 번호가 F
for _r in "ABCD":
    for _e, _s, _m in [("A", "A", "-")] + [(e, s, m) for e in "AB" for s in "BC" for m in "AB"]:      # 편입 B + 매도 A 는 제외
        for _c in "AB":
            for _b in "EF":
                CASES[f"case{len(CASES) + 1}"] = {"범위": _r, "편입": _e, "매수": _b, "매도": _s, "매도방식": _m, "현금": _c}
# case433~540: Top 3, case541~648: Top 7. 각각 앞 72개는 case1~72, 뒤 36개는 case289~324 와 같은 순서
for _r in "EF":
    for _c in [c for c in CASES.values() if c["범위"] == "A"]:
        CASES[f"case{len(CASES) + 1}"] = {**_c, "범위": _r}
PICKS = {"t1": "case227", "t2": "case553", "t3": "case211", "t4": "case342", "t5": "case326"}      # 최종 후보의 이름


# ---------------------------------------------------------------- 규칙
# 편입 규칙은 편입 뒤의 계좌를 돌려줌. new: 범위 안이고 살 수 있는 종목, rank: 올해 시총 순위, limit: 종목 수 상한
def enter_a(account, new, rank, limit):
    return account | new


def enter_b(account, new, rank, limit):
    room = max(limit - len(account), 0)
    return account | set(sorted(new - account, key=rank.get)[:room])


# 매수 규칙은 {종목 번호: 금액} 을 돌려줌. worth: 그날 종가로 계산한 종목별 평가금액, rank: 올해 시총 순위(범위 밖은 999)
def buy_a(account, money, worth, rank):
    return {j: money / len(account) for j in account}


def buy_b(account, money, worth, rank, n=5):
    low = sorted(account, key=lambda j: (worth[j], rank.get(j, 999), j))[:n]
    return {j: money / len(low) for j in low}


ENTER = {"A": enter_a, "B": enter_b}
def buy_c(account, money, worth, rank):
    now = [j for j in rank if j in account]
    return {j: money / len(now) for j in now}


def buy_d(account, money, worth, rank, n=5):
    return buy_b([j for j in rank if j in account], money, worth, rank, n)


def buy_e(account, money, worth, rank):
    return buy_b(account, money, worth, rank, 1)


def buy_f(account, money, worth, rank):
    return buy_d(account, money, worth, rank, 1)


BUY = {"A": buy_a, "B": buy_b, "C": buy_c, "D": buy_d, "E": buy_e, "F": buy_f}


def fund(rule, cash):
    """현금 규칙: 이번 매수일에 쓸 (새 돈, 현금)"""
    if rule == "A":
        return WEEKLY, cash
    used = min(cash, WEEKLY)
    return WEEKLY - used, used


def total_return(close, rate):
    """배당을 받은 날 다시 투자했다고 본 누적 지수 (매도 C 의 비교용)"""
    up = close[1:] / close[:-1] / (1 - rate[1:])
    return np.vstack([np.ones(close.shape[1]), np.cumprod(np.where(np.isfinite(up), up, 1.0), axis=0)])


def pick_sell(method, targets, gain, new_year, new_month, month):
    """매도 방식: 오늘 팔 종목. targets: 매도 조건에 걸린 종목, gain: 종목별 누적 수익률"""
    if not targets:
        return []
    if method == "A":
        return sorted(targets) if new_year else []
    if not new_month:
        return []
    return sorted(targets) if month == 12 else [min(targets, key=lambda j: (gain[j], j))]



def gains_tax(gain):
    """한 해 실현 이익에 대한 양도세"""
    return max(gain - COST["양도세공제_원"] / COST["원달러"], 0.0) * COST["양도세"]


# 상장폐지는 매도 조건과 관계없이 run() 안에서 공통으로 처리


# ---------------------------------------------------------------- 데이터
def load_prices(table, refresh=False):
    """{"종가": 분할 반영 종가, "배당률": 배당락일의 배당금 ÷ 전날 종가}"""
    import yfinance as yf
    tickers = sorted(set(table["ticker"]) - set(DELISTED)) + ["SPY"]
    start = f"{table['year'].min()}-12-01"
    raw = None
    if os.path.exists(PRICES) and not refresh:
        raw = pd.read_pickle(PRICES)
        print(f"가격 캐시 사용: {PRICES} (~{raw.index[-1].date()})")
    if raw is None:
        print(f"가격 다운로드: {len(tickers)}종목")
        raw = yf.download(tickers, start=start, auto_adjust=False, progress=False)[["Close", "Adj Close"]]
    close, adj = (raw[k].reindex(columns=tickers) for k in ("Close", "Adj Close"))
    for t in [t for t in tickers if adj[t].dropna().empty]:       # 실패한 종목은 한 번 더
        h = yf.Ticker(t).history(start=start, auto_adjust=False)
        if len(h):
            h.index = h.index.tz_localize(None).normalize()
            idx = adj.index.union(h.index)
            close, adj = close.reindex(idx), adj.reindex(idx)
            close[t], adj[t] = h["Close"], h["Adj Close"]
    empty = [t for t in tickers if adj[t].dropna().empty]
    if empty:
        raise SystemExit(f"가격을 받지 못한 종목: {empty}. 잠시 뒤 다시 실행하세요.")
    pd.concat({"Close": close, "Adj Close": adj}, axis=1).to_pickle(PRICES)
    keep = adj["SPY"].notna()
    return price_set(close[keep].ffill(), adj[keep].ffill())


def price_set(close, adj):
    """Yahoo 수정주가는 배당락일에 (1 - 배당금 / 전날 종가) 를 곱해 만들므로, 거꾸로 풀어 배당률을 구함"""
    rate = 1 - (close / close.shift(1)) / (adj / adj.shift(1))
    return {"종가": close, "배당률": rate.where(rate > 1e-5, 0.0)}      # 아주 작은 값은 반올림 오차


def after_tax(rate, cost):
    """세금을 떼고 받는 배당률"""
    return rate.where(rate > 0.15, rate * (1 - COST["배당세"])) if cost else rate


# ---------------------------------------------------------------- 시뮬레이션
def buy_days(days):
    """시뮬레이션 첫날과 매주 첫 거래일이면 True"""
    iso = days.isocalendar()
    week = (iso["year"] * 100 + iso["week"]).to_numpy()
    return np.concatenate([[True], week[1:] != week[:-1]])


def run(case, table, prices, first, last, skip_delisted=False, cost=False):
    """하루씩 진행. 돌려주는 값: 평가금액(적립 후), 새로 넣은 돈, 연말 기록, 종목별 최종 상태, 최종 금액"""
    px = prices["종가"]
    px = px[(px.index.year >= first) & (px.index.year <= last)]
    days = px.index
    buying, flow = buy_days(days), np.zeros(len(days))
    names = [t for t in px.columns if t != "SPY"] + ([] if skip_delisted else list(DELISTED))
    col = {t: j for j, t in enumerate(names)}
    P = px.reindex(columns=names).to_numpy(copy=True)
    V = after_tax(prices["배당률"], cost).reindex(index=days, columns=names).fillna(0.0).to_numpy()
    fee, fx = (COST["수수료"], COST["환전"]) if cost else (0.0, 0.0)
    cash, received = 0.0, np.zeros(len(names))       # 아직 안 쓴 배당금, 종목별 받은 배당
    dead_from = {}
    for t, d in DELISTED.items():
        if t in col:
            P[:, col[t]] = 1.0                       # 가격을 1로 두면 산 금액 그대로 평가됨
            dead_from[col[t]] = np.datetime64(d)
    idx = total_return(P, V)                         # 매도 C: 종목과 SPY 의 배당 포함 지수
    spy_idx = total_return(px[["SPY"]].to_numpy(), after_tax(prices["배당률"][["SPY"]], cost).reindex(days).fillna(0.0).to_numpy())[:, 0]
    mine, shadow, targets = np.zeros(len(names)), np.zeros(len(names)), set()      # 그 종목에 넣은 돈 / 같은 돈을 SPY 에 넣은 경우
    top = table[table["rank"] <= TOP_N[case["범위"]]]
    ranked = {y: {col[t]: k for t, k in top.loc[top["year"] == y - 1, ["ticker", "rank"]].itertuples(index=False)
                  if t in col} for y in range(first, last + 1)}                          # {연도: {종목 번호: 순위}}
    units, paid, basis, sold = (np.zeros(len(names)) for _ in range(4))     # basis: 지금 보유분의 산 금액, paid/sold: 누적
    account, value, rows = set(), np.zeros(len(days)), []
    realized = n_sell = tax_year = 0.0
    months, years, stamps = days.month.to_numpy(), days.year.to_numpy(), days.to_numpy()
    for i in range(len(days)):
        div = units * np.nan_to_num(P[i - 1]) * V[i] if i else np.zeros(len(names))      # 오늘 받은 배당 (다음 매수일부터 사용)
        for j in [j for j in account if j in dead_from and stamps[i] >= dead_from[j]]:   # 매도: 상장폐지
            units[j] = basis[j] = mine[j] = shadow[j] = 0.0
            account.remove(j)
        new_year = i == 0 or years[i] != years[i - 1]
        if new_year:
            realized = n_sell = tax_year = 0.0
        if new_year:
            new = {j for j in ranked[years[i]] if not (j in dead_from and stamps[i] >= dead_from[j])}
        if case["매도"] != "A":                                                          # 매도
            if case["매도"] == "B":
                targets = {j for j in account if j not in ranked[years[i]]}
            elif new_year and i > 0:                 # 매도 C: 전년도 마지막 종가로 한 번 정하고 1년간 유지
                targets = {j for j in account if mine[j] * idx[i - 1, j] < shadow[j] * spy_idx[i - 1] * (1 - 1e-12)}
                back = ENTER[case["편입"]](account - targets, new, ranked[years[i]], TOP_N[case["범위"]])
                targets -= back                      # 팔아도 바로 다시 편입될 종목은 유지
            targets &= account
            gain = {j: units[j] * P[i, j] / basis[j] - 1 if basis[j] > 0 else 0.0 for j in targets}
            for j in pick_sell(case["매도방식"], set(targets), gain, new_year, new_year or months[i] != months[i - 1], months[i]):
                if j not in dead_from:                                                   # 가격 없는 종목은 0원에 판 것으로 처리
                    got = units[j] * P[i, j] * (1 - fee)
                    if cost:
                        tax = gains_tax(realized + got - basis[j]) - gains_tax(realized)
                        realized += got - basis[j]
                        tax_year += tax
                        got -= tax
                    cash += got
                    sold[j] += got
                units[j] = basis[j] = mine[j] = shadow[j] = 0.0
                account.remove(j)
                targets.discard(j)
                n_sell += 1
        if new_year:                                                                    # 편입
            waiting = len(targets) if case["매도방식"] == "B" else 0      # 아직 못 판 매도 후보
            account = ENTER[case["편입"]](account, new, ranked[years[i]], TOP_N[case["범위"]] + waiting)
        if buying[i]:                                                                    # 매수
            new, used = fund(case["현금"], cash)
            cash -= used
            flow[i] = new
            kept = (new * (1 - fee - fx) + used * (1 - fee)) / (new + used)              # 비용을 뺀 비율
            for j, money in BUY[case["매수"]](account, new + used, units * np.nan_to_num(P[i]), ranked[years[i]]).items():
                if not P[i, j] > 0:
                    raise SystemExit(f"{days[i].date()} {names[j]} 가격 없음")
                units[j] += money * kept / P[i, j]
                paid[j] += money
                basis[j] += money
                mine[j] += money / idx[i, j]
                shadow[j] += money / spy_idx[i]
        held = np.flatnonzero(units)
        worth = units[held] * P[i, held]
        cash += div.sum()
        received += div
        value[i] = worth.sum() + cash
        if i == len(days) - 1 or years[i + 1] != years[i]:
            k = int(worth.argmax())
            rows.append({"year": years[i], "계좌종목수": len(account), "현금": cash, "매도수": n_sell, "양도세": tax_year, "최대종목": names[held[k]],
                         "최대비중%": worth[k] / worth.sum() * 100, "상위5비중%": np.sort(worth)[-5:].sum() / worth.sum() * 100})
    last_px = np.where(units > 0, P[-1], 0.0)
    hold = pd.DataFrame({"종목": names, "매수금액": paid, "매도금액": sold, "평가금액": units * last_px, "받은배당": received})
    hold = hold[hold["매수금액"] > 0].sort_values("평가금액", ascending=False)
    hold["비중%"] = hold["평가금액"] / hold["평가금액"].sum() * 100
    hold["배수"] = (hold["평가금액"] + hold["매도금액"]) / hold["매수금액"]
    final = liquidate(value[-1] - cash, cash, basis.sum(), realized) if cost else value[-1]
    return pd.Series(value, index=days), pd.Series(flow, index=days), pd.DataFrame(rows).set_index("year"), hold.reset_index(drop=True), final


def liquidate(stocks, cash, basis, realized=0.0):
    """마지막 날 전부 팔아 원화로 바꾸고 양도세를 낸 뒤 남는 돈. basis: 산 금액 (배당금으로 산 것 포함), realized: 그해 이미 실현한 손익"""
    sold = stocks * (1 - COST["수수료"] - COST["환전"])
    tax = gains_tax(realized + sold - basis) - gains_tax(realized)
    return sold + cash * (1 - COST["환전"]) - tax


def spy_run(prices, flow, cost=False):
    """flow(날짜별 새 돈)를 같은 날 SPY 에 넣은 경우. 모인 배당은 매주 매수일에 SPY 를 삼"""
    s = prices["종가"]["SPY"].reindex(flow.index)
    p, f = s.to_numpy(), flow.to_numpy()
    rate = after_tax(prices["배당률"]["SPY"], cost).reindex(flow.index).fillna(0.0).to_numpy()
    fee, fx = (COST["수수료"], COST["환전"]) if cost else (0.0, 0.0)
    units = cash = paid = 0.0
    value = np.zeros(len(p))
    for i, buying in enumerate(buy_days(flow.index)):
        div = units * p[i - 1] * rate[i] if i else 0.0
        if buying:
            units += (f[i] * (1 - fee - fx) + cash * (1 - fee)) / p[i]
            paid, cash = paid + f[i] + cash, 0.0
        cash += div
        value[i] = units * p[i] + cash
    final = liquidate(value[-1] - cash, cash, paid) if cost else value[-1]
    return pd.Series(value, index=flow.index), final


# ---------------------------------------------------------------- 지표
def growth_index(value, flow):
    """적립 영향을 뺀 누적 수익 지수 (첫날 = 1). 적립은 종가에 하므로 그날 수익에는 영향이 없음"""
    g = (value - flow) / value.shift(1)
    g.iloc[0] = 1.0
    return g.cumprod()


def irr(final, flow):
    """매주 넣은 돈이 연 몇 % 로 불어나야 최종 금액이 되는지"""
    yrs = ((flow.index[-1] - flow.index).days / 365.25).to_numpy()
    f, lo, hi = flow.to_numpy(), -0.99, 5.0
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if (f * (1 + mid) ** yrs).sum() < final else (lo, mid)
    return mid * 100


def stats(value, flow, final):
    idx = growth_index(value, flow)
    years = (idx.index[-1] - idx.index[0]).days / 365.25
    dd = idx / idx.cummax() - 1
    return dict(invested=flow.sum(), final=final, irr=irr(final, flow),
                twr=(idx.iloc[-1] ** (1 / years) - 1) * 100, mdd=dd.min() * 100, mdd_date=str(dd.idxmin().date()))


def by_year(value, flow):
    """달력 연도별 수익률 (적립 영향 제외)"""
    e = growth_index(value, flow)
    e = e.groupby(e.index.year).last()
    return (e / e.shift(1).fillna(1.0) - 1) * 100


# ---------------------------------------------------------------- 실행
def main():
    args = sys.argv[1:]
    names = [PICKS.get(a, a) for a in args if not a.startswith("-")] or list(CASES)
    names = [n for a in names for n in ([k for k, c in CASES.items() if c["범위"] == a] if a in TOP_N else [a])]      # A~F: 그 범위 전체
    names = [n for a in names for n in ([f"case{i}" for i in range(int(a.split("-")[0]), int(a.split("-")[1]) + 1)]
                                        if a.replace("-", "", 1).isdigit() and "-" in a else [a])]      # 289-432: 번호 범위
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
    detail = len(names) <= 10                      # 많이 돌릴 때는 자세한 표를 화면에 찍지 않음 (파일에는 저장)
    for name in names:
        case = CASES[name]
        if not detail:
            print(f"{name} 계산 중 ({names.index(name) + 1}/{len(names)})", flush=True)
        if detail:
            print(f"\n===== {name} =====")
        for k, v in case.items() if detail else ():
            print(f"  {k} {v}" + (f": {RULES[k][v]}" if v != "-" else ""))
        for cost in (False, True):
            for first, last in PERIODS:
                for skip in (False, True):
                    v, f, yearly, hold, end = run(case, table, px, first, last, skip, cost)
                    r = stats(v, f, end)
                    sv, send = spy_run(px, f, cost)
                    s = stats(sv, f, send)
                    summary.append({"case": name, **case, "비용": "반영" if cost else "없음", "기간": f"{first}~{last}",
                                    "폐지종목": "제외(참고)" if skip else "전액손실",
                                    "수익률%": r["irr"], "최대낙폭%": r["mdd"], "낙폭저점": r["mdd_date"], "시간가중%": r["twr"],
                                    "매도수": int(yearly["매도수"].sum()), "양도세": yearly["양도세"].sum(),
                                    "투입": r["invested"], "최종": r["final"], "SPY수익률%": s["irr"], "SPY최대낙폭%": s["mdd"],
                                    "SPY시간가중%": s["twr"], "SPY최종": s["final"], "SPY대비배수": r["final"] / s["final"]})
                    if (first, last) == PERIODS[0] and not skip and cost:
                        main_hold = hold
                        out = yearly
                        out["수익률%"], out["SPY%"] = by_year(v, f), by_year(sv, f)
                        out["누적투입"] = f.cumsum().groupby(f.index.year).last()
                        out["평가금액"] = v.groupby(v.index.year).last()
                        out["SPY평가"] = sv.groupby(sv.index.year).last()
                        curve = pd.DataFrame({"누적투입": f.cumsum(), name: v, "SPY": sv})
        mine = pd.DataFrame([r for r in summary if r["case"] == name])
        for label, part in mine.groupby("비용", sort=False) if detail else ():
            print(f"\n[결과: 비용 {label}]\n" + part[["기간", "폐지종목", "수익률%", "최대낙폭%", "낙폭저점", "시간가중%", "매도수", "투입", "최종",
                                                 "SPY대비배수"]].to_string(index=False, float_format=FMT))
            print(f"\n[같은 날 같은 새 돈을 SPY 에 넣은 경우: 비용 {label}]\n" + part[["기간", "폐지종목", "SPY수익률%", "SPY최대낙폭%", "SPY시간가중%", "SPY최종"]]
                  .to_string(index=False, float_format=FMT))
        span = f"{PERIODS[0][0]}~{PERIODS[0][1]}, 폐지 종목 전액손실, 비용 반영(마지막 매도·양도세 전)"
        if detail:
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
            number = {tuple(c.values()): n for n, c in CASES.items()}      # 번호가 바뀌었어도 규칙이 같으면 새 번호로 이어 씀
            old["case"] = [number.get(tuple(r)) for r in old[list(RULES)].to_numpy()]
            old = old[old["case"].notna() & ~old["case"].isin(names)]
            new = pd.concat([old, new]).sort_values("case", key=lambda c: c.str[4:].astype(int), kind="stable")
    new.to_csv(path, index=False, encoding="utf-8-sig")
    print("\n저장: results/")

    first, last = PERIODS[0]                       # 시트에 바로 붙여넣을 표 (탭으로 구분). 파일에는 지금까지 돌린 case 를 모두 담음
    head = ["case", "범위", "편입", "매수 조건", "매도 조건", "매도 방식", "현금", "수익률", "최대 낙폭", "SPY", "PASS"]
    for label, file in (("없음", "table_nocost"), ("반영", "table_cost")):
        part = new[(new["비용"] == label) & (new["기간"] == f"{first}~{last}") & (new["폐지종목"] == "전액손실")]
        sheet = pd.DataFrame([[r["case"], *(r[k] for k in RULES), *(f"{r[k]:.2f}%" for k in ("수익률%", "최대낙폭%", "SPY수익률%")),
                               "O" if r["수익률%"] > r["SPY수익률%"] else "X"] for r in part.to_dict("records")], columns=head)
        sheet.to_csv(f"results/{file}.csv", index=False, encoding="utf-8-sig")
        print(f"\n[요약: 비용 {label}, {first}~{last}, 폐지 종목 전액손실]")
        print("\t".join(["", *head[1:]]))
        for row in sheet[sheet["case"].isin(names)].to_numpy():
            print("\t".join(row))


if __name__ == "__main__":
    main()
