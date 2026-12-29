"""
시가총액 상위 N종목 적립식 (기본 10)

규칙
1. 매년 초, 전년도 말 시가총액 순위로 빈 자리만큼 상위 종목부터 편입 (최대 MAX_HOLDINGS)
2. 매주 첫 거래일에 50달러를 그 시점 평가금액이 가장 작은 5종목에 10달러씩 매수
   (보유 종목이 5개보다 적으면 보유 종목에 50달러를 똑같이 나눔. WEEKLY_PICK="all" 이면 전 종목 균등)
3. 매도 (설정)
   YEAREND_SPY_SELL=True (기본): 연말에 그 종목의 내 수익률이 SPY보다 낮으면 매도 (SELL_BASIS)
      내 수익률 비교 = 그 종목에 넣은 돈을 같은 날 같은 금액으로 SPY에 넣었을 때(그림자 SPY)와 연말 평가금액 비교
   YEAREND_SPY_SELL=False: 연말 매도 없음 (첫해 상위 N종목을 끝까지 보유하는 기준선)
   YEAREND_REPLACE=True: 연말에 새 순위 상위 N에서 밀려난 종목만 매도 (순위 교체 기준선)
   WEEKLY_LOSS_SELL=True: 매주 누적 손실이 가장 큰 1종목 매도 (이전 규칙)
4. 매도 대금은 다음 매수 시점(연말 매도는 다음 해 첫 주)에 보유 종목 전체에 동일 금액으로 매수
5. 연초에 시가총액 순위 위에서부터 빈 자리를 채움
   (주중 채움은 WEEKLY_LOSS_SELL=True 일 때만 일어남)
6. 판 종목의 재편입
   ALLOW_READD=True, READD_BAN_YEARS=0 (기본): 연말에 판 종목도 여전히 상위 N위면 다음 해 첫 주에 다시 편입됨.
      이때 누적 비교(그림자 SPY)는 0에서 새로 시작함
   READD_BAN_YEARS=1: 판 다음 1년 동안 편입 금지, 그 자리는 다음 순위로 채움
   ALLOW_READD=False: 한 번 판 종목은 영구 제외

시가총액 순위 (공개 자료)
- 매년 말 S&P 500 시가총액 상위 20 목록을 공개 자료에서 옮겨 적은 표(TOP20)를 사용
  출처: finhacker.cz "20 Largest S&P 500 Companies by Market Cap (1989–2026)"
  (예: 2010년 말 1위 엑슨모빌 3,687억 달러, 2위 애플 2,959억 달러)
- t년 초 순위 = t-1년 말 목록. 상위 MAX_HOLDINGS 개 편입, 빈 자리는 20위까지 다음 순위로 채움
- 20위까지만 있으므로, 판 종목이 많아 20위까지 다 쓰면 그해 남은 빈 자리는 다음 해 초까지 비어 있음
- Alphabet → GOOGL, Berkshire → BRK-B, Facebook/Meta → META

단독 실행 파일: TOP20 표에 나오는 종목과 SPY 가격만 내려받음 (캐시 mcap_prices.pkl)
필요 패키지: pip install yfinance pandas numpy
"""

import numpy as np
import pandas as pd
import yfinance as yf
import os

# ===================== 설정 =====================
FIRST_YEAR = 2000            # 시작 연도 (1999~2025 가능. 순위는 전년도 말 목록 사용)
LAST_YEAR = 2010             # 끝 연도 (2011~2025 기간은 FIRST_YEAR=2011, LAST_YEAR=2025)
MISSING_MODE = "zero"        # 가격이 없는 상장폐지 종목 (티커 끝에 * 표시) 처리
#   "zero": 순위대로 편입하되 넣은 돈은 전부 손실로 처리, 연말에 0원에 매도, 다시 편입하지 않음 (보수적, 최악 가정)
#   "skip": 후보에서 빼고 다음 순위로 채움 (낙관적. 실제로 샀을 종목을 피하는 효과)
WEEKLY_AMOUNT = 50.0
MAX_HOLDINGS = 5
WEEKLY_PICK = "lowest_value"  # 주간 적립 대상: "lowest_value" = 평가금액 가장 작은 N_PICK 종목 / "all" = 전 종목
N_PICK = 5                  # lowest_value 모드: 매주 50달러를 나눌 종목 수 (보유가 더 적으면 보유 전 종목)
WEEKLY_LOSS_SELL = False    # True: 매주 누적 손실 최하위 1종목 매도 (이전 규칙)
MIN_PRICE = 5.0
REFILL = "immediate"
ALLOW_READD = True
READD_BAN_YEARS = 0         # 연말에 판 종목을 다시 편입하지 않는 햇수 (0 = 바로 재편입 가능)
COST_PCT = 0.3

