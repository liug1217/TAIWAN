# 新台灣網頁（Blender → 網頁）

`新台灣.html` 顯示 Blender 做好的模型，目標是跟 Blender 算圖看起來一樣。

## 流程（穩定做法）

1. **Blender 建模**（`lab/` 或 `game/`），存 `.blend`（裡面要有算圖相機）。
2. **匯出**：烘貼圖 + glTF
   ```powershell
   & "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" -b lab\bridge_parapet\bridge_parapet.blend --factory-startup -P tools\export_web.py -- web\parapet 2048
   ```
   產生 `web/parapet/`：`model.glb`、`sky.hdr`、`cameras.json`、`ref/`（Blender 算圖）、`tex/`（烘好的貼圖）。
3. **開網頁**：瀏覽器不能用 `file://` 讀模型，要用本機伺服器（用 Blender 內附的 Python，不用另外裝）
   ```powershell
   & "C:\Program Files\Blender Foundation\Blender 5.3\5.3\python\bin\python.exe" -m http.server 8765 --bind 127.0.0.1
   ```
   然後開 <http://127.0.0.1:8765/新台灣.html>

## 為什麼這樣做

| 項目 | 做法 | 理由 |
|---|---|---|
| 材質 | Cycles 烘成底色／粗糙度／法線／遮蔽貼圖 | 程式節點 glTF 帶不過去 |
| 格式 | Blender 內建 glTF 2.0 匯出 `.glb` | 業界標準，three.js 官方支援 |
| 打光 | Blender 世界算成 `sky.hdr` 當環境光 | 光一樣，顏色才會一樣 |
| 色調 | 兩邊都用 AgX，曝光照 Blender（2^檔數） | 同一套色調曲線 |
| 函式庫 | three.js 固定版本放在 `web/vendor/three/` | 不靠網路 CDN，版本不會自己變 |

## 已知差異
- 網頁沒有 Cycles 的光線追蹤：陰影、反彈光靠烘好的遮蔽貼圖補，近看凹處會稍微不同。
- three.js 的 AgX 跟 Blender 很接近，但不是逐像素一樣。
