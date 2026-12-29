# 미국 시가총액 상위 20 백테스트

## 데이터 준비

연도별 순위 표 `data/top20_market_cap.csv`는 저장소에 들어 있지 않습니다. 직접 `data/` 폴더에 넣어 주세요.

- 출처: [finhacker.cz – Largest 20 S&P 500 Companies by Market Cap](https://www.finhacker.cz/en/top-20-sp-500-companies-by-market-cap/)
- 약관상 개인·비상업 용도로만 쓸 수 있고, 허락 없이 재배포할 수 없어 `data/`를 `.gitignore`에 넣었습니다.

| 열 | 뜻 |
|---|---|
| `year` | 연말 기준 연도. 2024 = 2024년 마지막 거래일 순위 → 2025년 투자에 사용 |
| `rank` | 1~20 |
| `ticker` | Yahoo 티커 (Alphabet = GOOGL, Berkshire = BRK-B, 1998~2004년 SBC = T, 필립모리스·알트리아 = MO) |
| `market_cap_bn` | 시가총액 (십억 달러, 회사 전체 기준) |
| `delisted` | 1이면 상장폐지 등으로 yfinance 가격이 없는 종목 |

## 검증

```bash
pip install -U yfinance pandas
python check_top20.py
```

## 백테스트

```bash
python backtest.py            # 모든 case
python backtest.py case1      # 하나만
python backtest.py --refresh  # 가격을 새로 받아 실행
```

### 원칙

**공통:** 매년 말 기준으로 시가총액 순위를 정하고, 다음 해 말에 다시 정할 때까지 유지

| 구분 | 기호 | 규칙 |
|---|---|---|
| 범위 | A | Top 20 |
| | B | Top 15 |
| 편입 | A | 매년 첫 거래일에 순위가 범위 안인 종목을 계좌에 추가 |
| 매수 | A | 매주 첫 거래일에 50달러를 계좌의 모든 종목에 균등 매수 |
| | B | 매주 첫 거래일에 50달러를 계좌에서 평가금액이 가장 낮은 5종목에 균등 매수 |
| | C | 매주 첫 거래일에 50달러를 올해 순위가 범위 안인 종목에만 균등 매수 (밀려난 종목은 추가 매수 없이 보유) |
| | D | 매주 첫 거래일에 50달러를 올해 순위가 범위 안인 종목 중 평가금액이 가장 낮은 5종목에 균등 매수 |
| 매도 | A | 매도 없음 (상장폐지 시 폐지일에 전액 손실 처리하고 계좌에서 제거) |

### case

| case | 범위 | 편입 | 매수 | 매도 |
|---|---|---|---|---|
| case1 | A | A | A | A |
| case2 | A | A | B | A |
| case3 | A | A | C | A |
| case4 | A | A | D | A |

### 비용

비용을 뺀 결과와 반영한 결과를 함께 출력합니다. 대략치이며 `backtest.py`의 `COST`에서 바꿀 수 있고, SPY에도 똑같이 적용합니다.

| 항목 | 값 | 적용 |
|---|---|---|
| 매매 수수료 | 0.10% | 살 때, 마지막에 팔 때 |
| 환전 비용 | 0.10% | 살 때, 마지막에 팔 때 |
| 배당세 | 15% | 배당 재투자 전 |
| 양도세 | 22% (250만원 공제) | 마지막 날 전부 판다고 보고 한 번 |

같은 돈을 SPY에 적립한 결과와 비교합니다. 자세한 조건은 `backtest.py` 맨 위에 있습니다.
