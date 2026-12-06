"""把 .blend 裡的貼圖路徑改成相對的 //textures/<檔名>，存回原檔（搬到 game/assets 時用）。
用法：blender -b <檔.blend> -P tools/relink_textures.py"""
import os

import bpy

for im in bpy.data.images:
    if im.filepath:
        new = "//textures/" + os.path.basename(bpy.path.abspath(im.filepath))
        print("relink", im.name, "->", new, os.path.exists(bpy.path.abspath(new)))
        im.filepath = new
bpy.ops.wm.save_mainfile()
