# 台灣 1:1 — 工作流程

目標：做出跟真實一樣的台灣 1:1 遊戲場景。先從國道一號圓山段開始。

## 資料夾

| 資料夾 | 用途 |
|---|---|
| `osm/` | OpenStreetMap 原始資料與換算後座標（TWD97 / EPSG:3826，Blender 1 單位 = 1 公尺） |
| `lab/` | **實驗區**。每個元件一個子資料夾（例如 `lab/guardrail_nj/`），在這裡反覆調整到跟照片一樣 |
| `game/assets/` | **正式物件區**。實驗通過的元件才搬進來，遊戲場景只引用這裡的東西 |
| `game/world/` | **建造區**。用 OSM 資料把 `game/assets/` 的物件擺成真實道路（例如 `game/world/yuanshan/`），不在這裡做物件 |
| `tools/` | 腳本：OSM 擷取、Blender 執行器、`bezier_road.py`（OSM 折線 → 平滑貝茲道路曲線，所有轉彎都用它）、`export_web.py`（單一元件 → 網頁）、`export_world.py`（整個建造區 → 網頁） |
| `web/` + `新台灣.html` | **網頁版**。Blender 模型烘貼圖轉 glTF，用本機固定版本 three.js 顯示，可跟 Blender 算圖疊圖比對（見 `web/README.md`） |

## 做法（參考 note 東京車站文章）

1. **先把一個元件做到滿意，再推廣。** 護欄做好之後，全台灣的高速公路都重複使用，不在每個場景重建。
2. **用照片比對，不用感覺。** 每個實驗資料夾都有 `refs/`（參考照片：使用者拍的、Google 街景截圖）。
   Blender 腳本會用跟照片相近的鏡頭算圖到 `renders/`，並排比對形狀、顏色、角度。
3. **建模和檢查分開。** 建模腳本產生成品；比對時另外逐項列出「哪裡看起來假」，再改參數。
4. **全部參數化。** 尺寸、縫隙、材質都在腳本最上面的參數區，改數字重跑就好，不手動拉模型。

## 執行 Blender（不用開視窗）

```powershell
powershell -File tools\blender_run.ps1 lab\guardrail_nj\build_nj_barrier.py
```

輸出：`.blend` 檔、`renders/` 算圖、`.glb`（給遊戲引擎）。

## 元件狀態

| 元件 | 位置 | 狀態 |
|---|---|---|
| 紐澤西混凝土護欄（中央分隔） | `game/assets/roadside/nj_barrier/`（實驗：`lab/guardrail_nj_v2/`，舊版 `lab/guardrail_nj/`） | m4c 已搬入正式區（4 層材質，SOP 見 `SOP_建模流程.md`） |
| 柏油路面材質 | `game/assets/roads/asphalt/`（去裂縫的 asphalt_02） | 已搬入，材質寫在建造腳本 |
| 橋外側護牆＋鋼管欄杆 | `game/assets/roadside/bridge_parapet/`（實驗：`lab/bridge_parapet/`，`promote.py` 搬入） | p1e 已搬入（2026-12-06）：單元 `BP_Module` = 護牆一段 5.55 m＋兩支支架＋兩節鋼管 |
| 護牆尾端彎管 | `game/assets/roadside/bridge_parapet/bridge_parapet_end.blend`（實驗：`lab/pipe_rail_end/`，`build.py asset` 搬入） | 2026-12-06 搬入：`BP_Module_EndX`（+x 端彎下）、`BP_Module_Start`（−x 端彎下），場景裡每側護牆頭尾各一段 |
| 防眩板綠色支柱（護欄上方） | `game/assets/roadside/glare_post/`（實驗：`lab/glare_post/`，`build.py asset` 搬入） | m7 搬入（2026-12-06）：圓角板＋兩條直肋＋螺栓、圓背楔形加勁板、圓角底板；每 4 m 一支 |
| 重慶北路三段西側房子（Shih Hsin、灰屋、龍駿汽車、大展當鋪） | `game/assets/buildings/cq_west_row/`（實驗：`lab/cq_west_row/`，`build.py asset` 搬入） | m2 搬入（2026-12-07）：4 層材質＋照街景畫的招牌；集合 `CQ_West_Row`、根物件 `CQ_West_Row_Root`（原點 = OSM 949711639 南端前緣，x 沿街往北） |

## 建造狀態

| 路段 | 位置 | 狀態 |
|---|---|---|
| 國道一號 圓山大橋主線（OSM 49134093 / 49164288） | `game/world/yuanshan/build_world.py` | w2：對街景修正路肩（內 1.1 m、外 0.85 m）、加橋外側護牆與鋼欄杆、柏油亮度對街景；相機與街景同位置比對（`refs/`、`renders/w2_sheet.png`） |
| 國道一號 圓山大橋 w4 | `game/world/yuanshan/build_world.py` | 橋外側換成正式區的精細護牆（302 個單元），舊的方條護牆／方鋼欄杆拿掉；網頁版 `tools/export_world.py` → `web/yuanshan/` |
| 國道一號 圓山大橋 w5 | 同上 | 主線與汐五高架的轉彎全部改用貝茲曲線（`tools/bezier_road.py`，每 20 m 一段、曲率連續），Blender 裡有 `Bezier_*` 曲線物件可看可調 |
| 國道一號 圓山大橋 w6 | 同上 | 刪除路面字「中山高速」（實際不存在）；網頁版護欄不再共用貼圖：外側護牆 302 段、中央護欄 210 段每段各烘自己的貼圖（Blender 每段隨機值不同的髒污），BC1 壓縮圖集 `web/yuanshan/tex/uq_*.bc1` |
| 國道一號 圓山大橋 w7 | 同上 | 防眩支柱粗模換成正式區精細防眩板；外側護牆頭尾換成尾端彎管單元 |
| 圓山大橋周邊粗模 | `game/world/yuanshan/blockouts.py` | w3：汐五高架（OSM）、路燈、綠色防眩支柱、建國北路牌、地面／基隆河／綠地／城市方塊、車流方塊 — 全部是粗模，之後逐項到 `lab/` 精細建模替換 |