TOP20 = {  # 연말 기준 S&P 500 시가총액 상위 20 (십억 달러). 출처: finhacker.cz '20 Largest S&P 500 Companies by Market Cap'
    # 1998~2009 추가. 티커 끝 * = 상장폐지/합병으로 yfinance 가격 없음:
    #   LU* 루슨트, T_OLD* 옛 AT&T Corp, WCOM* MCI월드컴, AOL* AOL(타임워너), DELL* 델(2013 비상장화),
    #   EMC* EMC, RDS* 로열더치, TYC* 타이코.  T = SBC커뮤니케이션즈(현 AT&T), MO = 필립모리스(현 알트리아)
    1998: [('MSFT', 345.83), ('GE', 333.31), ('INTC', 197.71), ('WMT', 181.07), ('XOM', 177.77), ('MRK', 175.68), ('IBM', 170.16), ('KO', 165.16), ('PFE', 162.23), ('CSCO', 146.85), ('LU*', 144.97), ('BMY', 132.94), ('T_OLD*', 132.83), ('WCOM*', 131.55), ('MO', 130.25), ('PG', 121.15), ('JNJ', 112.79), ('C', 112.19), ('T', 104.9), ('BAC', 104.06)],
    1999: [('MSFT', 602.43), ('GE', 507.22), ('CSCO', 366.41), ('WMT', 307.88), ('XOM', 278.2), ('INTC', 275.0), ('LU*', 235.64), ('IBM', 194.45), ('C', 187.53), ('AOL*', 169.63), ('AIG', 167.36), ('T', 166.3), ('T_OLD*', 162.36), ('ORCL', 159.59), ('HD', 158.29), ('MRK', 157.05), ('WCOM*', 150.61), ('PG', 144.03), ('KO', 143.88), ('DELL*', 130.8)],
    2000: [('GE', 475.03), ('XOM', 302.22), ('PFE', 290.22), ('CSCO', 275.29), ('C', 256.45), ('WMT', 237.31), ('MSFT', 231.32), ('AIG', 228.22), ('MRK', 215.92), ('INTC', 202.3), ('ORCL', 162.66), ('T', 161.63), ('KO', 151.12), ('IBM', 149.12), ('JNJ', 146.09), ('EMC*', 145.5), ('BMY', 144.58), ('VZ', 135.31), ('RDS*', 129.86), ('HD', 106.06)],
    2001: [('GE', 397.89), ('MSFT', 356.81), ('XOM', 268.83), ('C', 259.71), ('WMT', 256.5), ('PFE', 250.53), ('INTC', 211.09), ('IBM', 208.37), ('AIG', 207.43), ('JNJ', 180.14), ('AOL*', 142.1), ('MRK', 133.75), ('CSCO', 132.84), ('T', 131.67), ('VZ', 128.83), ('HD', 119.53), ('TYC*', 117.58), ('KO', 117.25), ('RDS*', 103.01), ('PG', 102.52)],
    2002: [('MSFT', 276.41), ('GE', 242.31), ('XOM', 235.11), ('WMT', 222.95), ('PFE', 188.38), ('C', 177.95), ('JNJ', 159.55), ('AIG', 150.91), ('IBM', 130.98), ('MRK', 127.12), ('PG', 111.66), ('KO', 108.68), ('VZ', 106.01), ('BAC', 104.13), ('INTC', 103.15), ('CSCO', 94.65), ('T', 90.01), ('MO', 83.84), ('WFC', 79.3), ('PEP', 72.92)],
    2003: [('GE', 311.07), ('MSFT', 295.94), ('XOM', 271.0), ('PFE', 269.62), ('C', 250.4), ('WMT', 229.58), ('INTC', 209.35), ('AIG', 172.85), ('CSCO', 167.27), ('IBM', 159.45), ('JNJ', 153.33), ('PG', 129.52), ('KO', 124.41), ('BAC', 119.5), ('MO', 110.54), ('MRK', 102.79), ('WFC', 99.64), ('VZ', 96.88), ('CVX', 92.35), ('T', 86.31)],
    2004: [('GE', 385.88), ('XOM', 330.69), ('MSFT', 290.49), ('C', 250.04), ('WMT', 223.69), ('PFE', 202.51), ('BAC', 189.8), ('JNJ', 188.21), ('AIG', 171.04), ('IBM', 164.11), ('INTC', 147.9), ('PG', 139.72), ('JPM', 138.97), ('CSCO', 127.22), ('MO', 125.41), ('VZ', 112.17), ('CVX', 111.25), ('WFC', 105.15), ('DELL*', 103.7), ('KO', 100.75)],
    2005: [('GE', 370.34), ('XOM', 349.51), ('MSFT', 278.36), ('C', 245.51), ('WMT', 194.85), ('PG', 190.37), ('BAC', 185.34), ('JNJ', 178.79), ('AIG', 177.1), ('PFE', 171.9), ('MO', 155.59), ('INTC', 150.48), ('JPM', 138.88), ('IBM', 129.84), ('CVX', 127.45), ('CSCO', 105.16), ('WFC', 105.07), ('PEP', 98.03), ('AMGN', 97.34), ('KO', 95.9)],
    2006: [('XOM', 446.94), ('GE', 383.56), ('MSFT', 293.54), ('C', 273.69), ('BAC', 239.76), ('T', 223.04), ('PG', 203.66), ('WMT', 192.48), ('JNJ', 191.42), ('PFE', 186.75), ('AIG', 186.3), ('MO', 179.87), ('JPM', 167.55), ('CSCO', 165.97), ('CVX', 160.29), ('IBM', 146.34), ('GOOGL', 141.13), ('WFC', 120.05), ('COP', 118.41), ('INTC', 116.76)],
    2007: [('XOM', 511.89), ('GE', 374.64), ('MSFT', 333.05), ('T', 252.05), ('PG', 228.02), ('GOOGL', 216.54), ('CVX', 197.06), ('JNJ', 190.88), ('WMT', 190.34), ('BAC', 183.13), ('AAPL', 173.42), ('CSCO', 164.23), ('MO', 159.2), ('INTC', 155.88), ('PFE', 155.24), ('IBM', 148.96), ('AIG', 147.86), ('C', 146.64), ('JPM', 146.62), ('KO', 141.82)],
    2008: [('XOM', 406.07), ('WMT', 219.9), ('PG', 184.58), ('MSFT', 172.93), ('T', 167.95), ('JNJ', 166.0), ('GE', 161.28), ('CVX', 150.29), ('WFC', 124.66), ('PFE', 119.42), ('JPM', 117.68), ('IBM', 113.07), ('KO', 104.73), ('GOOGL', 96.93), ('VZ', 96.29), ('CSCO', 95.44), ('ORCL', 89.47), ('PM', 88.02), ('HPQ', 87.68), ('PEP', 85.06)],
    2009: [('XOM', 323.72), ('MSFT', 270.64), ('WMT', 203.66), ('GOOGL', 196.9), ('AAPL', 189.8), ('JNJ', 177.71), ('PG', 177.14), ('IBM', 171.95), ('T', 165.41), ('JPM', 164.01), ('GE', 161.1), ('CVX', 154.46), ('PFE', 146.78), ('WFC', 139.77), ('CSCO', 137.72), ('KO', 132.08), ('BAC', 130.28), ('ORCL', 122.93), ('HPQ', 121.78), ('MRK', 113.57)],
    2010: [('XOM', 368.71), ('AAPL', 295.89), ('MSFT', 238.78), ('BRK-B', 198.05), ('GE', 194.87), ('WMT', 192.1), ('GOOGL', 190.13), ('CVX', 183.63), ('IBM', 182.33), ('PG', 180.07), ('T', 173.64), ('JNJ', 169.86), ('JPM', 165.83), ('WFC', 162.66), ('ORCL', 158.14), ('KO', 152.72), ('PFE', 140.25), ('C', 137.41), ('BAC', 134.54), ('INTC', 117.31)],
    2011: [('XOM', 406.27), ('AAPL', 376.4), ('MSFT', 218.38), ('IBM', 216.72), ('CVX', 211.89), ('GOOGL', 209.41), ('WMT', 204.66), ('GE', 189.08), ('BRK-B', 188.92), ('PG', 183.54), ('T', 179.2), ('JNJ', 179.09), ('PFE', 166.35), ('KO', 158.92), ('WFC', 145.34), ('PM', 136.32), ('ORCL', 128.91), ('JPM', 126.34), ('INTC', 123.48), ('MRK', 114.91)],
    2012: [('AAPL', 500.61), ('XOM', 394.61), ('GOOGL', 231.57), ('WMT', 228.24), ('MSFT', 224.8), ('BRK-B', 222.45), ('GE', 220.11), ('IBM', 218.9), ('CVX', 211.65), ('JNJ', 194.27), ('T', 191.47), ('PG', 185.63), ('PFE', 184.65), ('WFC', 179.93), ('JPM', 167.14), ('KO', 162.59), ('ORCL', 157.75), ('PM', 139.73), ('BAC', 125.13), ('MRK', 124.46)],
    2013: [('AAPL', 504.79), ('XOM', 442.09), ('GOOGL', 374.79), ('MSFT', 312.3), ('BRK-B', 292.6), ('GE', 283.59), ('JNJ', 258.42), ('WMT', 254.62), ('CVX', 240.22), ('WFC', 239.15), ('PG', 221.29), ('JPM', 219.84), ('IBM', 203.67), ('PFE', 198.52), ('T', 185.22), ('AMZN', 182.54), ('KO', 182.42), ('ORCL', 172.07), ('BAC', 166.07), ('C', 158.05)],
    2014: [('AAPL', 647.36), ('XOM', 391.48), ('MSFT', 382.88), ('BRK-B', 369.6), ('GOOGL', 359.98), ('JNJ', 292.7), ('WFC', 284.39), ('WMT', 276.81), ('GE', 253.77), ('PG', 246.14), ('JPM', 233.94), ('META', 217.51), ('CVX', 212.07), ('ORCL', 197.48), ('PFE', 196.27), ('VZ', 194.12), ('BAC', 188.14), ('KO', 184.93), ('INTC', 175.46), ('T', 174.23)],
    2015: [('AAPL', 586.86), ('GOOGL', 535.06), ('MSFT', 443.17), ('XOM', 324.5), ('BRK-B', 324.44), ('AMZN', 316.83), ('GE', 314.9), ('META', 295.98), ('JNJ', 284.22), ('WFC', 277.66), ('JPM', 243.07), ('PG', 216.04), ('T', 211.69), ('PFE', 199.26), ('WMT', 196.27), ('VZ', 188.06), ('V', 187.97), ('KO', 186.83), ('BAC', 175.24), ('DIS', 173.72)],
    2016: [('AAPL', 617.59), ('GOOGL', 546.19), ('MSFT', 483.16), ('BRK-B', 401.94), ('XOM', 374.28), ('AMZN', 356.31), ('META', 331.59), ('JNJ', 313.43), ('JPM', 308.77), ('GE', 279.55), ('WFC', 276.78), ('T', 261.18), ('PG', 225.0), ('BAC', 223.32), ('CVX', 222.19), ('VZ', 217.61), ('WMT', 212.42), ('PFE', 197.1), ('V', 181.96), ('KO', 178.82)],
    2017: [('AAPL', 868.87), ('GOOGL', 731.9), ('MSFT', 659.91), ('AMZN', 563.54), ('META', 512.76), ('BRK-B', 488.67), ('JNJ', 375.36), ('JPM', 371.05), ('XOM', 354.39), ('BAC', 307.91), ('WFC', 298.75), ('WMT', 292.54), ('V', 257.94), ('T', 238.68), ('CVX', 237.78), ('PG', 233.1), ('HD', 221.32), ('INTC', 216.03), ('VZ', 215.92), ('PFE', 215.9)],
    2018: [('MSFT', 779.67), ('AAPL', 748.54), ('AMZN', 734.42), ('GOOGL', 726.73), ('BRK-B', 502.52), ('META', 376.72), ('JNJ', 346.11), ('JPM', 324.63), ('V', 290.88), ('XOM', 288.7), ('WMT', 270.63), ('PFE', 252.32), ('BAC', 241.82), ('UNH', 239.66), ('VZ', 232.3), ('PG', 229.01), ('WFC', 216.91), ('INTC', 214.19), ('CVX', 207.87), ('T', 207.71)],
    2019: [('AAPL', 1305.0), ('MSFT', 1203.0), ('GOOGL', 923.77), ('AMZN', 916.15), ('META', 585.32), ('BRK-B', 553.65), ('JPM', 437.23), ('V', 405.19), ('JNJ', 383.91), ('WMT', 337.17), ('BAC', 316.81), ('PG', 311.48), ('MA', 301.24), ('XOM', 295.25), ('T', 285.48), ('UNH', 278.52), ('DIS', 260.68), ('INTC', 260.35), ('VZ', 253.94), ('HD', 238.22)],
    2020: [('AAPL', 2256.0), ('MSFT', 1682.0), ('AMZN', 1634.0), ('GOOGL', 1186.0), ('META', 778.04), ('TSLA', 677.44), ('BRK-B', 542.56), ('V', 466.7), ('JNJ', 414.31), ('WMT', 407.84), ('JPM', 387.34), ('MA', 355.84), ('PG', 345.01), ('UNH', 332.73), ('DIS', 328.02), ('NVDA', 323.24), ('HD', 285.97), ('PYPL', 274.41), ('BAC', 262.21), ('VZ', 243.11)],
    2021: [('AAPL', 2913.0), ('MSFT', 2525.0), ('GOOGL', 1923.0), ('AMZN', 1691.0), ('TSLA', 1061.0), ('META', 935.64), ('NVDA', 735.86), ('BRK-B', 669.11), ('UNH', 472.94), ('JPM', 467.97), ('V', 456.88), ('JNJ', 450.36), ('HD', 433.37), ('WMT', 401.35), ('PG', 395.86), ('BAC', 364.11), ('MA', 353.05), ('PFE', 331.44), ('DIS', 281.54), ('AVGO', 274.73)],
    2022: [('AAPL', 2067.0), ('MSFT', 1788.0), ('GOOGL', 1142.0), ('AMZN', 856.94), ('BRK-B', 680.8), ('UNH', 495.37), ('JNJ', 461.85), ('XOM', 454.25), ('V', 429.27), ('JPM', 393.34), ('TSLA', 388.97), ('WMT', 382.38), ('NVDA', 359.5), ('PG', 359.15), ('LLY', 347.61), ('CVX', 347.07), ('MA', 334.33), ('HD', 321.92), ('META', 319.09), ('PFE', 287.63)],
    2023: [('AAPL', 2994.0), ('MSFT', 2795.0), ('GOOGL', 1748.0), ('AMZN', 1570.0), ('NVDA', 1223.0), ('META', 909.63), ('TSLA', 789.9), ('BRK-B', 776.39), ('LLY', 553.37), ('V', 525.22), ('AVGO', 522.56), ('JPM', 491.76), ('UNH', 486.95), ('WMT', 424.43), ('MA', 399.97), ('XOM', 396.21), ('JNJ', 377.32), ('PG', 345.38), ('HD', 344.91), ('COST', 292.9)],
    2024: [('AAPL', 3785.0), ('NVDA', 3289.0), ('MSFT', 3134.0), ('GOOGL', 2317.0), ('AMZN', 2307.0), ('META', 1478.0), ('TSLA', 1296.0), ('AVGO', 1087.0), ('BRK-B', 978.31), ('LLY', 732.87), ('WMT', 725.82), ('JPM', 674.87), ('V', 618.49), ('MA', 483.3), ('XOM', 472.78), ('ORCL', 466.08), ('UNH', 465.54), ('COST', 406.73), ('PG', 394.82), ('HD', 386.41)],
}
YEAREND_SPY_SELL = True     # 연말에 SPY보다 못한 종목 매도 (비교 방식은 SELL_BASIS)
YEAREND_REPLACE = False     # True: 연말에 새 상위 N위 밖으로 밀려난 종목 매도 (YEAREND_SPY_SELL=False 와 함께 사용)
SELL_BASIS = "my_cum"       # 연말 SPY 비교 방식
#   "my_year": 그해 내 수익률. 연초 평가금액 + 그해 매수금액으로 같은 날 같은 금액을 SPY에 넣었다고 보고
#              연말 평가금액을 비교 (종목 < SPY 그림자면 매도)
#   "my_cum" : 편입 이후 누적 내 수익률. 편입 후 이 종목에 넣은 모든 돈을 같은 날 SPY에 넣었다고 보고 비교
#   "price"  : 이전 방식. 종목 주가 수익률(전년 말→그해 말) vs SPY 주가 수익률
TAX = False                 # True: 해외주식 양도세를 매년 말 매도 대금에서 차감 (근사치, 아래 참고)
TAX_RATE = 0.22             #   지방소득세 포함
TAX_DEDUCTION_KRW = 2_500_000
KRW_PER_USD = 1350.0        #   고정 환율 가정. 실제 세금은 결제일 환율로 계산하므로 차이가 남
#   평균 매입가 기준, 같은 해 손익 통산, 손실 이월 없음. 실제 납부는 다음 해 5월이지만 연말에 낸 것으로 처리.
#   배당소득세와 상장폐지 종목의 손실 공제는 반영하지 않음
OUT_TAG = ""                # 결과 CSV 파일 이름 뒤에 붙일 이름
# 아래는 rank_dca 구조와의 호환용 (사용 안 함)
CAP_SPLIT = False
MAX_PRIOR_RETURN = None
RANK_YEARS = 1
RANK_METHOD = "cagr"
TOP_N = 500
# ================================================


