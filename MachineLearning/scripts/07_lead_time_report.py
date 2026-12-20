"""
07_lead_time_report.py
第 7 步：把「提早天數」拆開來報告（回應老師回饋第五點）

為什麼要做：
  「提早天數中位數 6 天」只代表排在中間的那個人，不代表每個人都有 6 天。
  這裡改成三件事一起報：
    1. 每個評估內鬼的結果分四類：犯案前預警／犯案當天／犯案後才發現／評估期間完全未偵測
       （未偵測者另外標記，不填成 0 天）
    2. 只看「犯案前預警」者的提早天數分布（最小、P25、中位數、P75、最大）
    3. 全部 45 人中，至少提早 1、3、5、6、7、10、14 天被預警的比例
       → 對應不同的「處理所需天數」設定，不只看一個中位數

處理所需天數（專案設定，非實證）：
  假設收到警報後需 1 天查紀錄、2 天確認原因、2 天主管審核，共 5 天，
  所以要「提早 ≥ 6 天」才來得及處理。這是說明用的假設，沒有實際工作流程數據，
  因此同時列出不同天數的結果。

量尺與步驟 4 相同：
  評估窗 ＝ 第一次犯案前 30 天～最後一次犯案日；提早天數 ＝ 第一次犯案日 − 評估窗內第一次被列入名單的日子
  注意：評估窗從犯案前 30 天開始，所以 30 天是上限（30 天＝「至少 30 天」）

輸入：output/labels.parquet、output/powerbi/risk_daily.csv（步驟 5 的每日分數）
輸出：output/lead_time_summary.csv      每條名單規則一列：四類人數、分布、至少提早 N 天比例
      output/lead_time_by_insider.csv   每條規則 × 每個內鬼：第一次預警日、提早天數、分類
      figures/fig9_lead_time_distribution.png

執行方式（在 MachineLearning 資料夾裡）：
  python scripts/07_lead_time_report.py
"""
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / 'output'
FIG = BASE / 'figures'
FIG.mkdir(exist_ok=True)

EVAL_PRE = 30                                   # 與步驟 4 相同
FIRST_OK = pd.Timestamp('2010-08-01') + pd.Timedelta(days=EVAL_PRE)
HANDLE_DAYS = 5                                 # 專案設定：處理所需天數（假設）
THRESHOLDS = [1, 3, 5, 6, 7, 10, 14]
SCENARIO_NAME = {1: '情境1 洩密', 2: '情境2 跳槽', 3: '情境3 報復'}
ADOPTED = 'Top 10 且分數 ≥ 0.2（採用）'

# ── 讀資料 ────────────────────────────────────────────────
lab = pd.read_parquet(OUT / 'labels.parquet')
risk = pd.read_csv(OUT / 'powerbi' / 'risk_daily.csv', parse_dates=['date'])
s = risk.merge(lab[['user_id', 'date', 'phase', 'days_from_first']], on=['user_id', 'date'], how='left')
s['eval_pos'] = ((s['phase'] == 'during') |
                 ((s['days_from_first'] >= -EVAL_PRE) & (s['days_from_first'] < 0)))

ins = (lab[lab['first_mal'] >= FIRST_OK].drop_duplicates('user_id')
       .set_index('user_id')[['scenario', 'first_mal', 'last_mal']])
ins['scenario'] = ins['scenario'].astype(int)
ins['最後仍在排名日'] = s[s['user_id'].isin(ins.index)].groupby('user_id')['date'].max()

RULES = {   # 與報告第 ⑤ 節同樣 7 條規則
    '分數 ≥ 0.7':          s['risk_score'] >= 0.7,
    '分數 ≥ 0.5':          s['risk_score'] >= 0.5,
    '分數 ≥ 0.3':          s['risk_score'] >= 0.3,
    'Top 5':               s['daily_rank'] <= 5,
    'Top 10 且分數 ≥ 0.3': (s['daily_rank'] <= 10) & (s['risk_score'] >= 0.3),
    'Top 10（原版）':       s['daily_rank'] <= 10,
    ADOPTED:               (s['daily_rank'] <= 10) & (s['risk_score'] >= 0.2),
}

summary, by_ins = [], []
for name, alert in RULES.items():
    hit = s[alert & s['eval_pos'] & s['user_id'].isin(ins.index)]
    d = ins.copy()
    d['第一次預警日'] = hit.groupby('user_id')['date'].min()
    d['提早天數'] = (d['first_mal'] - d['第一次預警日']).dt.days        # 未偵測者保持空白，不填 0
    d['分類'] = np.select([d['提早天數'] >= 1, d['提早天數'] == 0, d['提早天數'] < 0],
                          ['犯案前預警', '犯案當天', '犯案後才發現'], '評估期間完全未偵測')
    d['達上限30天'] = d['提早天數'] >= EVAL_PRE
    d['規則'] = name
    by_ins.append(d.reset_index())

    pre = d.loc[d['分類'] == '犯案前預警', '提早天數']
    n = len(d)
    row = {
        '規則': name,
        '每日平均排查人數': round(alert.groupby(s['date']).sum().mean(), 1),
        '評估人數': n,
        '犯案前預警': len(pre),
        '犯案當天': int((d['分類'] == '犯案當天').sum()),
        '犯案後才發現': int((d['分類'] == '犯案後才發現').sum()),
        '完全未偵測': int((d['分類'] == '評估期間完全未偵測').sum()),
        '舊算法_中位數(45人,當天=0)': d['提早天數'].median(),
        '犯案前預警者_最小': pre.min(), '犯案前預警者_P25': pre.quantile(.25),
        '犯案前預警者_中位數': pre.median(), '犯案前預警者_P75': pre.quantile(.75),
        '犯案前預警者_最大': pre.max(),
    }
    for k in THRESHOLDS:
        c = int((d['提早天數'] >= k).sum())
        row[f'至少提早{k}天'] = f'{c}/{n}（{c / n:.0%}）'
    summary.append(row)

