import pandas as pd
import yfinance as yf
import numpy as np

class BackTest:

    def __init__(self):
        print('init!!')
        #self.raw_results = {}
        self.load_data()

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

    def load_data(self):
        print('load_data!!')

        df = pd.read_csv('test.csv')
        self.result_df = self.load_stock_data(df)
        
        df = pd.read_csv('ref.csv')
        self.spy_df = self.load_stock_data(df, 'SPY')

        df = pd.read_csv('ref.csv')
        self.qqq_df = self.load_stock_data(df, 'QQQ')

        #print(self.result_df)
        #print(self.spy_df)
        #print(self.qqq_df)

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


    def logic_base_helper(self, target_df):
        df = target_df

        ia = 10
        idx = 0
        tia = 0
        tisr = 0
        ca = 0
        pre_ca = 0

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

        print(df)

        return df


    def var_per_whole_data(self):
        base_df = self.logic_base_helper(self.result_df[self.result_df['date'] <= '2020-12-31'])
        spy_df = self.logic_base_helper(self.spy_df[self.spy_df['date'] <= '2020-12-31'])
        qqq_df = self.logic_base_helper(self.qqq_df[self.qqq_df['date'] <= '2020-12-31'])
        
        #print(base_df)
        #print(spy_df)
        #print(qqq_df)


        return base_df, spy_df, qqq_df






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

                max_available_date = self.result_df['date'].max()  # 실제 보유 데이터의 마지막 날짜
                if pd.Timestamp(e_date) > max_available_date:
                    #print(f"SKIP (truncated): start={s_date}, requested_end={e_date}, max_available={max_available_date}")
                    continue

                base = self.load_data_split(self.result_df, s_date, e_date)
                #base_df = self.logic_base_helper(base)
                base_df = func(base)

                print(base_df)

                spy = self.load_data_split(self.spy_df, s_date, e_date)
                spy_df = self.logic_base_helper(spy)

                qqq = self.load_data_split(self.qqq_df, s_date, e_date)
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

        """
        mean_values = ret_df[['ER', 'SPY', 'QQQ','vsSPY','vsQQQ','ex_SPY','ex_QQQ']].mean()
        median_values = ret_df[['ER', 'SPY', 'QQQ','ex_SPY','ex_QQQ']].median()
        p10_values = ret_df[['ex_SPY','ex_QQQ']].quantile(0.10)

        mean_row = {
                'date': 'mean',
                'ER': mean_values['ER'],
                'SPY': mean_values['SPY'],
                'QQQ': mean_values['QQQ'],
                'vsSPY': mean_values['vsSPY'],
                'vsQQQ': mean_values['vsQQQ'],
                'ex_SPY': mean_values['ex_SPY'],
                'ex_QQQ': mean_values['ex_QQQ']
        }

        median_row = {
                'date': 'median',
                'ER': median_values['ER'],
                'SPY': median_values['SPY'],
                'QQQ': median_values['QQQ'],
                'ex_SPY': mean_values['ex_SPY'],
                'ex_QQQ': mean_values['ex_QQQ'] 
        }

        p10_row = {
                'date': 'p10',
                'ex_SPY': p10_values['ex_SPY'],
                'ex_QQQ': p10_values['ex_QQQ'] 
        }

        ret_df = pd.concat([ret_df, pd.DataFrame([mean_row])], ignore_index=True)
        ret_df = pd.concat([ret_df, pd.DataFrame([median_row])], ignore_index=True)
        ret_df = pd.concat([ret_df, pd.DataFrame([p10_row])], ignore_index=True)


        print(ret_df)

        print(ret_df.tail(3))
        

        return ret_df.tail(3)
        """

        print(ret_df)
        self.save(ret_df)
        return ret_df

    def save(self, df):
        df['date'] = pd.to_datetime(df['date']).dt.strftime('%Y-%m-%d')
        df.to_excel('tmp1.xlsx', index=False)


    def risk_metrics(self, df):
        v = 1 + df['ER'].astype(float)
        mdd = (v / v.cummax() - 1).min()
        weekly = v.resample('W-FRI', on=None).last() if False else v
        ret = v.pct_change().dropna()
        vol = ret.std() * (52 ** 0.5)   # 주 단위 데이터 기준, 일 단위면 252
        return mdd, vol
    
    def make_report(self, logic, spy, qqq, roll, name='baseline', window=5):
        f_er = logic['ER'].iloc[-1]
        f_spy = spy['ER'].iloc[-1]
        f_qqq = qqq['ER'].iloc[-1]

        spy_mdd, spy_vol = self.risk_metrics(spy)
        qqq_mdd, qqq_vol = self.risk_metrics(qqq)
        logic_mdd, logic_vol = self.risk_metrics(logic)

        perf = pd.DataFrame({
            '26년 누적 ER': [f_spy, f_qqq, f_er],
            'MDD': [spy_mdd, qqq_mdd, logic_mdd],
            '연 변동성': [spy_vol, qqq_vol, logic_vol],
        }, index=['SPY', 'QQQ', name])

        #print(perf)

        print(roll)

        ex_qqq, vs_spy, vs_qqq = [roll[c].astype(float) for c in ['ex_QQQ', 'vsSPY', 'vsQQQ']]


        
        excess = pd.DataFrame({
            f'{window}년 vs QQQ median': [ex_qqq.median()],
            f'{window}년 vs QQQ mean': [ex_qqq.mean()],
            f'{window}년 vs QQQ p10': [ex_qqq.quantile(0.10)],
            f'{window}년 승률 vs SPY': [(vs_spy > 0).mean()],
            f'{window}년 승률 vs QQQ': [(vs_qqq > 0).mean()],
        }, index=[name])
        
        print(excess)

        with pd.ExcelWriter(f'report2_{name}.xlsx') as w:
            perf.to_excel(w, sheet_name='report', startrow=0)
            
            gap = 2  # 표 사이 빈 줄 수
            start_row_2 = len(perf) + 1 + gap  # perf 헤더(1줄) + 데이터 행 수 + 여백
            excess.to_excel(w, sheet_name='report', startrow=start_row_2)

    def validation_base(self):
        roll_df = self.val_per_rolling_month(4)
        w_logic, w_spy, w_qqq = self.var_per_whole_data()

        self.make_report(w_logic, w_spy, w_qqq, roll_df)






obj = BackTest()
obj.validation_base()



