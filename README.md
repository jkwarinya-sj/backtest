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