PRICE_CACHE = "mcap_prices.pkl"


def year_end_prices(prices):
    """각 연도 마지막 거래일 종가 (연말 근처 5거래일 이내 거래 없으면 NaN)"""
    last_days = prices.groupby(prices.index.year).apply(lambda d: d.index[-1])
    ye = prices.ffill(limit=5).loc[last_days.values]
    ye.index = last_days.index
    return ye


def _download(tickers):
    data = yf.download(tickers, start="1998-11-01", auto_adjust=True, progress=False, threads=True)["Close"]
    if isinstance(data, pd.Series):
        data = data.to_frame(tickers[0])
    return data.reindex(columns=tickers)


def download_prices():
    """가격 캐시. 캐시에 비어 있는 종목(다운로드 실패)은 다시 받고, 끝내 못 받으면 경고"""
    tickers = sorted({t for lst in TOP20.values() for t, _ in lst if not t.endswith('*')}) + ["SPY"]
    data = None
    if os.path.exists(PRICE_CACHE):
        cached = pd.read_pickle(PRICE_CACHE)
        if len(cached) and cached.index[-1] >= pd.Timestamp(f"{LAST_YEAR}-12-24"):
            print(f"캐시 사용: {PRICE_CACHE}")
            data = cached.reindex(columns=tickers)
    changed = data is None
    if data is None:
        print(f"다운로드: {len(tickers) - 1}종목 + SPY")
        data = _download(tickers)
    empty = [t for t in tickers if data[t].dropna().empty]
    if empty:
        print(f"  가격이 비어 있어 다시 받음: {empty}")
        for t in empty:
            got = _download([t])[t].dropna()
            if len(got):
                data = data.reindex(data.index.union(got.index))
                data[t] = got
                changed = True
    empty = [t for t in tickers if data[t].dropna().empty]
    if "SPY" in empty:
        raise RuntimeError("SPY 가격을 받지 못했습니다. 잠시 뒤 다시 실행하세요.")
    if empty:
        print(f"  [경고] 가격 없음: {empty} → 후보에서 빠지므로 다른 실행 결과와 비교하면 안 됨")
    if changed:
        data.to_pickle(PRICE_CACHE)
    return data


