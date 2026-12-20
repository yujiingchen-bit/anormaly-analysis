"""
08_baseline_nested.py
第 8 步：回應老師回饋第七點第 1、2 項

一、Baseline：同一把尺（290 天、45 名評分內鬼、同標籤、每天最多 10 人）比較
    隨機抽 10 人、USB 使用次數排名、下班後登入次數排名、USB 偏離量排名，與 RF 名單
二、巢狀時間滾動：每個測試月只用「之前月份」的結果，從 7 條名單規則中選一條，再考當月
    模型與每日分數不變（risk_daily.csv），只重新決定名單規則

輸入：output/labels.parquet、output/features.parquet、output/powerbi/risk_daily.csv
輸出：output/baseline_results.csv、output/nested_rule_log.csv、output/nested_rule_results.csv

執行方式（在 MachineLearning 資料夾裡）：
  python scripts/08_baseline_nested.py
"""
import numpy as np
import pandas as pd

from pathlib import Path
OUT = Path(__file__).resolve().parents[1] / 'output'
EVAL_PRE = 30
FIRST_OK = pd.Timestamp('2010-08-01') + pd.Timedelta(days=EVAL_PRE)


def load():
    lab = pd.read_parquet(f'{OUT}/labels.parquet')
    risk = pd.read_csv(f'{OUT}/powerbi/risk_daily.csv', parse_dates=['date'])
    feat = pd.read_parquet(f'{OUT}/features.parquet', columns=['user_id', 'date', 'usb_cnt', 'ah_logon_cnt', 'z30d_usb_cnt'])
    s = (risk.merge(lab[['user_id', 'date', 'phase', 'days_from_first', 'first_mal', 'scenario']],
                    on=['user_id', 'date'], how='left')
             .merge(feat, on=['user_id', 'date'], how='left'))
    s['eval_pos'] = ((s['phase'] == 'during') |
                     ((s['days_from_first'] >= -EVAL_PRE) & (s['days_from_first'] < 0)))
    s['month'] = s['date'].dt.to_period('M')
    return s.reset_index(drop=True)


def top_k(s, col, k=10, rng=None, positive_only=True):
    """每天依 col 由大到小取前 k 名；同分隨機；positive_only 時只取 col>0 的人。"""
    rng = rng or np.random.default_rng(0)
    tie = rng.random(len(s))
    tmp = pd.DataFrame({'date': s['date'], 'v': s[col].fillna(0), 't': tie})
    tmp = tmp.sort_values(['date', 'v', 't'], ascending=[True, False, False])
    tmp['r'] = tmp.groupby('date').cumcount() + 1
    a = tmp['r'] <= k
    if positive_only:
        a &= tmp['v'] > 0
    return a.reindex(s.index)


def evaluate(s, alert, insiders=None):
    alert = alert.astype(bool)
    ev = s['user_id'].isin(insiders) if insiders is not None else s['first_mal'] >= FIRST_OK
    ins = s[ev].drop_duplicates('user_id').set_index('user_id')[['scenario', 'first_mal']]
    hit = s[alert & s['eval_pos'] & ev].groupby('user_id')['date'].min()
    lead = (ins['first_mal'] - hit.reindex(ins.index)).dt.days
    pre = lead[lead >= 1]
    tp = int((alert & s['eval_pos']).sum()); fp = int((alert & ~s['eval_pos']).sum())
    fn = int((~alert & s['eval_pos']).sum()); tn = int((~alert & ~s['eval_pos']).sum())
    per_day = alert.groupby(s['date']).sum()
    wd = per_day[per_day.index.dayofweek < 5]
    return {
        '評估人數': len(ins),
        '犯案前抓到': len(pre),
        '犯案當天': int((lead == 0).sum()),
        '犯案後': int((lead < 0).sum()),
        '未偵測': int(lead.isna().sum()),
        '提早中位數_犯案前者': pre.median() if len(pre) else np.nan,
        '舊中位數_45人': lead.median(),
        '至少提早6天': int((lead >= 6).sum()),
        'TP': tp, 'FP': fp, 'FN': fn, 'TN': tn,
        'Precision': tp / (tp + fp) if tp + fp else np.nan,
        'Recall人天': tp / (tp + fn),
        '每日平均': per_day.mean(), '工作日平均': wd.mean(), '每日最大': per_day.max(),
        '每抓到1人查核人次': (tp + fp) / len(pre) if len(pre) else np.nan,
    }