summ = pd.DataFrame(summary)
detail = pd.concat(by_ins, ignore_index=True)
summ.to_csv(OUT / 'lead_time_summary.csv', index=False, encoding='utf-8-sig')
detail.to_csv(OUT / 'lead_time_by_insider.csv', index=False, encoding='utf-8-sig')

# ── 採用規則：依情境拆開 ──────────────────────────────────
a = detail[detail['規則'] == ADOPTED]
print('採用規則，依情境：')
for sc, g in a.groupby('scenario'):
    pre = g.loc[g['分類'] == '犯案前預警', '提早天數']
    print(f'  {SCENARIO_NAME[sc]}：{len(g)} 人｜犯案前 {len(pre)}、當天 {(g["分類"] == "犯案當天").sum()}'
          f'｜中位數 {pre.median():.0f} 天（{pre.min():.0f}～{pre.max():.0f}）'
          f'｜至少提早 {HANDLE_DAYS + 1} 天 {(g["提早天數"] > HANDLE_DAYS).sum()}/{len(g)}')
print()
print(summ.to_string(index=False))

# ── 圖 9：左＝每個人的提早天數（依情境）；右＝至少提早 N 天的比例 ───
plt.rcParams['font.sans-serif'] = ['Microsoft JhengHei', 'Noto Sans CJK TC', 'Noto Sans CJK SC', 'sans-serif']
plt.rcParams['axes.unicode_minus'] = False
COL = {1: '#2a78b5', 2: '#e08a1e', 3: '#3b9a5a'}
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.2), gridspec_kw={'width_ratios': [1.25, 1]})

rng = np.random.default_rng(0)
for i, sc in enumerate([1, 2, 3]):
    g = a[a['scenario'] == sc]
    y = g['提早天數'].values
    x = i + rng.uniform(-0.18, 0.18, len(y))
    ax1.scatter(x[y >= 1], y[y >= 1], s=46, color=COL[sc], edgecolor='white', lw=.6, zorder=3)
    ax1.scatter(x[y == 0], y[y == 0], s=46, facecolor='white', edgecolor=COL[sc], lw=1.4, zorder=3)
    pre = y[y >= 1]
    ax1.hlines(np.median(pre), i - .3, i + .3, color='#333', lw=2, zorder=4)
    ax1.text(i + .32, np.median(pre), f'{np.median(pre):.0f} 天', va='center', fontsize=10, color='#333')
ax1.axhspan(0.5, HANDLE_DAYS + 0.5, color='#d9534f', alpha=.07, zorder=0)
ax1.axhline(HANDLE_DAYS + 0.5, color='#d9534f', ls='--', lw=1)
ax1.text(2.45, HANDLE_DAYS + 1.2, f'處理需 {HANDLE_DAYS} 天（專案假設）', ha='right', fontsize=9, color='#d9534f')
ax1.set_xticks([0, 1, 2], [f'{SCENARIO_NAME[k]}\n(n={(a["scenario"] == k).sum()})' for k in (1, 2, 3)])
ax1.set_ylabel('提早天數（第一次犯案日 − 第一次預警日）')
ax1.set_ylim(-2, 32)
ax1.set_title('每個內鬼的提早天數　黑線＝犯案前預警者中位數\n空心點＝犯案當天才進名單（非預警，不計入中位數）；30 天為評估上限',
              fontsize=10.5, loc='left')
ax1.spines[['top', 'right']].set_visible(False)

ks = np.arange(1, 31)
for name, ls, c in [(ADOPTED, '-', '#222'), ('Top 5', '--', '#888'), ('分數 ≥ 0.7', ':', '#888')]:
    g = detail[detail['規則'] == name]
    ax2.step(ks, [(g['提早天數'] >= k).mean() for k in ks], where='post', ls=ls, color=c, lw=2 if c == '#222' else 1.4,
             label=name)
for k in [1, 3, 5, 7]:
    v = (a['提早天數'] >= k).mean()
    ax2.plot(k, v, 'o', color='#222', ms=5)
    ax2.annotate(f'≥{k} 天：{v:.0%}', (k, v), xytext=(8, 4), textcoords='offset points', fontsize=9)
ax2.axvline(HANDLE_DAYS + 1, color='#d9534f', ls='--', lw=1)
ax2.set_xlabel('至少提早 N 天')
ax2.set_ylabel('45 名評估內鬼中的比例')
ax2.set_ylim(0, 1)
ax2.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1))
ax2.set_title('全部 45 人中，至少提早 N 天被預警的比例', fontsize=10.5, loc='left')
ax2.legend(frameon=False, fontsize=9, loc='upper right')
ax2.spines[['top', 'right']].set_visible(False)

fig.tight_layout()
fig.savefig(FIG / 'fig9_lead_time_distribution.png', dpi=200)
print(f'\n已輸出 {OUT / "lead_time_summary.csv"}、lead_time_by_insider.csv、{FIG / "fig9_lead_time_distribution.png"}')
