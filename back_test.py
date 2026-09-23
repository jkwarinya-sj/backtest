
import pandas as pd
import yfinance as yf
import numpy as np

class BackTest:

    def __init__(self):
        print('init!!')
        self.raw_results = {}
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

        #self.base1 = self.load_data_split(self.result_df, '2008-01', '2008-12')
        #self.base2 = self.load_data_split(self.result_df, '2009-01', '2009-12')

        
        df = pd.read_csv('ref.csv')
        self.spy_df = self.load_stock_data(df, 'SPY')

        df = pd.read_csv('ref.csv')
        self.qqq_df = self.load_stock_data(df, 'QQQ')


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

        return df




    def logic_base(self):

        self.base_df = self.logic_base_helper(self.result_df)
        #self.base1 = self.logic_base_helper(self.base1)
        #self.base2 = self.logic_base_helper(self.base2)
        self.base_spy_df = self.logic_base_helper(self.spy_df)
        self.base_qqq_df = self.logic_base_helper(self.qqq_df)

        #print(self.result_df)
        #print(self.base1)
        #print(self.base2)
        print(self.base_spy_df)
        print(self.base_qqq_df)

        self.base_df['SPY'] = self.base_spy_df['ER'].values
        self.base_df['QQQ'] = self.base_qqq_df['ER'].values

        last_row = self.base_df.tail(1)[['date','ER','SPY','QQQ']]
        print(last_row)


    def val_per_years(self, period=1):

        start = 2000
        ret_df = pd.DataFrame(columns=['date', 'ER', 'SPY', 'QQQ'])

        for year in range(start, 2027, period):
            s_date = str(year) + '-01'
            if period == 1:
                e_date = str(year) + '-12'
            else:
                e_date = str(year+period) + '-12'


            base = self.load_data_split(self.result_df, s_date, e_date)
            base_df = self.logic_base_helper(base)

            spy = self.load_data_split(self.spy_df, s_date, e_date)
            spy_df = self.logic_base_helper(spy)

            qqq = self.load_data_split(self.qqq_df, s_date, e_date)
            qqq_df = self.logic_base_helper(qqq)

            base_df['SPY'] = spy_df['ER'].values
            base_df['QQQ'] = qqq_df['ER'].values

            last_row = base_df.tail(1)[['date','ER','SPY','QQQ']]

            ret_df = pd.concat([ret_df, last_row], ignore_index=True)
            
            #print(last_row)

        print(ret_df)
        
    def val_per_rolling(self, period=1):

        start = 2000
        ret_df = pd.DataFrame(columns=['date', 'ER', 'SPY', 'QQQ'])

        for year in range(start, 2027):

            if start == 2020 or start == 2021:
                continue

            s_date = str(year) + '-01'
            e_date = str(year+period) + '-12'


            base = self.load_data_split(self.result_df, s_date, e_date)
            base_df = self.logic_base_helper(base)

            spy = self.load_data_split(self.spy_df, s_date, e_date)
            spy_df = self.logic_base_helper(spy)

            qqq = self.load_data_split(self.qqq_df, s_date, e_date)
            qqq_df = self.logic_base_helper(qqq)

            base_df['SPY'] = spy_df['ER'].values
            base_df['QQQ'] = qqq_df['ER'].values

            last_row = base_df.tail(1)[['date','ER','SPY','QQQ']]

            ret_df = pd.concat([ret_df, last_row], ignore_index=True)
            
            #print(last_row)

        print(ret_df)
        

    def val_per_rolling_month(self, period=1):

        start_year = 2000
        start_mon = 1


        ret_df = pd.DataFrame(columns=['date', 'ER', 'SPY', 'QQQ'])
        for year in range(start_year, 2027):

            #if start == 2020 or start == 2021:
            #    continue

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
                base_df = self.logic_base_helper(base)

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
        #print(ret_df)

        #ret_df = ret_df.drop_duplicates(subset=['date'], keep='first', ignore_index=True)
        ret_df['ex_SPY'] = ret_df['ER'] - ret_df['SPY']
        ret_df['ex_QQQ'] = ret_df['ER'] - ret_df['QQQ']
        self.raw_results[period + 1] = ret_df.copy() 

        ret_df['vsSPY'] = np.where(ret_df['ER'] > ret_df['SPY'], 1, 0)
        ret_df['vsQQQ'] = np.where(ret_df['ER'] > ret_df['QQQ'], 1, 0)

        #print(ret_df)

        mean_values = ret_df[['ER', 'SPY', 'QQQ','vsSPY','vsQQQ']].mean()
        median_values = ret_df[['ER', 'SPY', 'QQQ']].median()

        mean_row = {
                'date': 'mean',
                'ER': mean_values['ER'],
                'SPY': mean_values['SPY'],
                'QQQ': mean_values['QQQ'],
                'vsSPY': mean_values['vsSPY'],
                'vsQQQ': mean_values['vsQQQ'],
        }

        median_row = {
                'date': 'median',
                'ER': median_values['ER'],
                'SPY': median_values['SPY'],
                'QQQ': median_values['QQQ']
        }

        ret_df = pd.concat([ret_df, pd.DataFrame([mean_row])], ignore_index=True)
        ret_df = pd.concat([ret_df, pd.DataFrame([median_row])], ignore_index=True)


        print(ret_df)

        print(ret_df.tail(2))


        return ret_df.tail(2)
        #self.save(ret_df)
 

    def excess_distribution(self):
        import matplotlib.pyplot as plt

        rows = []
        for w, df in sorted(self.raw_results.items()):
            for col in ['ex_SPY', 'ex_QQQ']:
                s = df[col].astype(float)
                rows.append({
                    'window': w,
                    'vs': col.replace('ex_', ''),
                    'n': len(s),
                    'win_rate': (s > 0).mean(),
                    'mean': s.mean(),
                    'median': s.median(),
                    'p10': s.quantile(0.10),
                    'p25': s.quantile(0.25),
                    'p75': s.quantile(0.75),
                    'p90': s.quantile(0.90),
                    'min': s.min(),
                    'max': s.max(),
                })
        summary = pd.DataFrame(rows)
        print(summary.round(3).to_string(index=False))
        summary.to_excel('excess_summary.xlsx', index=False)

        windows = sorted(self.raw_results.keys())

        # 그래프 1: 윈도우 길이별 초과수익 박스플롯
        fig, axes = plt.subplots(1, 2, figsize=(14, 5))
        for ax, col in zip(axes, ['ex_SPY', 'ex_QQQ']):
            data = [self.raw_results[w][col].astype(float) for w in windows]
            ax.boxplot(data, labels=windows, showmeans=True)
            ax.axhline(0, color='red', linewidth=1)
            ax.set_title(f'Excess return {col}')
            ax.set_xlabel('window (years)')
        plt.tight_layout()
        plt.savefig('excess_boxplot.png')

        # 그래프 2: 시작일별 초과수익 (어느 시기가 결과를 만들었는지)
        fig, axes = plt.subplots(len(windows), 1, figsize=(12, 2.5 * len(windows)), sharex=True)
        for ax, w in zip(axes, windows):
            df = self.raw_results[w]
            ax.plot(df['start'], df['ex_QQQ'].astype(float), label='vs QQQ')
            ax.plot(df['start'], df['ex_SPY'].astype(float), label='vs SPY', alpha=0.6)
            ax.axhline(0, color='red', linewidth=1)
            ax.set_ylabel(f'{w}y')
        axes[0].legend()
        plt.tight_layout()
        plt.savefig('excess_by_start.png')
        plt.show()


    def validation(self):
        """
        base1 = self.load_data_split(self.result_df, '2000-01', '2000-12')
        base1_df = self.logic_base_helper(base1)

        spy1 = self.load_data_split(self.spy_df, '2000-01', '2000-12')
        spy1_df = self.logic_base_helper(spy1)

        qqq1 = self.load_data_split(self.qqq_df, '2000-01', '2000-12')
        qqq1_df = self.logic_base_helper(qqq1)

        base1_df['SPY'] = spy1_df['ER'].values
        base1_df['QQQ'] = qqq1_df['ER'].values

        last_row = base1_df.tail(1)[['date','ER','SPY','QQQ']]

        print(last_row)
        """

        # year
        #self.val_per_years(1)
        #self.val_per_years(2)
        #self.val_per_years(3)
        #self.val_per_years(4)
        #self.val_per_years(5)


        # rolling
        #self.val_per_rolling(1)
        #self.val_per_rolling(2)
        #self.val_per_rolling(3)
        #self.val_per_rolling(4)
        


        df = self.val_per_rolling_month(1)

        df = pd.concat([df, self.val_per_rolling_month(2)], ignore_index=True)
        df = pd.concat([df, self.val_per_rolling_month(3)], ignore_index=True)
        df = pd.concat([df, self.val_per_rolling_month(4)], ignore_index=True)
        df = pd.concat([df, self.val_per_rolling_month(5)], ignore_index=True)
        df = pd.concat([df, self.val_per_rolling_month(6)], ignore_index=True)
        df = pd.concat([df, self.val_per_rolling_month(7)], ignore_index=True)
        df = pd.concat([df, self.val_per_rolling_month(8)], ignore_index=True)
        df = pd.concat([df, self.val_per_rolling_month(9)], ignore_index=True)


        print(df)

        self.excess_distribution()
        """
        df = pd.concat([df, val_per_rolling_month(2)], ignore_index=True)
        df = pd.concat([df, val_per_rolling_month(2)], ignore_index=True)
        df = pd.concat([df, val_per_rolling_month(2)], ignore_index=True)
        df = pd.concat([df, val_per_rolling_month(2)], ignore_index=True)



        self.val_per_rolling_month(10)



        self.val_per_rolling_month(2)
        self.val_per_rolling_month(3)
        self.val_per_rolling_month(4)
        self.val_per_rolling_month(5)
        self.val_per_rolling_month(6)
        self.val_per_rolling_month(7)
        self.val_per_rolling_month(8)
        self.val_per_rolling_month(9)
        """


    def save(self, df):
        df['date'] = pd.to_datetime(df['date']).dt.strftime('%Y-%m-%d')
        df.to_excel('result10.xlsx', index=False)




obj = BackTest()
obj.validation()
#obj.logic_base()
#obj.save()