# ════ 一、Baseline ════
s = load()
rows = {}
rows['RF：Top 10 且分數 ≥ 0.2（採用）'] = evaluate(s, (s.daily_rank <= 10) & (s.risk_score >= 0.2))
rows['RF：Top 10（原版）'] = evaluate(s, s.daily_rank <= 10)
rows['USB 使用次數 Top 10'] = evaluate(s, top_k(s, 'usb_cnt'))
rows['下班後登入次數 Top 10'] = evaluate(s, top_k(s, 'ah_logon_cnt'))
rows['USB 偏離量（比自己平常多）Top 10'] = evaluate(s, top_k(s, 'z30d_usb_cnt'))
# 隨機：每天抽 10 人，重複 200 次取平均與範圍
rand = []
for seed in range(200):
    rng = np.random.default_rng(seed)
    s['_r'] = rng.random(len(s))
    rand.append(evaluate(s, top_k(s, '_r', rng=rng, positive_only=False)))
R = pd.DataFrame(rand)
rows['隨機每天 10 人（200 次平均）'] = R.mean(numeric_only=True).to_dict()
res = pd.DataFrame(rows).T
pd.set_option('display.width', 250)
print(res.round(3).to_string())
print('\n隨機 犯案前抓到 範圍', R['犯案前抓到'].min(), R['犯案前抓到'].max(), 'P5-P95', R['犯案前抓到'].quantile([.05,.95]).tolist(),
      'Precision 範圍', R.Precision.min().round(4), R.Precision.max().round(4))
print('USB>0 人天占比', (s.usb_cnt>0).mean(), ' ah_logon>0', (s.ah_logon_cnt>0).mean())
res.to_csv(OUT / 'baseline_results.csv', encoding='utf-8-sig')


# ════ 二、巢狀時間滾動選名單規則 ════
RULES = {
    '分數 ≥ 0.7': s.risk_score >= 0.7, '分數 ≥ 0.5': s.risk_score >= 0.5, '分數 ≥ 0.3': s.risk_score >= 0.3,
    'Top 5': s.daily_rank <= 5, 'Top 10 且 ≥ 0.3': (s.daily_rank <= 10) & (s.risk_score >= 0.3),
    'Top 10（原版）': s.daily_rank <= 10, 'Top 10 且 ≥ 0.2': (s.daily_rank <= 10) & (s.risk_score >= 0.2),
}
DEFAULT = 'Top 10（原版）'; MIN_INS = 5
months = sorted(s.month.unique())
final = pd.Series(False, index=s.index); log = []
for m in months:
    cut = m.start_time
    val = s.date < cut
    vins = s.loc[val & (s.first_mal >= FIRST_OK) & (s.first_mal < cut), 'user_id'].unique()
    if len(vins) < MIN_INS:
        pick, note = DEFAULT, f'驗證內鬼僅 {len(vins)} 人，用預設'
    else:
        sv = s[val]; cand = []
        for k, a in RULES.items():
            r = evaluate(sv, a[val], insiders=vins)
            cand.append((k, r['每日最大'], r['舊中位數_45人'], r['Precision'], r['犯案前抓到']))
        c = pd.DataFrame(cand, columns=['rule', 'max', 'med', 'prec', 'pre'])
        ok = c[(c['max'] <= 10) & (c['med'] > 5)]
        if len(ok):
            pick = ok.sort_values('prec', ascending=False).iloc[0].rule; note = f'驗證內鬼 {len(vins)} 人；{len(ok)} 條符合標準'
        else:
            c2 = c[c['max'] <= 10].sort_values(['med', 'prec'], ascending=False)
            pick = c2.iloc[0].rule; note = f'驗證內鬼 {len(vins)} 人；無規則中位數 > 5，取最早者'
    log.append((str(m), pick, note))
    final |= RULES[pick] & (s.month == m) & (s.daily_rank <= 10)   # 每日 10 人為硬上限
for l in log: print(l)
res = {'巢狀驗證（每月只用之前月份選規則）': evaluate(s, final),
       '原做法：全期選出 Top 10 且 ≥ 0.2': evaluate(s, RULES['Top 10 且 ≥ 0.2'])}
# 只看「有經過選擇」的月份（排除用預設的月份）
sel_months = [pd.Period(m) for m, p, n in log if '預設' not in n]
ins_sel = s.loc[(s.first_mal >= FIRST_OK) & s.first_mal.dt.to_period('M').isin(sel_months), 'user_id'].unique()
res['巢狀（僅選擇月份的內鬼）'] = evaluate(s, final, insiders=ins_sel)
res['原做法（同一批內鬼）'] = evaluate(s, RULES['Top 10 且 ≥ 0.2'], insiders=ins_sel)
out = pd.DataFrame(res).T
print(out.round(3).to_string())
pd.DataFrame(log, columns=['測試月', '選到規則', '說明']).to_csv(OUT / 'nested_rule_log.csv', index=False, encoding='utf-8-sig')
out.to_csv(OUT / 'nested_rule_results.csv', encoding='utf-8-sig')
