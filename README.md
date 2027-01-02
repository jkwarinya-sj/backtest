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
pip install -r requirements.txt
python check_top20.py
```

## 백테스트

```bash
python backtest.py            # 모든 case
python backtest.py case1      # 하나만
python backtest.py B          # 범위 B(Top 15) case 전체 (A: Top 20, C: Top 10, D: Top 5, E: Top 3, F: Top 7)
python backtest.py 289-432    # 번호 범위
python backtest.py t1 t2      # 후보 이름으로 실행
python year.py 2026           # 후보 t1~t5 의 한 해 성적
python start.py              # 시험 A: 시작 연도를 바꿔 가며 5년, 10년 투자한 결과 비교
python yearly.py             # 시험 B: 1999~2025년을 1년씩 끊어 SPY 를 이긴 횟수 비교
python backtest.py --refresh  # 가격을 새로 받아 실행
```

### 원칙

**공통:** 매년 말 기준으로 시가총액 순위를 정하고, 다음 해 말에 다시 정할 때까지 유지. 매주 투입 기준금액은 50달러

| 구분 | 기호 | 규칙 |
|---|---|---|
| 범위 | A | Top 20 |
| | B | Top 15 |
| | C | Top 10 |
| | D | Top 5 |
| | E | Top 3 |
| | F | Top 7 |
| 편입 | A | 매년 첫 거래일에 순위가 범위 안인 종목을 계좌에 추가. 종목 수 상한 없음 |
| | B | 매년 첫 거래일에 순위가 범위 안인 종목을 시총이 높은 순으로 빈자리만큼 추가. 종목 수 상한은 범위. 매도 방식 B에서는 매도를 기다리는 종목 수만큼 상한을 넘겨 편입 |
| 매수 | A | 매주 첫 거래일에 계좌의 모든 종목에 균등 매수 |
| | B | 매주 첫 거래일에 계좌에서 평가금액이 가장 낮은 5종목에 균등 매수 |
| | C | 매주 첫 거래일에 올해 순위가 범위 안인 종목에만 균등 매수 (밀려난 종목은 추가 매수 없이 보유) |
| | D | 매주 첫 거래일에 올해 순위가 범위 안인 종목 중 평가금액이 가장 낮은 5종목에 균등 매수 |
| | E | 매주 첫 거래일에 계좌에서 평가금액이 가장 낮은 1종목 매수 |
| | F | 매주 첫 거래일에 올해 순위가 범위 안인 종목 중 평가금액이 가장 낮은 1종목 매수 |
| 매도 | A | 매도 없음 (상장폐지 시 폐지일에 전액 손실 처리하고 계좌에서 제거) |
| | B | 새 순위에서 범위 밖으로 벗어난 종목 (상장폐지 처리는 A와 같음) |
| | C | 매년 말 기준, 그 종목에 넣은 돈의 수익이 같은 날 같은 금액을 SPY에 넣었을 때보다 낮은 종목 (배당 포함, 상장폐지 처리는 A와 같음). 팔아도 바로 다시 편입될 종목은 팔지 않고 유지 |
| 매도 방식 | A | 연초 첫 거래일에 대상 종목 모두 매도 |
| | B | 매월 첫 거래일에 대상 중 누적 수익률(산 금액 대비 평가금액)이 가장 낮은 1종목 매도. 12월에는 남은 대상을 모두 매도 |
| 현금 | A | 다음 매수일에 현금 전부를 새 돈 기준금액에 더해서 매수 조건대로 매수 |
| | B | 매주 기준금액 한도 안에서 현금을 먼저 쓰고, 모자란 만큼만 새 돈을 넣어 매수 조건대로 매수 |

현금은 배당과 매도 대금입니다.

### case

| case | 범위 | 편입 | 매수 | 매도 | 매도 방식 | 현금 |
|---|---|---|---|---|---|---|
| case1 | A | A | A | A | - | A |
| case2 | A | A | A | A | - | B |
| case3 | A | A | B | A | - | A |
| case4 | A | A | B | A | - | B |
| case5 | A | A | C | A | - | A |
| case6 | A | A | C | A | - | B |
| case7 | A | A | D | A | - | A |
| case8 | A | A | D | A | - | B |
| case9 | A | A | C | B | A | A |
| case10 | A | A | D | B | A | A |
| case11 | A | A | A | B | B | A |
| case12 | A | A | B | B | B | A |
| case13 | A | A | C | B | B | A |
| case14 | A | A | D | B | B | A |
| case15 | A | A | C | B | A | B |
| case16 | A | A | D | B | A | B |
| case17 | A | A | A | B | B | B |
| case18 | A | A | B | B | B | B |
| case19 | A | A | C | B | B | B |
| case20 | A | A | D | B | B | B |
| case21 | A | A | A | C | A | A |
| case22 | A | A | B | C | A | A |
| case23 | A | A | C | C | A | A |
| case24 | A | A | D | C | A | A |
| case25 | A | A | A | C | B | A |
| case26 | A | A | B | C | B | A |
| case27 | A | A | C | C | B | A |
| case28 | A | A | D | C | B | A |
| case29 | A | A | A | C | A | B |
| case30 | A | A | B | C | A | B |
| case31 | A | A | C | C | A | B |
| case32 | A | A | D | C | A | B |
| case33 | A | A | A | C | B | B |
| case34 | A | A | B | C | B | B |
| case35 | A | A | C | C | B | B |
| case36 | A | A | D | C | B | B |
| case37 | A | A | A | B | A | A |
| case38 | A | A | B | B | A | A |
| case39 | A | A | A | B | A | B |
| case40 | A | A | B | B | A | B |
| case41 | A | B | A | B | A | A |
| case42 | A | B | B | B | A | A |
| case43 | A | B | C | B | A | A |
| case44 | A | B | D | B | A | A |
| case45 | A | B | A | B | A | B |
| case46 | A | B | B | B | A | B |
| case47 | A | B | C | B | A | B |
| case48 | A | B | D | B | A | B |
| case49 | A | B | A | B | B | A |
| case50 | A | B | B | B | B | A |
| case51 | A | B | C | B | B | A |
| case52 | A | B | D | B | B | A |
| case53 | A | B | A | B | B | B |
| case54 | A | B | B | B | B | B |
| case55 | A | B | C | B | B | B |
| case56 | A | B | D | B | B | B |
| case57 | A | B | A | C | A | A |
| case58 | A | B | B | C | A | A |
| case59 | A | B | C | C | A | A |
| case60 | A | B | D | C | A | A |
| case61 | A | B | A | C | A | B |
| case62 | A | B | B | C | A | B |
| case63 | A | B | C | C | A | B |
| case64 | A | B | D | C | A | B |
| case65 | A | B | A | C | B | A |
| case66 | A | B | B | C | B | A |
| case67 | A | B | C | C | B | A |
| case68 | A | B | D | C | B | A |
| case69 | A | B | A | C | B | B |
| case70 | A | B | B | C | B | B |
| case71 | A | B | C | C | B | B |
| case72 | A | B | D | C | B | B |

case73~144는 case1~72와 같은 순서로 범위만 B(Top 15)로, case145~216은 C(Top 10)로, case217~288은 D(Top 5)로 바꾼 것입니다. 번호에서 72, 144, 216을 빼면 짝이 되는 Top 20 case입니다.

case289~432는 매수 E와 F입니다. 범위마다 36개이고(289~324: Top 20, 325~360: Top 15, 361~396: Top 10, 397~432: Top 5), 홀수 번호가 E, 짝수 번호가 F입니다. 두 case씩 아래 순서로 반복합니다.

| 범위 안 순서 | 편입 | 매도 | 매도 방식 | 현금 |
|---|---|---|---|---|
| 1~4 | A | A | - | A, B |
| 5~8 | A | B | A | A, B |
| 9~12 | A | B | B | A, B |
| 13~16 | A | C | A | A, B |
| 17~20 | A | C | B | A, B |
| 21~36 | B | 5~20과 같은 순서 | | |

case433~540은 범위 E(Top 3)입니다. 433~504는 case1~72와(번호에서 432를 뺌), 505~540은 case289~324와(번호에서 216을 뺌) 같은 순서입니다. case541~648은 범위 F(Top 7)이고, 번호에서 108을 빼면 짝이 되는 Top 3 case입니다.

**최종 후보**

| 이름 | case | 범위 | 편입 | 매수 | 매도 | 매도 방식 | 현금 |
|---|---|---|---|---|---|---|---|
| t1 | case227 | D (Top 5) | A | A | B | B | A |
| t2 | case553 | F (Top 7) | A | C | B | B | A |
| t3 | case211 | C (Top 10) | B | C | C | B | A |
| t4 | case342 | B (Top 15) | A | F | C | B | A |
| t5 | case518 | E (Top 3) | A | F | C | A | A |

편입 B + 매도 A는 첫해 이후 바뀌는 것이 거의 없어 시험에서 뺐습니다.

규칙이 달라도 결과가 같은 조합이 있습니다. 매도 B에서는 편입 A와 B가 같고, 매도 B + 매도 방식 A에서는 매수 A와 C, B와 D, E와 F가 같습니다. 범위 D(Top 5)와 E(Top 3)에서는 매수 C와 D도 항상 같습니다.

10개가 넘는 case를 한 번에 돌리면 화면에는 요약만 나오고, 시트에 붙일 표는 `results/table_cost.csv`(비용 반영)와 `results/table_nocost.csv`(비용 없음)에 지금까지 돌린 case를 모아 저장합니다.

### 비용

비용을 뺀 결과와 반영한 결과를 함께 출력합니다. 대략치이며 `backtest.py`의 `COST`에서 바꿀 수 있고, SPY에도 똑같이 적용합니다.

| 항목 | 값 | 적용 |
|---|---|---|
| 매매 수수료 | 0.10% | 살 때, 팔 때 |
| 환전 비용 | 0.10% | 적립금으로 살 때, 마지막에 원화로 바꿀 때 |
| 배당세 | 15% | 배당을 받을 때 |
| 양도세 | 22% (250만원 공제) | 팔 때마다 그해 손익을 합쳐 계산, 마지막 날 남은 종목은 전부 판다고 봄 |

case가 실제로 넣은 새 돈을 같은 날 SPY에 넣은 결과와 비교합니다. 새로 넣는 돈이 case마다 달라 SPY 수익률도 조금씩 다릅니다. 자세한 조건은 `backtest.py` 맨 위에 있습니다.
