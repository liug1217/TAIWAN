# 產生貼進 Kaggle Notebook 的一行程式碼：kaggle_bake.py + 最新 export_world.py + 已經有 BC7 的圖集名單（壓縮後 base64）。
# 用法（Blender 內附的 Python 或任何 Python 3）：python tools/kaggle_cell.py [區名，預設 yuanshan] [PART_N，預設 2]
# 輸出：kaggle_upload/cell_<區>.txt（PART_K=0 那行；第二台把開頭的 PART_K=0 改 1）
import base64
import glob
import os
import sys
import zlib

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
zone = sys.argv[1] if len(sys.argv) > 1 else "yuanshan"
n = int(sys.argv[2]) if len(sys.argv) > 2 else 2
exp = open(os.path.join(root, "tools", "export_world.py"), encoding="utf-8").read()
done = sorted(os.path.basename(p)[:-len("_color.bc7")]
              for p in glob.glob(os.path.join(root, "web", zone, "tex", "uq2_*_color.bc7")))
bake = open(os.path.join(root, "tools", "kaggle_bake.py"), encoding="utf-8").read()
src = f"EXPORT_SRC={exp!r}\nDONE={done!r}\nZONE={zone!r}\n" + bake
b = base64.b64encode(zlib.compress(src.encode("utf-8"), 9)).decode()
line = f"PART_K=0;PART_N={n};import base64,zlib;exec(zlib.decompress(base64.b64decode('{b}')).decode())"
os.makedirs(os.path.join(root, "kaggle_upload"), exist_ok=True)
dst = os.path.join(root, "kaggle_upload", f"cell_{zone}.txt")
open(dst, "w").write(line)
compile(zlib.decompress(base64.b64decode(b)).decode(), "cell", "exec")   # 自我檢查：解得回來、語法對
print("已有 BC7", len(done), "張；", len(line), "字 →", dst)
