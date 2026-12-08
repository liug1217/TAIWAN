"""把 model.glb 依物件拆成幾個檔（每個 < LIMIT），GitHub 單檔上限 100 MB。
用法：python tools/split_glb.py web/yuanshan [上限MB=90]
寫出 model_0.glb、model_1.glb…，cameras.json 加 "model_parts"，刪掉 model.glb。
網頁（新台灣.html）有 model_parts 就依序載入每個檔，沒有就照舊載 model.glb。
"""
import json, os, struct, sys, copy

OUT = sys.argv[1]
LIMIT = float(sys.argv[2] if len(sys.argv) > 2 else 90) * 2**20


def read_glb(p):
    with open(p, "rb") as f:
        data = f.read()
    _, _, total = struct.unpack_from("<III", data, 0)
    off, j, b = 12, None, b""
    while off < total:
        ln, typ = struct.unpack_from("<II", data, off)
        chunk = data[off + 8: off + 8 + ln]
        if typ == 0x4E4F534A:
            j = json.loads(chunk)
        elif typ == 0x004E4942:
            b = chunk
        off += 8 + ln
    return j, b


def write_glb(p, j, b):
    js = json.dumps(j, separators=(",", ":"), ensure_ascii=False).encode()
    js += b" " * (-len(js) % 4)
    b += b"\0" * (-len(b) % 4)
    total = 12 + 8 + len(js) + 8 + len(b)
    with open(p, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, total))
        f.write(struct.pack("<II", len(js), 0x4E4F534A)); f.write(js)
        f.write(struct.pack("<II", len(b), 0x004E4942)); f.write(b)


def tex_refs(o, out):
    """材質裡所有貼圖索引（含 KHR_materials_* 擴充裡的 xxxTexture）"""
    if isinstance(o, dict):
        for k, v in o.items():
            if isinstance(v, dict) and k.endswith("Texture") and "index" in v:
                out.append(v)
            tex_refs(v, out)
    elif isinstance(o, list):
        for v in o:
            tex_refs(v, out)
    return out


