# Kaggle 分段烘焙：只烘「還沒有 BC7」的每段護欄圖集，已經有 BC7 的不再跑。
# 用法：本機跑 tools\kaggle_cell.ps1 → 產生一行程式碼，貼進 Notebook 的程式格（GPU、Internet 開、Add Data 加入資料集）。
#   那一行裡面已經包好最新的 export_world.py（EXPORT_SRC）和本機已經有 BC7 的圖集名單（DONE）。
# 每台 Notebook 只改 PART_K（0、1…），PART_N = 總共開幾台；Save Version → Save & Run All。
# 跑完在 Output 下載 tex_partK.zip，解壓到 web/<區>/tex/，本機再跑一次 export_world.py（不加 rebake）→ PNG 壓成 BC7 並匯出。
PART_K = globals().get("PART_K", 0)
PART_N = globals().get("PART_N", 2)
ZONE = globals().get("ZONE", "yuanshan")
EXPORT_SRC = globals().get("EXPORT_SRC")      # 最新的 export_world.py（資料集裡那份可能是舊的）
DONE = globals().get("DONE", [])              # 已經有 BC7 的圖集（uq2_<tag>_<NN>），放空檔佔位 → 不會再烘

import glob
import os
import subprocess
import threading
import time

BL_VER, BL_FULL = "5.3", "5.3.0"
W = "/kaggle/working"
os.chdir(W)


def mem_watch():                              # 每 15 秒印一次記憶體，被砍時看得出是不是爆記憶體
    while True:
        m = dict(l.split(":") for l in open("/proc/meminfo"))
        tot, av = (int(m[k].split()[0]) // 1024 for k in ("MemTotal", "MemAvailable"))
        print(f"[mem] 用了 {tot - av} / {tot} MB", flush=True)
        time.sleep(15)


threading.Thread(target=mem_watch, daemon=True).start()

if not os.path.exists(f"{W}/blender/blender"):
    url = f"https://download.blender.org/release/Blender{BL_VER}/blender-{BL_FULL}-linux-x64.tar.xz"
    subprocess.run(f"wget -q {url} -O bl.tar.xz && tar xf bl.tar.xz && mv blender-{BL_FULL}-linux-x64 blender && rm bl.tar.xz",
                   shell=True, check=True)
    subprocess.run("apt-get -qq install -y libxi6 libxkbcommon0 libsm6 libxrender1 libgl1 > /dev/null 2>&1", shell=True)
print("blender ok", flush=True)

src = glob.glob(f"/kaggle/input/**/{ZONE}_world.blend", recursive=True)
if not src:                                   # 資料集若還是 zip 沒自動解壓
    z = glob.glob(f"/kaggle/input/**/{ZONE}.zip", recursive=True)[0]
    subprocess.run(f"unzip -q -o {z} -d {W}/repo", shell=True, check=True)
    blend = f"{W}/repo/game/world/{ZONE}/{ZONE}_world.blend"
else:
    blend = src[0]                            # 直接讀唯讀的 input，不複製（省空間）
os.makedirs(f"{W}/tools", exist_ok=True)
script = f"{W}/tools/export_world.py"
if EXPORT_SRC:
    open(script, "w", encoding="utf-8").write(EXPORT_SRC)
else:
    subprocess.run(f"cp {os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(blend))))}/tools/*.py {W}/tools/",
                   shell=True, check=True)

out = f"{W}/out"
os.makedirs(f"{out}/tex", exist_ok=True)
for stem in DONE:                             # 佔位空檔：atlas_done 看到 .bc7 就跳過
    for k in ("color", "normal", "orm"):
        open(f"{out}/tex/{stem}_{k}.bc7", "wb").close()

cmd = [f"{W}/blender/blender", "-b", blend, "--factory-startup",
       "--python-exit-code", "1", "-P", script, "--", out, "uq_only", f"part={PART_K}/{PART_N}"]
p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
for line in p.stdout:
    if not any(s in line for s in ("Fra:", "Sample", "Deprecation", "use_nodes")):
        print(line, end="", flush=True)
p.wait()
print("exit", p.returncode, flush=True)
# 只帶回這次烘出來的：PNG 母檔、手機 JPG、段落名單（佔位的空 .bc7 不帶）
subprocess.run(f"cd {out}/tex && zip -q {W}/tex_part{PART_K}.zip uq2_*.png uq2_*_lo.jpg uq2_*.json", shell=True)
subprocess.run(f"rm -rf {W}/blender {W}/out {W}/tools {W}/repo", shell=True)   # Output 只留結果 zip
print(os.listdir(W))