def load():
    allp = download_prices()
    spy = allp["SPY"].dropna()
    prices = allp.drop(columns=["SPY"]).dropna(how="all")
    prices = prices.dropna(axis=1, how="all")
    if MISSING_MODE == "zero":           # 가격 없는 종목: 가격 1.0 고정 열 (넣은 돈은 시뮬레이션에서 0으로 만듦)
        for t in sorted({t for lst in TOP20.values() for t, _ in lst if t.endswith('*')}):
            prices[t] = 1.0
    spy = spy.reindex(prices.index.union(spy.index)).ffill()
    return dict(prices=prices, filled=prices.ffill(),
                ye_sel=year_end_prices(prices),
                ye_full=prices.ffill().groupby(prices.index.year).last(),
                last_valid=prices.apply(lambda s: s.last_valid_index()),
                spy=spy.reindex(prices.index).ffill(),
                spy_ye=spy.groupby(spy.index.year).last())


def xirr(dates, flows):
    t0 = dates[0]
    yrs = np.array([(d - t0).days / 365.25 for d in dates])
    f = np.array(flows)
    lo, hi = -0.99, 2.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if (f / (1 + mid) ** yrs).sum() > 0:
            lo = mid
        else:
            hi = mid
    return mid * 100


def max_drawdown(idx):
    a = np.asarray(idx)
    return (a / np.maximum.accumulate(a) - 1).min() * 100