def main():
    src = os.path.join(OUT, "model.glb")
    J, B = read_glb(src)
    nodes, meshes, acc, bv = J["nodes"], J.get("meshes", []), J.get("accessors", []), J.get("bufferViews", [])
    mats, texs, imgs = J.get("materials", []), J.get("textures", []), J.get("images", [])

    def subtree(n):
        out = [n]
        for c in nodes[n].get("children", []):
            out += subtree(c)
        return out

    def node_accs(n):
        nd, a, m = nodes[n], set(), set()
        if "mesh" in nd:
            for p in meshes[nd["mesh"]]["primitives"]:
                a |= set(p["attributes"].values())
                if "indices" in p:
                    a.add(p["indices"])
                for t in p.get("targets", []):
                    a |= set(t.values())
                if "material" in p:
                    m.add(p["material"])
        inst = nd.get("extensions", {}).get("EXT_mesh_gpu_instancing")
        if inst:
            a |= set(inst["attributes"].values())
        return a, m

    def mat_imgs(m):
        return {texs[t["index"]]["source"] for t in tex_refs(mats[m], []) if "source" in texs[t["index"]]}

    def bv_size(v):
        return bv[v]["byteLength"]

    roots = J["scenes"][J.get("scene", 0)]["nodes"]
    groups = []                                     # 每個根物件：(節點們, 用到的 bufferView, 圖片)
    for r in roots:
        ns = subtree(r)
        a, m = set(), set()
        for n in ns:
            aa, mm = node_accs(n); a |= aa; m |= mm
        views = {acc[i]["bufferView"] for i in a if "bufferView" in acc[i]}
        im = set().union(*[mat_imgs(x) for x in m]) if m else set()
        groups.append((ns, views, im))

    def size(views, ims):
        return sum(bv_size(v) for v in views) + sum(bv_size(imgs[i]["bufferView"]) for i in ims if "bufferView" in imgs[i])

    # 由大到小裝箱（first-fit decreasing）；圖片在同一箱只算一次
    order = sorted(range(len(groups)), key=lambda g: -size(groups[g][1], groups[g][2]))
    bins = []                                       # [根索引們, views, ims]
    for g in order:
        _, v, im = groups[g]
        for bn in bins:
            if size(bn[1] | v, bn[2] | im) <= LIMIT:
                bn[0].append(g); bn[1] |= v; bn[2] |= im
                break
        else:
            if size(v, im) > LIMIT:
                print("警告：單一物件超過上限", nodes[roots[g]].get("name"), size(v, im) // 2**20, "MB", flush=True)
            bins.append([[g], set(v), set(im)])
    bins.sort(key=lambda bn: min(bn[0]))            # 保持原本順序

    parts = []
    for k, (gs, _, _) in enumerate(bins):
        keep_nodes = [n for g in sorted(gs) for n in groups[g][0]]
        nmap = {n: i for i, n in enumerate(keep_nodes)}
        new = {key: copy.deepcopy(val) for key, val in J.items()
               if key not in ("nodes", "meshes", "accessors", "bufferViews", "buffers", "materials",
                              "textures", "images", "samplers", "scenes", "scene")}
        maps = {"mesh": {}, "acc": {}, "bv": {}, "mat": {}, "tex": {}, "img": {}, "smp": {}}
        out = {"meshes": [], "accessors": [], "bufferViews": [], "materials": [], "textures": [], "images": [], "samplers": []}
        blob = bytearray()

        def get_bv(v):
            if v not in maps["bv"]:
                d = copy.deepcopy(bv[v])
                s = d.get("byteOffset", 0)
                blob.extend(b"\0" * (-len(blob) % 8))
                d["byteOffset"] = len(blob); d["buffer"] = 0
                blob.extend(B[s: s + d["byteLength"]])
                maps["bv"][v] = len(out["bufferViews"]); out["bufferViews"].append(d)
            return maps["bv"][v]

        def get_acc(a):
            if a not in maps["acc"]:
                d = copy.deepcopy(acc[a])
                if "bufferView" in d:
                    d["bufferView"] = get_bv(d["bufferView"])
                if "sparse" in d:
                    d["sparse"]["indices"]["bufferView"] = get_bv(d["sparse"]["indices"]["bufferView"])
                    d["sparse"]["values"]["bufferView"] = get_bv(d["sparse"]["values"]["bufferView"])
                maps["acc"][a] = len(out["accessors"]); out["accessors"].append(d)
            return maps["acc"][a]

        def get_img(i):
            if i not in maps["img"]:
                d = copy.deepcopy(imgs[i])
                if "bufferView" in d:
                    d["bufferView"] = get_bv(d["bufferView"])
                maps["img"][i] = len(out["images"]); out["images"].append(d)
            return maps["img"][i]

        def get_smp(s):
            if s not in maps["smp"]:
                maps["smp"][s] = len(out["samplers"]); out["samplers"].append(copy.deepcopy(J["samplers"][s]))
            return maps["smp"][s]

        def get_tex(t):
            if t not in maps["tex"]:
                d = copy.deepcopy(texs[t])
                if "source" in d:
                    d["source"] = get_img(d["source"])
                if "sampler" in d:
                    d["sampler"] = get_smp(d["sampler"])
                for ext in d.get("extensions", {}).values():
                    if isinstance(ext, dict) and "source" in ext:
                        ext["source"] = get_img(ext["source"])
                maps["tex"][t] = len(out["textures"]); out["textures"].append(d)
            return maps["tex"][t]

        def get_mat(m):
            if m not in maps["mat"]:
                d = copy.deepcopy(mats[m])
                for ref in tex_refs(d, []):
                    ref["index"] = get_tex(ref["index"])
                maps["mat"][m] = len(out["materials"]); out["materials"].append(d)
            return maps["mat"][m]

        def get_mesh(m):
            if m not in maps["mesh"]:
                d = copy.deepcopy(meshes[m])
                for p in d["primitives"]:
                    p["attributes"] = {k2: get_acc(a) for k2, a in p["attributes"].items()}
                    if "indices" in p:
                        p["indices"] = get_acc(p["indices"])
                    if "targets" in p:
                        p["targets"] = [{k2: get_acc(a) for k2, a in t.items()} for t in p["targets"]]
                    if "material" in p:
                        p["material"] = get_mat(p["material"])
                maps["mesh"][m] = len(out["meshes"]); out["meshes"].append(d)
            return maps["mesh"][m]

        new_nodes = []
        for n in keep_nodes:
            d = copy.deepcopy(nodes[n])
            if "mesh" in d:
                d["mesh"] = get_mesh(d["mesh"])
            if "children" in d:
                d["children"] = [nmap[c] for c in d["children"]]
            inst = d.get("extensions", {}).get("EXT_mesh_gpu_instancing")
            if inst:
                inst["attributes"] = {k2: get_acc(a) for k2, a in inst["attributes"].items()}
            for drop in ("camera", "skin"):
                d.pop(drop, None)
            new_nodes.append(d)
        new["nodes"] = new_nodes
        new["scenes"] = [{"nodes": [nmap[roots[g]] for g in sorted(gs)]}]
        new["scene"] = 0
        for key, val in out.items():
            if val:
                new[key] = val
        new["buffers"] = [{"byteLength": len(blob)}]
        used = set()
        for v in (new.get("extensionsUsed") or []):
            used.add(v)
        name = f"model_{k}.glb"
        write_glb(os.path.join(OUT, name), new, bytes(blob))
        print(name, len(keep_nodes), "物件", os.path.getsize(os.path.join(OUT, name)) // 2**20, "MB", flush=True)
        parts.append(name)

    for f in os.listdir(OUT):                       # 舊的多餘分檔
        if f.startswith("model_") and f.endswith(".glb") and f not in parts:
            os.remove(os.path.join(OUT, f))
    cam = os.path.join(OUT, "cameras.json")
    with open(cam, encoding="utf-8") as fh:
        meta = json.load(fh)
    meta["model_parts"] = parts
    with open(cam, "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    os.remove(src)
    print("拆好", len(parts), "個檔，已刪 model.glb", flush=True)


main()
