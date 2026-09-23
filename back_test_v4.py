import pandas as pd
import yfinance as yf
import numpy as np

MEDIAN_MARGIN = 0.03
WINRATE_MIN   = 0.50
BASE_NAME     = 'QQQ(base)'

class BackTest:

    def __init__(self):
        print('init!!')

        self.load_data()

    def add_drawdown(self, df, lookback=52):
        """전체 기간에 대해 한 번만 계산 — 윈도우별로 자르면 고점이 왜곡됨"""
        df = df.copy()
        peak = df['Close'].rolling(lookback, min_periods=1).max()
        df['DD'] = df['Close'] / peak - 1
        return df

    """
    def make_leveraged(self, qqq_df, mult=3.0, expense=0.0095, borrow=0.02):
        df = qqq_df.copy()
        r = df['Close'].pct_change().fillna(0.0)

        periods = 52                      # 주 단위 데이터 기준 (일 단위면 252)
        drag = (expense + borrow * (mult - 1)) / periods
        lev_r = r * mult - drag

        df['Close'] = (1 + lev_r).cumprod() * 100.0   # 시작값 100으로 정규화
        return df
    """

    def make_leveraged(self, qqq_df, mult=3.0, expense=0.0095, borrow=0.02,
                   real_ticker='TQQQ'):
        df = qqq_df.copy()

        # 1) 시뮬레이션 구간 생성 (전 기간)
        r = df['Close'].pct_change().fillna(0.0)
        periods = 52                                  # 주 단위 데이터 기준
        drag = (expense + borrow * (mult - 1)) / periods
        sim = (1 + r * mult - drag).cumprod() * 100.0

        # 2) 실제 TQQQ 종가 받아오기
        real = yf.download(real_ticker,
                       start=df['date'].min().strftime('%Y-%m-%d'),
                       end=(df['date'].max() + pd.Timedelta(days=1)).strftime('%Y-%m-%d'),
                       auto_adjust=True)['Close']
        if isinstance(real, pd.DataFrame):
            real = real.iloc[:, 0]
        real = real.asfreq('D').ffill().reset_index()
        real.columns = ['date', 'real']
        df = df.merge(real, on='date', how='left')

        # 3) 실제 데이터가 시작되는 첫 행 찾기
        first = df['real'].first_valid_index()
        if first is None:
            df['Close'] = sim
            return df.drop(columns=['real'])

        # 4) 이음새에서 레벨 맞추기: 실제 데이터를 시뮬 수준으로 스케일
        scale = sim.iloc[first] / df['real'].iloc[first]
        merged = sim.copy()
        merged.iloc[first:] = df['real'].iloc[first:] * scale

        df['Close'] = merged.values
        df['src'] = ['sim'] * first + ['real'] * (len(df) - first)   # 출처 표시
        return df.drop(columns=['real'])



    def load_stock_data(self, target_df, ticker=None):
        df = target_df

        if ticker != None:
            df['ticker'] = ticker

        df['date'] = pd.to_datetime(df['date'])
        unique_tickers = df['ticker'].unique().tolist()

        start_date = df['date'].min().strftime('%Y-%m-%d')
        end_date = (df['date'].max() + pd.Timedelta(days=1)).strftime('%Y-%m-%d')

        price_df = yf.download(unique_tickers, start=start_date, end=end_date)['Close']
        price_df = price_df.asfreq('D').ffill()

        price_melted = price_df.reset_index().melt(id_vars='Date', var_name='ticker', value_name='Close')
        price_melted.rename(columns={'Date': 'date'}, inplace=True)

        return pd.merge(df, price_melted, on=['date', 'ticker'], how='left')


    def load_data_split(self, target_df, s_date, e_date):
        df = target_df
        df['date'] = pd.to_datetime(df['date'])
        # 2. 원하는 시작 기간과 종료 기간 설정 (원하는 기간으로 언제든 변경 가능)
        start_period = s_date
        end_period = e_date #'2008-12'

        # 3. 부등호를 사용하여 해당 기간 사이의 데이터만 필터링
        # (종료 월의 말일까지 안전하게 포함되기 위해 end_period에 형식을 맞춰줍니다)
        filtered_df = df[
                (df['date'] >= pd.to_datetime(start_period)) &
                (df['date'] <= pd.to_datetime(end_period).to_period('M').end_time)
        ]
        
        # 인덱스 번호 재정렬
        return filtered_df.reset_index(drop=True)



    def load_data(self):
        print('load_data!!')

        df = pd.read_csv('test.csv')
        result_df = self.load_stock_data(df)
        self.train_data_df = self.load_data_split(result_df, '2000-1-1', '2020-12-31')
        self.test_data_df = self.load_data_split(result_df, '2021-1-1', '2026-12-31')
       
        df = pd.read_csv('ref.csv')
        spy_df = self.load_stock_data(df, 'SPY')
        self.train_spy_df = self.load_data_split(spy_df, '2000-1-1', '2020-12-31')
        self.test_spy_df = self.load_data_split(spy_df, '2021-1-1', '2026-12-31')

        df = pd.read_csv('ref.csv')
        qqq_df = self.load_stock_data(df, 'QQQ')
        qqq_df = self.add_drawdown(qqq_df, lookback=52)
        self.train_qqq_df = self.load_data_split(qqq_df, '2000-1-1', '2020-12-31')
        self.test_qqq_df = self.load_data_split(qqq_df, '2021-1-1', '2026-12-31')

        tqqq_df = self.make_leveraged(qqq_df, mult=3.0)
        self.train_tqqq_df = self.load_data_split(tqqq_df, '2000-1-1', '2020-12-31')
        self.test_tqqq_df = self.load_data_split(tqqq_df, '2021-1-1', '2026-12-31')






    def logic_alpha_helper(self, qqq_df, target_df, w_top=0.1, base_amt=10):
        df = target_df[['date', 'ticker', 'Close']].merge(
        qqq_df[['date', 'Close']].rename(columns={'Close': 'QClose'}),
        on='date', how='inner')

        contributed = 0.0
        sh_top = sh_qqq = 0.0          # 1위 보유수량, QQQ 보유수량
        pre_val_top, pre_t = 0.0, None
        rows = []

        for i, (t, c, qc) in enumerate(zip(df['ticker'], df['Close'], df['QClose'])):
            # 1위 종목 교체: 기존 평가액을 새 종목으로 이동
            if i > 0 and t != pre_t:
                sh_top = pre_val_top / c

            contributed += base_amt
            sh_top += (base_amt * w_top) / c
            sh_qqq += (base_amt * (1 - w_top)) / qc

            val_top = sh_top * c
            val_qqq = sh_qqq * qc
            pre_val_top, pre_t = val_top, t
            rows.append((contributed, val_top, val_qqq))

        df['TIA'] = [r[0] for r in rows]
        df['CA'] = [r[1] + r[2] for r in rows]
        df['ER'] = df['CA'] / df['TIA'] - 1

        #print(df)
        
        return df

    def logic_beta_helper(self, target_df, qqq_df=None, threshold=-0.50, base_amt=10, wait_weeks=26):
        df = target_df.copy()
        contributed = cash = shares = invested = 0.0
        wait = 0
        rows = []

        for c, dd in zip(df['Close'], df['DD']):
            contributed += base_amt

            if dd <= threshold:                      # 조정 → 적립금 + 쌓인 현금 전액 매수
                buy = base_amt + cash
                cash = 0.0
                wait = 0
            elif wait >= wait_weeks and cash > 0:    # 6개월 초과 대기 → 적립금 10 + 현금 10
                drain = min(base_amt, cash)
                buy = base_amt + drain
                cash -= drain
            else:                                    # 평소 → 적립금은 현금으로
                cash += base_amt
                buy = 0.0
                wait += 1

            if buy > 0:
                invested += buy
                shares += buy / c

            rows.append((contributed, cash, shares * c, invested))

        df['TIA']      = [r[0] for r in rows]
        df['CASH']     = [r[1] for r in rows]
        df['STOCK']    = [r[2] for r in rows]
        df['INVESTED'] = [r[3] for r in rows]

        df['CA'] = df['STOCK'] + df['CASH']
        df['ER'] = df['CA'] / df['TIA'] - 1
        df['ER_inv'] = df['STOCK'] / df['INVESTED'].replace(0, pd.NA) - 1

        #print(df)
        return df

    def logic_gamma_helper(self, target_df, qqq_df=None,  base_amt=10, init_target=0.10, target_step=0.05, rebuy_dd=-0.05):

        df = target_df.copy()
        contributed = cash = shares = cost = 0.0   # cost: 현재 보유 주식의 투입 원금
        target = init_target
        holding = True                             # 보유 중 여부
        peak_after_sell = None                     # 매도 후 최고가
        rows = []

        for c in df['Close']:
            contributed += base_amt

            if holding:
                cash += base_amt
                shares += cash / c                 # 보유 중엔 적립금 즉시 매수
                cost += cash
                cash = 0.0

                if cost > 0 and (shares * c) / cost - 1 >= target:   # 타겟 도달 → 전량 매도
                    cash = shares * c
                    shares = cost = 0.0
                    holding = False
                    target += target_step
                    peak_after_sell = c
            else:
                cash += base_amt                   # 대기 중엔 현금 적립
                peak_after_sell = max(peak_after_sell, c)

                if c / peak_after_sell - 1 <= rebuy_dd:              # 고점 대비 -5% → 재매수
                    shares += cash / c
                    cost += cash
                    cash = 0.0
                    holding = True
                    peak_after_sell = None

            rows.append((contributed, cash, shares * c, cost))

        
        df['TIA']   = [r[0] for r in rows]
        df['CASH']  = [r[1] for r in rows]
        df['STOCK'] = [r[2] for r in rows]
        df['COST']  = [r[3] for r in rows]
        df['CA']    = df['STOCK'] + df['CASH']
        df['ER']    = df['CA'] / df['TIA'] - 1

        return df


    def logic_base_helper(self, target_df, qqq_df=None):
        df = target_df

        ia = 10
        idx = tia = tisr = ca = pre_ca = 0

        pre_ticker = 'MSFT'
        is_ticker_changed = False

        ia_list = []
        isr_list = []
        tia_list = []
        tisr_list = []

        for d,t,c in zip(df['date'],df['ticker'],df['Close']):
            isr = ia/c

            if pre_ticker != t and idx != 0:
                is_ticker_changed = True

            if not is_ticker_changed:
                tia = tia+ia 
                tisr = tisr + isr 
                ia = 10
            else:
                ia = pre_ca
                isr = ia/c
                tisr = isr

            ca = c * tisr
            er = ca/tia -1

            #print(d,t,c, ia, isr, tia, tisr, ca, er)

            #if idx == 20:
            #    break

            idx = idx +1

            pre_ticker = t
            pre_ca = ca
            ia = 10

            is_ticker_changed = False

            ia_list.append(ia)
            isr_list.append(isr)
            tia_list.append(tia)
            tisr_list.append(tisr)

        df['IA'] = ia_list
        df['ISR'] = isr_list
        df['TIA'] = tia_list
        df['TISR'] = tisr_list

        df['CA'] = df['TISR'] * df['Close']
        df['ER'] = df['CA'] / df['TIA'] -1

        #print(df)

        return df


    def risk_metrics(self, df):
        v = 1 + df['ER'].astype(float)
        mdd = (v / v.cummax() - 1).min()
        weekly = v.resample('W-FRI', on=None).last() if False else v
        ret = v.pct_change().dropna()
        vol = ret.std() * (52 ** 0.5)   # 주 단위 데이터 기준, 일 단위면 252
        return mdd, vol



    def run_reference(self):
        spy_df = self.logic_base_helper(self.train_spy_df)
        qqq_df = self.logic_base_helper(self.train_qqq_df)

        f_spy = spy_df['ER'].iloc[-1]
        f_qqq = qqq_df['ER'].iloc[-1]

        spy_mdd, spy_vol = self.risk_metrics(spy_df)
        qqq_mdd, qqq_vol = self.risk_metrics(qqq_df)

        perf = pd.DataFrame({
            'Train 누적 ER': [f_spy, f_qqq],
            'MDD': [spy_mdd, qqq_mdd],
            '연 변동성': [spy_vol, qqq_vol],
        }, index=['SPY', 'QQQ(base)'])


        spy_df = self.logic_base_helper(self.test_spy_df)
        qqq_df = self.logic_base_helper(self.test_qqq_df)

        f_spy = spy_df['ER'].iloc[-1]
        f_qqq = qqq_df['ER'].iloc[-1]

        spy_mdd, spy_vol = self.risk_metrics(spy_df)
        qqq_mdd, qqq_vol = self.risk_metrics(qqq_df)

        perf2 = pd.DataFrame({
            'Test 누적 ER': [f_spy, f_qqq],
            '초과 vs SPY': ['-',f_qqq-f_spy],
            '초과 vs QQQ(base)': ['-'],
            'MDD': [spy_mdd, qqq_mdd],
            '연 변동성': [spy_vol, qqq_vol],
        }, index=['SPY', 'QQQ(base)'])

        return perf, perf2

    def val_per_rolling_month(self, func, period=1):

        start_year = 2000
        start_mon = 1


        ret_df = pd.DataFrame(columns=['date', 'ER', 'SPY', 'QQQ'])
        for year in range(start_year, 2021):

            for s_mon in range(start_mon, 13):

                e_mon = s_mon-1
                if s_mon == 1:
                    e_mon = 12

                s_date = str(year) + '-' + str(s_mon)
                if s_mon != 1:
                    e_date = str(year+period+1) + '-' + str(e_mon)
                else:
                    e_date = str(year+period) + '-' + str(e_mon)

                max_available_date = self.train_data_df['date'].max()  # 실제 보유 데이터의 마지막 날짜
                if pd.Timestamp(e_date) > max_available_date:
                    #print(f"SKIP (truncated): start={s_date}, requested_end={e_date}, max_available={max_available_date}")
                    continue

                base = self.load_data_split(self.train_tqqq_df, s_date, e_date)
                qqq = self.load_data_split(self.train_qqq_df, s_date, e_date)
                base_df = func(qqq, base)

                spy = self.load_data_split(self.train_spy_df, s_date, e_date)
                spy_df = self.logic_base_helper(spy)

                qqq = self.load_data_split(self.train_qqq_df, s_date, e_date)
                qqq_df = self.logic_base_helper(qqq)

                base_df['SPY'] = spy_df['ER'].values
                base_df['QQQ'] = qqq_df['ER'].values

                last_row = base_df.tail(1)[['date','ER','SPY','QQQ']]
                last_row['start'] = pd.Timestamp(s_date)
                ret_df = pd.concat([ret_df, last_row], ignore_index=True)

                #print(last_row)


        ret_df = ret_df.drop_duplicates(subset=['date'], keep='first', ignore_index=True)
        ret_df['ex_SPY'] = ret_df['ER'] - ret_df['SPY']
        ret_df['ex_QQQ'] = ret_df['ER'] - ret_df['QQQ']
        #self.raw_results[period + 1] = ret_df.copy() 

        ret_df['vsSPY'] = np.where(ret_df['ER'] > ret_df['SPY'], 1, 0)
        ret_df['vsQQQ'] = np.where(ret_df['ER'] > ret_df['QQQ'], 1, 0)

        #print(ret_df)


        #print(ret_df)
        #self.save(ret_df)
        return ret_df


    def run_logic_base(self):
        data_df = self.logic_base_helper(self.train_qqq_df)

        f_data = data_df['ER'].iloc[-1]

        data_mdd, data_vol = self.risk_metrics(data_df)

        perf = pd.DataFrame({
            'Train 누적 ER': [f_data],
            'MDD': [data_mdd],
            '연 변동성': [data_vol],
        }, index=['QQQ(base)'])


        roll_df = self.val_per_rolling_month(self.logic_base_helper, 4)
        ex_qqq, vs_spy, vs_qqq = [roll_df[c].astype(float) for c in ['ex_QQQ', 'vsSPY', 'vsQQQ']]
        
        excess = pd.DataFrame({
            '5년 vs QQQ(base) median': ['-'],
            '5년 vs QQQ(base) mean': ['-'],
            '5년 vs QQQ(base) p10': ['-'],
            '5년 승률 vs SPY': [(vs_spy > 0).mean()],
            '5년 승률 vs QQQ(base)': ['-'],
        }, index=['QQQ(base)'])
        
        #print(excess)


        
        data_df = self.logic_base_helper(self.test_qqq_df)
        data_mdd, data_vol = self.risk_metrics(data_df)
        f_data = data_df['ER'].iloc[-1]
        
        spy_df = self.logic_base_helper(self.test_spy_df)
        qqq_df = self.logic_base_helper(self.test_qqq_df)

        f_spy = spy_df['ER'].iloc[-1]
        f_qqq = qqq_df['ER'].iloc[-1]


        perf2 = pd.DataFrame({
            'Test 누적 ER': [f_data],
            '초과 vs SPY': [f_data-f_spy],
            '초과 vs QQQ(base)': ['-'],
            'MDD': [data_mdd],
            '연 변동성': [data_vol],
        }, index=['QQQ(base)'])


        return perf, excess, perf2

    def run_logic_alpha(self):
        data_df = self.logic_alpha_helper(self.train_qqq_df, self.train_tqqq_df)

        f_data = data_df['ER'].iloc[-1]

        data_mdd, data_vol = self.risk_metrics(data_df)

        perf = pd.DataFrame({
            'Train 누적 ER': [f_data],
            'MDD': [data_mdd],
            '연 변동성': [data_vol],
        }, index=['alpha'])


        roll_df = self.val_per_rolling_month(self.logic_alpha_helper, 4)
        ex_qqq, vs_spy, vs_qqq = [roll_df[c].astype(float) for c in ['ex_QQQ', 'vsSPY', 'vsQQQ']]
        
        excess = pd.DataFrame({
            '5년 vs QQQ(base) median': [ex_qqq.median()],
            '5년 vs QQQ(base) mean': [ex_qqq.mean()],
            '5년 vs QQQ(base) p10': [ex_qqq.quantile(0.10)],
            '5년 승률 vs SPY': [(vs_spy > 0).mean()],
            '5년 승률 vs QQQ(base)': [(vs_qqq > 0).mean()],
        }, index=['alpha'])
        
        #print(excess)


        
        data_df = self.logic_alpha_helper(self.test_qqq_df, self.test_tqqq_df)
        data_mdd, data_vol = self.risk_metrics(data_df)
        f_data = data_df['ER'].iloc[-1]
        
        spy_df = self.logic_base_helper(self.test_spy_df)
        qqq_df = self.logic_base_helper(self.test_qqq_df)

        f_spy = spy_df['ER'].iloc[-1]
        f_qqq = qqq_df['ER'].iloc[-1]


        perf2 = pd.DataFrame({
            'Test 누적 ER': [f_data],
            '초과 vs SPY': [f_data-f_spy],
            '초과 vs QQQ(base)': [f_data-f_qqq],
            'MDD': [data_mdd],
            '연 변동성': [data_vol],
        }, index=['alpha'])


        return perf, excess, perf2


    def run_logics(self, func, name):
        data_df = func(self.train_qqq_df, self.train_data_df)

        f_data = data_df['ER'].iloc[-1]

        data_mdd, data_vol = self.risk_metrics(data_df)

        perf = pd.DataFrame({
            'Train 누적 ER': [f_data],
            'MDD': [data_mdd],
            '연 변동성': [data_vol],
        }, index=[name])


        roll_df = self.val_per_rolling_month(func, 4)
        ex_qqq, vs_spy, vs_qqq = [roll_df[c].astype(float) for c in ['ex_QQQ', 'vsSPY', 'vsQQQ']]
        
        excess = pd.DataFrame({
            '5년 vs QQQ(base) median': [ex_qqq.median()],
            '5년 vs QQQ(base) mean': [ex_qqq.mean()],
            '5년 vs QQQ(base) p10': [ex_qqq.quantile(0.10)],
            '5년 승률 vs SPY': [(vs_spy > 0).mean()],
            '5년 승률 vs QQQ(base)': [(vs_qqq > 0).mean()],
        }, index=[name])
        
        #print(excess)


        
        data_df = func(self.test_qqq_df, self.test_data_df)
        data_mdd, data_vol = self.risk_metrics(data_df)
        f_data = data_df['ER'].iloc[-1]
        
        spy_df = self.logic_base_helper(self.test_spy_df)
        qqq_df = self.logic_base_helper(self.test_qqq_df)

        f_spy = spy_df['ER'].iloc[-1]
        f_qqq = qqq_df['ER'].iloc[-1]


        perf2 = pd.DataFrame({
            'Test 누적 ER': [f_data],
            '초과 vs SPY': [f_data-f_spy],
            '초과 vs QQQ(base)': [f_data-f_qqq],
            'MDD': [data_mdd],
            '연 변동성': [data_vol],
        }, index=[name])


        return perf, excess, perf2





    def result(self):
        ref_a1, ref_b1 = self.run_reference()
        base_a1, base_a2, base_b1 = self.run_logic_base()

        ret_a1 = ref_a1
        ret_a2 = base_a2
        ret_b1 = ref_b1
        

        alpha_a1, alpha_a2, alpha_b1 = self.run_logic_alpha()
        ret_a1 = pd.concat([ret_a1, alpha_a1], axis=0)
        ret_a2 = pd.concat([ret_a2, alpha_a2], axis=0)
        ret_b1 = pd.concat([ret_b1, alpha_b1], axis=0)

        """
        beta_a1, beta_a2, beta_b1 = self.run_logics(self.logic_beta_helper, 'beta')
        ret_a1 = pd.concat([ret_a1, beta_a1], axis=0)
        ret_a2 = pd.concat([ret_a2, beta_a2], axis=0)
        ret_b1 = pd.concat([ret_b1, beta_b1], axis=0)

        t_a1, t_a2, t_b1 = self.run_logics(self.logic_gamma_helper, 'gamma')
        ret_a1 = pd.concat([ret_a1, t_a1], axis=0)
        ret_a2 = pd.concat([ret_a2, t_a2], axis=0)
        ret_b1 = pd.concat([ret_b1, t_b1], axis=0)
        """


        print(ret_a1)
        print(ret_a2)
        print(ret_b1)

        ret_c = self.make_verdict(ret_a1, ret_a2, ret_b1)
        

    def make_verdict(self, ret_a1, ret_a2, ret_b1, base_name=BASE_NAME):
        med_col = next(c for c in ret_a2.columns if 'median' in c)
        win_col = next(c for c in ret_a2.columns if '승률' in c and base_name in c)
        p10_col = next(c for c in ret_a2.columns if 'p10' in c)

        qqq_test = float(ret_b1.loc[base_name, 'Test 누적 ER'])

        rows = []
        
        for name in ret_a2.index:
            if name in (base_name, 'SPY'):
                continue

            med = pd.to_numeric(ret_a2.loc[name, med_col], errors='coerce')
            win = pd.to_numeric(ret_a2.loc[name, win_col], errors='coerce')
            p10 = pd.to_numeric(ret_a2.loc[name, p10_col], errors='coerce')
            test_er = pd.to_numeric(ret_b1.loc[name, 'Test 누적 ER'], errors='coerce')

            pass_train = (med > MEDIAN_MARGIN) and (win > WINRATE_MIN)
            pass_test  = test_er > qqq_test

            if pass_train and pass_test:
                verdict = '채택'
            elif pass_train:
                verdict = '검증 탈락'
            elif pass_test:
                verdict = '학습 탈락'
            else:
                verdict = '탈락'

            rows.append({
                '로직': name,
                '학습 median': med,
                '학습 승률': win,
                '학습 p10': p10,
                '학습': 'O' if pass_train else 'X',
                '검증 ER': test_er,
                '검증 초과': test_er - qqq_test,
                '검증': 'O' if pass_test else 'X',
                '최종': verdict,
                'MDD(train)': pd.to_numeric(ret_a1.loc[name, 'Train MDD'], errors='coerce')
                    if 'Train MDD' in ret_a1.columns else ret_a1.loc[name].iloc[1],
            })

        ret_c = pd.DataFrame(rows).set_index('로직')

        fmt = ret_c.copy()
        for c in ['학습 median', '학습 p10', '검증 ER', '검증 초과', 'MDD(train)']:
            fmt[c] = fmt[c].map('{:+.4f}'.format)
        fmt['학습 승률'] = fmt['학습 승률'].map('{:.1%}'.format)
        print(f"\n[기준] 학습: median > {MEDIAN_MARGIN:+.2f} AND 승률 > {WINRATE_MIN:.0%}" f" / 검증: ER > {qqq_test:.4f}")
        print(fmt.to_string())
        return ret_c

    def test_logic(self):
        data_df = self.logic_gamma_helper(self.train_qqq_df)



obj = BackTest()
obj.result()
#obj.test_logic()
