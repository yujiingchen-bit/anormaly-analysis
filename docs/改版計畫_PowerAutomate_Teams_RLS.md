# 改版計畫：Power BI × Power Automate × Teams ＋ RLS

> 建立日期：2026-11-20｜預計週末完成（約 2 天）
> 目的：補上面試主管問的「**偵測到之後，下一步要做什麼？**」，並展示我能用 Microsoft workflow 把 AI 結果串進工作流程。

---

## 0. 已準備好的素材（`改版_workflow\`）

| 檔案 | 內容 |
|---|---|
| `workflow_data.xlsx` | 3 張 Excel 表格（Power Automate 只能讀「表格」） |
| └ `tbl_alert_today` | 2010/8/20 的 Top 10 ＋ 指派主管 email |
| └ `tbl_case` | 8/1～8/19 的 72 筆**模擬**案件紀錄（主管判斷、回應時數、狀態） |
| └ `tbl_permission` | RLS 權限對照表（資安長／組裝部／資安部／業務部主管） |
| `adaptive_card_異常通知.json` | Teams 互動卡片範本，可直接貼進 Power Automate |

**模擬案件規則**：答案檔中的內鬼，在犯案期間前後被列入名單 → 確認異常；ITAdmin 有 85% 被判為誤報；其他人 65% 誤報、35% 持續觀察。同一人 14 天內再次進榜會併入同一案件（「進榜天數」+1）。

---

## 1. 改版後的故事線

```
模型每日 Top 10 → Power Automate → Teams 卡片通知主管 → 主管按「確認／誤報／觀察」
→ 自動寫入案件追蹤表 → Power BI「處置追蹤」頁 → 誤報分析回饋模型
                     （全程依 RLS：每位主管只看自己部門）
```

**亮點**：ITAdmin 的 20 件案件裡有 18 件被判為誤報，呼應 README 寫的「ITAdmin 只佔員工 3.5%，卻佔 Top 10 的 36.8%」。
→ 主管回饋證明誤報來源 → 下一版模型加入「跟同職務比」的特徵。

**面試用一句話**：「偵測只是第一步。我設計的是 *偵測 → 通知 → 人工判斷 → 追蹤 → 回饋模型* 的閉環，系統只決定關注順序，判斷由人做，而且每個判斷都留下紀錄。」

---

## Day 1 上午｜確認帳號（15 分鐘）＋ RLS（2–3 小時）

### ① 確認帳號
- [ ] 用中興帳號登入 make.powerautomate.com
- [ ] 用中興帳號登入 Teams
- [ ] 兩個都能用 → 走完整版；不能用 → 見最下方「備案」

### ② RLS
- [ ] 匯入 `tbl_permission`（**不要**和其他表建關聯）
- [ ] Power Query：`tbl_employee[department]` 的空值（14 位高階主管）取代為 `0 - Executive`
- [ ] 補關聯（多對一，連到 `tbl_employee[user_id]`）：`risk_daily`、`top10_daily`、`tbl_case`
  - 原說明寫「選配」，做 RLS 時是**必要**，否則這些表不會被篩選
- [ ] 模型化 → 管理角色 → 新增角色「依登入者篩選」
  - `tbl_employee` 表：
    ```DAX
    [department] IN CALCULATETABLE(VALUES(tbl_permission[department]), tbl_permission[email] = USERPRINCIPALNAME())
    ```
  - `answer_key` 表（只有資安長看得到模型答案）：
    ```DAX
    CONTAINS(tbl_permission, tbl_permission[email], USERPRINCIPALNAME(), tbl_permission[身分], "資安長（全公司）")
    ```
- [ ] 隱藏 `tbl_permission`（報表檢視不需要看到）
- [ ] 以角色檢視 → 勾「其他使用者」，日期選 **2010/8/20**，測試三個身分：

| 身分 | 應該看到的 Top 10 | 示範重點 |
|---|---|---|
| `ciso@demo.com` | 全部 10 人 | 全公司視角 |
| `assembly.mgr@demo.com` | 第 1、2 名 EGD0132、PSF0133 | EGD0132 是真正的內鬼 |
| `security.mgr@demo.com` | 6 位 ITAdmin | 誤報來源，帶出閉環故事 |

> 部門主管看到的排名不連續（如 3、4、5、6、7、10）是正確的，代表「全公司 Top 10 中屬於你部門的人」。

---

## Day 1 下午｜Power Automate ＋ Teams（約 3 小時）

- [ ] 把 `workflow_data.xlsx` 上傳到學校 OneDrive
- [ ] 建立雲端流程：