def liquidation_value(value, basis, half):
    """마지막에 전부 팔고 양도세까지 낸 뒤 남는 돈 (기본공제 1회 적용)"""
    net = value * (1 - half)
    gain = net - basis
    return net - max(gain - TAX_DEDUCTION_KRW / KRW_PER_USD, 0.0) * TAX_RATE


def main():
    D = load()
    prices, filled, ye_sel, ye_full, last_valid, spy, spy_ye = (
        D["prices"], D["filled"], D["ye_sel"], D["ye_full"], D["last_valid"], D["spy"], D["spy_ye"])
    half = COST_PCT / 2 / 100

    shares, entry_px, bucket, entry_year = {}, {}, {}, {}
    spy_u = {}                       # 종목별 그림자 SPY 주식수 (그 종목에 넣은 돈을 SPY에 넣었다면)
    top_list = []
    removed = set()
    sold_year = {}                   # 연말에 마지막으로 판 해 (READD_BAN_YEARS 용)
    basis = {}                       # 종목별 매입 원가 (세금 계산용)
    tax_paid = 0.0
    never = set()                    # 다시 편입하지 않을 종목 (가격 없는 상장폐지 종목)
    dead_lost = {}                   # 상장폐지 종목별 손실 금액
    cash = 0.0
    spy_shares, invested = 0.0, 0.0
    flow_dates, flow_amts = [], []
    tw, spy_tw = [1.0], [1.0]
    prev_val = prev_spy = 0.0
    rows, entries_log = [], []

    for y in range(FIRST_YEAR, LAST_YEAR + 1):
        # ---- 1. 전년도 말 시가총액 순위 (공개 자료 표) ----
        ok = lambda t: t in prices.columns and pd.notna(ye_full.loc[y - 1, t]) if y - 1 in ye_full.index else False
        lst = [(t, m) for t, m in TOP20[y - 1] if ok(t)]
        missing = [t for t, _ in TOP20[y - 1] if not ok(t)]
        if missing:
            print(f"{y}: 가격 데이터에 없는 종목 제외 {missing}")
        dead_now = [t for t, _ in lst if t.endswith("*")]
        keep = [t for t, _ in lst]
        r1 = pd.Series(dict(lst))                         # 시가총액 (십억 달러), 순위 순서 유지
        top_list.append({"year": y, **{f"{k + 1}위": f"{t}({m:.0f})" for k, (t, m) in enumerate(lst[:MAX_HOLDINGS])}})
        ranking = [t for t in keep
                   if t not in shares and (ALLOW_READD or t not in removed) and t not in never
                   and not (t in sold_year and y - sold_year[t] <= READD_BAN_YEARS)]
        n_beat_spy = len(r1)
        if y == FIRST_YEAR:
            pass

        if MAX_HOLDINGS is None:                      # 제한 없음: 조건 충족 종목 전부 편입
            new = list(ranking)
            if CAP_SPLIT:
                large = set(D["lc"].large_universe(ye_sel, D["adv"], D["days"], y - 1).index)
                for t in new:
                    bucket[t] = "L" if t in large else "S"
            rank = {"L": [], "S": [], "A": []}
        elif CAP_SPLIT:
            slots = max(MAX_HOLDINGS - len(shares), 0)
            large = set(D["lc"].large_universe(ye_sel, D["adv"], D["days"], y - 1).index)
            rank = {"L": [t for t in ranking if t in large], "S": [t for t in ranking if t not in large]}
            kL = min((slots + 1) // 2, len(rank["L"]))
            kS = min(slots - kL, len(rank["S"]))
            kL = min(slots - kS, len(rank["L"]))
            new = rank["L"][:kL] + rank["S"][:kS]
            for t in rank["L"][:kL]:
                bucket[t] = "L"
            for t in rank["S"][:kS]:
                bucket[t] = "S"
            rank["L"], rank["S"] = rank["L"][kL:], rank["S"][kS:]
        else:
            slots = max(MAX_HOLDINGS - len(shares), 0)
            rank = {"A": ranking[slots:]}
            new = ranking[:slots]
        turn = 0
        for t in new:
            shares[t] = 0.0
            entry_year[t] = y
            entry_px[t] = ye_full.loc[y - 1, t]
            spy_u[t] = 0.0
            basis[t] = 0.0
            entries_log.append({"year": y, "ticker": t, "mcap_bn": r1[t], "rank": keep.index(t) + 1, "how": "연초",
                                "bucket": bucket.get(t, "A")})

        days = prices.index[prices.index.year == y]
        H = list(shares)
        P = filled.loc[days, H].to_numpy()
        sh = np.array([shares[t] for t in H], dtype=float)
        e_px = np.array([entry_px[t] for t in H], dtype=float)
        if SELL_BASIS == "my_year":       # 연초 평가금액으로 그림자 SPY 다시 시작
            su = np.array([shares[t] * ye_full.loc[y - 1, t] / spy_ye.loc[y - 1] if shares[t] > 0 else 0.0
                           for t in H], dtype=float)
        else:
            su = np.array([spy_u.get(t, 0.0) for t in H], dtype=float)
        bs = np.array([basis.get(t, 0.0) for t in H], dtype=float)
        gain_year = 0.0                   # 그해 실현 손익
        active = np.ones(len(H), dtype=bool)
        week = days.isocalendar().week.to_numpy()
        n_sold = n_refill = 0
        sold_amt_year = 0.0

        for i, d in enumerate(days):
            px = P[i]
            flow = 0.0
            if i == 0 or week[i] != week[i - 1]:
                # ---- 3. 매도: 누적 수익률 마이너스 중 최저 1종목 ----
                cum = px / e_px - 1
                elig = active & (cum < 0) & ~np.isnan(px)
                if WEEKLY_LOSS_SELL and elig.any():
                    j = np.where(elig)[0][np.argmin(cum[elig])]
                    amt_sold = sh[j] * px[j]
                    cash += amt_sold * (1 - half)
                    sold_amt_year += amt_sold
                    gain_year += amt_sold * (1 - half) - bs[j]
                    bs[j] = 0.0
                    sh[j] = 0.0
                    active[j] = False
                    removed.add(H[j])
                    n_sold += 1
                    # 빈 자리 바로 채우기
                    order_b = ((["L", "S"] if turn % 2 == 0 else ["S", "L"]) if CAP_SPLIT and MAX_HOLDINGS else ["A"])
                    while REFILL == "immediate" and any(rank[b] for b in order_b):
                        b = next(b for b in order_b if rank[b])
                        t_new = rank[b].pop(0)
                        col = filled.loc[days, t_new].to_numpy()
                        if np.isnan(col[i]):
                            continue
                        H.append(t_new)
                        P = np.column_stack([P, col])
                        sh = np.append(sh, 0.0)
                        e_px = np.append(e_px, col[i])
                        su = np.append(su, 0.0)
                        bs = np.append(bs, 0.0)
                        active = np.append(active, True)
                        px = P[i]
                        shares[t_new] = 0.0
                        entry_year[t_new] = y
                        entry_px[t_new] = col[i]
                        entries_log.append({"year": y, "ticker": t_new, "mcap_bn": r1[t_new], "rank": keep.index(t_new) + 1,
                                            "how": "주중", "bucket": b})
                        if CAP_SPLIT:
                            bucket[t_new] = b
                        turn += 1
                        n_refill += 1
                        break
                act = np.where(active & ~np.isnan(px))[0]
                # ---- 4. 매도 대금 동일 금액 배분 ----
                if cash > 0 and len(act):
                    sh[act] += cash / len(act) * (1 - half) / px[act]
                    su[act] += cash / len(act) / spy.loc[d]
                    bs[act] += cash / len(act)
                    cash = 0.0
                # ---- 2. 주간 적립 ----
                if len(act):
                    if WEEKLY_PICK == "lowest_value":      # 평가금액이 가장 작은 N_PICK 종목에 똑같이
                        k = min(N_PICK, len(act))
                        pos_val = np.nan_to_num(sh[act] * px[act])
                        tgt = act[np.argsort(pos_val, kind="stable")[:k]]
                    else:                                  # 보유 전 종목에 똑같이
                        tgt = act
                    sh[tgt] += WEEKLY_AMOUNT / len(tgt) * (1 - half) / px[tgt]
                    su[tgt] += WEEKLY_AMOUNT / len(tgt) / spy.loc[d]
                    bs[tgt] += WEEKLY_AMOUNT / len(tgt)
                    spy_shares += WEEKLY_AMOUNT / spy.loc[d]
                    invested += WEEKLY_AMOUNT
                    flow = WEEKLY_AMOUNT
                    flow_dates.append(d)
                    flow_amts.append(-WEEKLY_AMOUNT)
                # 가격 없는 상장폐지 종목에 들어간 돈은 손실 처리
                for j, t in enumerate(H):
                    if t.endswith("*") and sh[j] > 0:
                        dead_lost[t] = dead_lost.get(t, 0.0) + sh[j] * px[j]
                        sh[j] = 0.0
            val = float(np.nansum(sh * px)) + cash
            spy_val = spy_shares * spy.loc[d]
            if prev_val + flow > 0:
                tw.append(tw[-1] * val / (prev_val + flow))
                spy_tw.append(spy_tw[-1] * spy_val / (prev_spy + flow))
            prev_val, prev_spy = val, spy_val

        # 연말 정리: 주중 매도 종목 제거, 거래 끊긴 종목 매도
        for j, t in enumerate(H):
            if not active[j]:
                shares.pop(t, None)
                entry_px.pop(t, None)
                bucket.pop(t, None)
            else:
                shares[t] = sh[j]
                spy_u[t] = su[j]
                basis[t] = bs[j]
        for t in list(shares):
            if last_valid[t] < pd.Timestamp(f"{y}-12-01"):
                got = shares.pop(t) * ye_full.loc[y, t] * (1 - half)
                cash += got
                gain_year += got - basis.pop(t, 0.0)
                entry_px.pop(t, None)
                removed.add(t)
        # 5. 연말: 그해 수익률이 SPY보다 낮으면 매도
        n_ye_sell, ye_sell_amt = 0, 0.0
        if YEAREND_REPLACE and y in TOP20:                 # 연말 새 순위 (다음 해 초 편입에 쓰는 것과 같은 목록)
            top_next = [t for t, _ in TOP20[y] if t in ye_full.columns and pd.notna(ye_full.loc[y, t])
                        and t not in never][:MAX_HOLDINGS]
        else:
            top_next = None
        if YEAREND_SPY_SELL or top_next is not None:
            spy_y = spy_ye.loc[y] / spy_ye.loc[y - 1] - 1
            for t in list(shares):
                if t.endswith("*"):                        # 아래에서 0원으로 정리
                    continue
                if not YEAREND_SPY_SELL:
                    lag = False
                elif SELL_BASIS == "price":
                    start = entry_px[t] if entry_year.get(t) == y else ye_full.loc[y - 1, t]
                    lag = ye_full.loc[y, t] / start - 1 < spy_y
                else:
                    my_val = shares[t] * ye_full.loc[y, t]
                    shadow = spy_u.get(t, 0.0) * spy_ye.loc[y]
                    lag = shadow > 0 and my_val < shadow
                if top_next is not None and t not in top_next:
                    lag = True
                if lag:
                    amt = shares.pop(t) * ye_full.loc[y, t]
                    cash += amt * (1 - half)
                    ye_sell_amt += amt
                    gain_year += amt * (1 - half) - basis.pop(t, 0.0)
                    sold_year[t] = y
                    for dct in (entry_px, bucket, entry_year, spy_u):
                        dct.pop(t, None)
                    removed.add(t)
                    n_ye_sell += 1
        for t in [t for t in shares if t.endswith("*")]:   # 가격 없는 종목: 연말 0원 매도, 재편입 금지
            shares.pop(t)
            for dct in (entry_px, bucket, entry_year, spy_u, basis):
                dct.pop(t, None)
            removed.add(t)
            never.add(t)
        if TAX:                           # 세금은 판 금액보다 클 수 없으므로 현금에서 낼 수 있음
            tax = min(max(gain_year - TAX_DEDUCTION_KRW / KRW_PER_USD, 0.0) * TAX_RATE, cash)
            cash -= tax
            tax_paid += tax
            if y == LAST_YEAR and prev_val > 0:
                tw[-1] *= 1 - tax / prev_val
        w = pd.Series({t: shares[t] * ye_full.loc[y, t] for t in shares}, dtype=float)
        wL = sum(v for t, v in w.items() if bucket.get(t) == "L")
        rows.append({"year": y, "후보수": n_beat_spy, "연초편입": len(new), "주간매도": n_sold,
                     "연말매도": n_ye_sell,
                     "주중편입": n_refill, "연말보유": len(shares),
                     "대형/중소": (f"{sum(1 for t in shares if bucket.get(t) == 'L')}/"
                               f"{sum(1 for t in shares if bucket.get(t) == 'S')}") if CAP_SPLIT else "",
                     "대형비중%": wL / w.sum() * 100 if CAP_SPLIT and w.sum() > 0 else np.nan,
                     "보유종목": ",".join(sorted(shares)),
                     "매도금액": sold_amt_year,
                     "누적투입": invested, "평가금액": sum(shares[t] * ye_full.loc[y, t] for t in shares) + cash,
                     "SPY적립": prev_spy,
                     "최대비중%": w.max() / w.sum() * 100 if len(w) else np.nan,
                     "상위10비중%": w.nlargest(10).sum() / w.sum() * 100 if len(w) else np.nan})

    df = pd.DataFrame(rows).set_index("year")
    # 실제로 돈이 들어가기 시작한 날부터 기간 계산 (데이터가 없어 투자 못 한 해는 제외)
    years = (prices.index[prices.index.year == LAST_YEAR][-1] - flow_dates[0]).days / 365.25
    end_day = prices.index[prices.index.year == LAST_YEAR][-1]
    final, spy_final = df["평가금액"].iloc[-1], df["SPY적립"].iloc[-1]

    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    wp = f"평가금액 작은 {N_PICK}종목에" if WEEKLY_PICK == "lowest_value" else "전 종목에 동일 배분"
    print(f"\n===== 시가총액 순위 상위 {MAX_HOLDINGS}종목, 매주 ${WEEKLY_AMOUNT:.0f} {wp}, "
          f"{'매주 손실 최하위 1종목 매도, ' if WEEKLY_LOSS_SELL else ''}"
          f"{('연말 SPY 미달 매도(' + {'my_year': '그해 내 수익률', 'my_cum': '편입 후 누적 내 수익률', 'price': '그해 주가 수익률'}[SELL_BASIS] + '), ') if YEAREND_SPY_SELL else ''}"
          f"{'연말 상위 N 밖 종목 매도, ' if YEAREND_REPLACE else ''}"
          f"{'연말 매도 없음, ' if not (YEAREND_SPY_SELL or YEAREND_REPLACE) else ''}"
          f"매도대금 동일 배분, 빈자리 다음 순위로 채움, "
          f"재편입 {('허용' if READD_BAN_YEARS == 0 else f'{READD_BAN_YEARS}년 금지') if ALLOW_READD else '안 함'}"
          f"{', 양도세 반영' if TAX else ''} =====")
    print(f"\n[매년 초 기준 시가총액 상위 {MAX_HOLDINGS} (전년도 말, 십억 달러) - 공개 자료]")
    print(pd.DataFrame(top_list).set_index("year").to_string())
    show = df.drop(columns=["보유종목", "대형/중소", "대형비중%", "주간매도", "주중편입", "매도금액"], errors="ignore")
    print("\n" + show.round(1).to_string())
    print(f"\n누적 투입 ${invested:,.0f} → 전략 ${final:,.0f} vs SPY 적립 ${spy_final:,.0f} "
          f"(SPY 대비 {final / spy_final:.2f}배)")
    irr, spy_irr = (xirr(flow_dates + [end_day], flow_amts + [v]) for v in (final, spy_final))
    twr, spy_twr = ((a[-1] ** (1 / years) - 1) * 100 for a in (tw, spy_tw))
    mdd, spy_mdd = max_drawdown(tw), max_drawdown(spy_tw)
    print(f"IRR(내 돈 기준): 전략 {irr:.1f}%  vs  "
          f"SPY {spy_irr:.1f}%")
    print(f"시간가중 연복리:  전략 {twr:.1f}%  vs  "
          f"SPY {spy_twr:.1f}%")
    print(f"최대 낙폭(일별, 적립 영향 제외): 전략 {mdd:.1f}%  vs  SPY {spy_mdd:.1f}%")
    after = spy_after = np.nan
    if TAX:
        after = liquidation_value(final - cash, sum(basis.get(t, 0.0) for t in shares), half) + cash
        spy_after = liquidation_value(spy_final, invested, half)
        print(f"양도세: 운용 중 납부 ${tax_paid:,.0f}. 끝에 전부 팔고 세금까지 낸 금액: 전략 ${after:,.0f} vs "
              f"SPY ${spy_after:,.0f} (SPY 대비 {after / spy_after:.2f}배)")
    print("\n[연말 보유 종목]")
    for yy, row in df.iterrows():
        print(f"{yy}: {row['보유종목']}")
    el = pd.DataFrame(entries_log)
    pd.set_option("display.max_colwidth", None)
    print("\n[편입 기록]")
    el["label"] = el["ticker"] + "(" + el["rank"].astype(str) + "위)"
    print(el.groupby("year")["label"].apply(lambda x: ", ".join(x)).to_string())
    print(f"\n편입 종목의 시가총액 순위: 중앙값 {el['rank'].median():.0f}위, "
          f"10위 밖에서 들어온 비율 {(el['rank'] > 10).mean() * 100:.0f}%")
    if dead_lost:
        print(f"\n[가격 없는 상장폐지 종목 손실 처리 (MISSING_MODE='{MISSING_MODE}')] "
              + ", ".join(f"{t} ${v:,.0f}" for t, v in dead_lost.items())
              + f"  합계 ${sum(dead_lost.values()):,.0f}")
    tag = f"{FIRST_YEAR}_{LAST_YEAR}" + (f"_{OUT_TAG}" if OUT_TAG else "")
    df.to_csv(f"mcap_top20_yearly_{tag}.csv")
    el.to_csv(f"mcap_top20_entries_{tag}.csv", index=False)
    print(f"\n저장: mcap_top20_yearly_{tag}.csv, mcap_top20_entries_{tag}.csv")
    return {"투입": invested, "최종": final, "SPY적립": spy_final, "SPY대비": final / spy_final,
            "IRR%": irr, "SPY_IRR%": spy_irr, "TWR%": twr, "SPY_TWR%": spy_twr, "MDD%": mdd, "SPY_MDD%": spy_mdd,
            "매도수": int(df["연말매도"].sum() + df["주간매도"].sum()), "평균최대비중%": df["최대비중%"].mean(),
            "납부세금": tax_paid if TAX else np.nan, "세후최종": after, "세후SPY": spy_after,
            "세후SPY대비": after / spy_after if TAX else np.nan}


if __name__ == "__main__":
    main()