| 步驟 | 動作 | 設定 |
|---|---|---|
| 1 | 觸發 | 錄影用「手動觸發」（說明上線時改成「週期性：每天 08:00」） |
| 2 | Excel Online (Business)：列出資料表中的資料列 | `tbl_alert_today` |
| 3 | 套用至每一個 | 名稱保持 `Apply_to_each`（卡片 JSON 用這個名字取值）；加條件 `daily_rank <= 3`（錄影只發前 3 名）；設定中開啟**並行** |
| 4 | Teams：張貼調適型卡片並等候回應 | 以 Flow bot 張貼到聊天，收件者填自己（由我扮演所有主管），貼上卡片 JSON |
| 5 | Excel：將資料列新增至資料表 `tbl_case` | `主管判斷` 填 `data.decision`；`判斷說明` 填 `data.note`；`狀態` 用下方運算式 |
| 6（加分） | 條件：選「確認異常」 | 再發 Teams 訊息給「資安調查」或 HR，示範升級處理 |

狀態運算式：
```
if(equals(body('張貼調適型卡片並等候回應')?['data']?['decision'],'誤報'),'已結案',
 if(equals(body('張貼調適型卡片並等候回應')?['data']?['decision'],'確認異常'),'調查中','觀察中'))
```
（`body('…')` 裡的名稱要換成步驟 4 實際的動作名稱，空格改成底線）

- [ ] 實際跑一次：Teams 收到卡片 → 送出判斷 → Excel 多一列

---

## Day 2 上午｜Power BI「處置追蹤」頁（約 2 小時）

- [ ] 用 OneDrive 同步後的本機路徑讀取 `tbl_case`
- [ ] 量值：
  ```DAX
  案件數 = COUNTROWS(tbl_case)
  誤報率 = DIVIDE(CALCULATE([案件數], tbl_case[主管判斷] = "誤報"), [案件數])
  平均回應時數 = AVERAGE(tbl_case[回應時數])
  逾時件數 = CALCULATE([案件數], tbl_case[超過48小時] = "是")
  ```
- [ ] 卡片：案件數、調查中、誤報率、平均回應時數、逾時件數
- [ ] 堆疊橫條圖：Y 軸 `role`、圖例 `主管判斷`（ITAdmin 誤報一眼可見）
- [ ] 資料表：案件明細
- [ ] 頁尾文字：「誤報集中於 ITAdmin → 下一版模型加入『跟同職務比』」
- [ ] 端到端測試：Teams 送出判斷 → Power BI 重新整理 → 新案件出現

---

## Day 2 下午｜重錄 Demo ＋ 更新作品集

### 影片腳本（約 2 分 30 秒，無聲＋章節字幕）

| 時間 | 畫面 | 字幕重點 |
|---|---|---|
| 0:00 | Teams 跳出卡片 | 開場就放行動畫面：「早上 8 點，主管收到今天要關心的人」 |
| 0:15 | 卡片連結 → Power BI 主儀表板 | 沿用現有片段：EGD0132 第 1 名 |
| 0:35 | 鑽研到員工頁、上網頁 | 證據：求職網站（剪現有影片） |
| 1:05 | 回 Teams 選「確認異常」並送出 | 「判斷由人做，系統只排順序」 |
| 1:20 | Excel 多一筆 → 處置追蹤頁 | 「每個判斷都留紀錄」 |
| 1:40 | RLS 切換三個身分 | 「同一份報表，主管只看自己部門」 |
| 2:10 | ITAdmin 誤報長條圖 | 「主管回饋 → 找出誤報來源 → 修正模型」 |

- [ ] 錄影：Win+Alt+R 或剪取工具（錄影模式）
- [ ] 剪輯與字幕：Clipchamp（Windows 內建）
- [ ] 現有 demo 的 EGD0132、CAH0936 片段直接剪進來，不用重錄

### 作品集頁面（`netlify上傳\index.html`）
- [ ] 頂部技術標籤加上 `Power Automate`、`Teams`、`RLS`
- [ ] 新增章節「**偵測之後：處置閉環**」：流程圖＋卡片截圖＋ITAdmin 誤報發現
- [ ] 「本專題現況 vs 上線所需」表格：「通知與處置」「權限控管」兩列標 ✓
- [ ] 註明：案件判斷為依答案檔與規則**模擬**的資料，用來驗證流程，不是真實主管回饋
- [ ] 更新影片右側章節與時間點
- [ ] 更新 README、推上 GitHub、重新部署 Netlify

> 錄好影片、截好圖後 → 請 Claude 幫忙改 `index.html` 和 README。

---

## 備案：學校帳號不能用 Teams 時

- RLS 和處置追蹤頁照做（直接用現成的 `tbl_case`）
- 卡片：到 adaptivecards.io/designer 貼上 JSON 預覽並截圖，作品集說明為「流程設計稿」
- 效果會打折，所以 Day 1 一開始先花 15 分鐘確認帳號

---

## 延伸（之後有空再做）
- Fabric 60 天試用：發佈到 Power BI Service、排程重新整理、報表內放 Power Automate 按鈕「建立調查案件」
- SQL Server 層 RLS（`CREATE SECURITY POLICY`）→「報表層＋資料庫層雙重權限控管」
- 把權限對照表、案件表從 Excel 移到 SQL Server
