#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""PMX 断链贴图自动修复。

背景：原版「大肥鱼_吊带袜.pmx」的贴图表中，吊带袜材质引用了缺失路径
`textures/ds_吊带_DS_M_Pantyhose_BaseColor.1001.png`，而实际贴图是
`textures/DS_T_Shoes_Pantyhose_BaseColor.png`。

策略：
- 解析 PMX 贴图表（PMX 2.0，支持 UTF-8 / UTF-16LE，按 header 的索引宽度跳过顶点/面）。
- 对每个贴图路径按「精确 → 大小写不敏感 → tex/textures 互换 → 别名表」解析。
- 默认 copy：把真实文件复制到 PMX 引用的字面路径（不改原 PMX，最安全）。
- 可选 rewrite：直接改写 PMX 二进制中的贴图字符串（长度可变，重建贴图段）。

用法：
  python scripts/fix_pmx_paths.py --pmx static/models/dafeiyu/大肥鱼_吊带袜.pmx
  python scripts/fix_pmx_paths.py --pmx ... --mode rewrite
  python scripts/fix_pmx_paths.py --check            # 仅检查，不修改
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import struct
import sys
from pathlib import Path

# 已知断链别名（可扩展）。按“文件名正则 → 目标相对路径”匹配。
ALIASES: list[tuple[str, str]] = [
    (r"Pantyhose.*BaseColor", "textures/DS_T_Shoes_Pantyhose_BaseColor.png"),
]


class PMXError(Exception):
    pass


def _read_text(buf: bytes, off: int, enc: int) -> tuple[str, int]:
    if off + 4 > len(buf):
        raise PMXError("读取文本长度越界")
    (ln,) = struct.unpack_from("<i", buf, off)
    off += 4
    if ln < 0 or off + ln > len(buf):
        raise PMXError(f"文本长度非法: {ln}")
    raw = buf[off : off + ln]
    off += ln
    return raw.decode("utf-16-le" if enc == 0 else "utf-8", errors="replace"), off


def parse_texture_section(path: Path) -> dict:
    """解析 PMX 贴图段，返回贴图列表与贴图段偏移（供 rewrite 使用）。"""
    b = path.read_bytes()
    if b[:4] != b"PMX ":
        raise PMXError(f"不是 PMX 文件: {path}")
    (ver,) = struct.unpack_from("<f", b, 4)
    off = 8
    hsize = b[off]
    off += 1
    g = b[off : off + hsize]
    if len(g) < 8:
        raise PMXError("PMX header globals 非法")
    off += hsize
    enc = g[0]
    add_uv = g[1]
    v_idx, t_idx, m_idx, bone_idx, morph_idx, rb_idx = g[2:8]

    # 名称/注释
    _, off = _read_text(b, off, enc)
    _, off = _read_text(b, off, enc)
    _, off = _read_text(b, off, enc)
    _, off = _read_text(b, off, enc)

    # 顶点
    (vcount,) = struct.unpack_from("<i", b, off)
    off += 4
    vmin = [float("inf")] * 3
    vmax = [float("-inf")] * 3
    for _ in range(vcount):
        vx, vy, vz = struct.unpack_from("<3f", b, off)
        if vx < vmin[0]: vmin[0] = vx
        if vy < vmin[1]: vmin[1] = vy
        if vz < vmin[2]: vmin[2] = vz
        if vx > vmax[0]: vmax[0] = vx
        if vy > vmax[1]: vmax[1] = vy
        if vz > vmax[2]: vmax[2] = vz
        off += 12 + 12 + 8 + add_uv * 16          # pos + normal + uv + additional uv
        wt = b[off]
        off += 1
        bi = bone_idx                              # 权重内的骨骼索引宽度
        if wt == 0:
            off += bi
        elif wt == 1:
            off += bi * 2 + 4
        elif wt == 2:
            off += bi * 4 + 16
        elif wt == 3:
            off += bi * 2 + 36
        elif wt == 4:
            off += bi * 4 + 16
        else:
            raise PMXError(f"未知权重类型: {wt}")
        off += 4                                   # edge scale

    # 面
    (fcount,) = struct.unpack_from("<i", b, off)
    off += 4
    off += fcount * v_idx

    # 贴图
    tex_start = off
    (tcount,) = struct.unpack_from("<i", b, off)
    off += 4
    textures: list[str] = []
    for _ in range(tcount):
        t, off = _read_text(b, off, enc)
        textures.append(t)
    tex_end = off

    return {
        "encoding": enc,
        "version": ver,
        "textures": textures,
        "tex_start": tex_start,
        "tex_end": tex_end,
        "raw": b,
        "vcount": vcount,
        "fcount": fcount,
        "vmin": vmin,
        "vmax": vmax,
    }


def _normalize(p: str) -> str:
    return p.replace("\\", "/").lstrip("./")


def _file_index(model_dir: Path) -> dict[str, Path]:
    idx: dict[str, Path] = {}
    for f in model_dir.rglob("*"):
        if f.is_file():
            try:
                rel = f.relative_to(model_dir).as_posix().lower()
            except ValueError:
                continue
            idx[rel] = f
    return idx


def resolve_texture(
    tex: str, model_dir: Path, idx: dict[str, Path]
) -> tuple[Path | None, str]:
    """返回 (真实文件, 匹配方式)。匹配方式: exact/lowercase/swap/alias。"""
    norm = _normalize(tex)

    def within(p: Path) -> bool:
        try:
            p.resolve().relative_to(model_dir.resolve())
            return True
        except ValueError:
            return False

    # 1) 精确
    cand = model_dir / norm
    if cand.is_file() and within(cand):
        return cand, "exact"

    # 2) 大小写不敏感
    key = norm.lower()
    if key in idx:
        return idx[key], "lowercase"

    # 3) tex/ ↔ textures/ 互换
    swapped = re.sub(r"^(tex|textures)/", lambda m: "textures/" if m.group(1) == "tex" else "tex/", norm, count=1)
    if swapped != norm:
        c = model_dir / swapped
        if c.is_file() and within(c):
            return c, "swap"
        if swapped.lower() in idx:
            return idx[swapped.lower()], "swap"

    # 4) 别名表
    fname = norm.rsplit("/", 1)[-1]
    for pattern, target in ALIASES:
        if re.search(pattern, fname, re.IGNORECASE):
            t = model_dir / target
            if t.is_file() and within(t):
                return t, "alias"
            if target.lower() in idx:
                return idx[target.lower()], "alias"

    return None, "missing"


def _build_texture_section(textures: list[str], enc: int) -> bytes:
    out = struct.pack("<i", len(textures))
    for t in textures:
        if enc == 0:
            raw = t.encode("utf-16-le")
        else:
            raw = t.encode("utf-8")
        out += struct.pack("<i", len(raw)) + raw
    return out


def fix(pmx_path: Path, mode: str = "copy", check_only: bool = False) -> dict:
    info = parse_texture_section(pmx_path)
    model_dir = pmx_path.parent
    idx = _file_index(model_dir)
    textures = list(info["textures"])

    report: dict = {
        "pmx": str(pmx_path),
        "mode": mode,
        "textures_total": len(textures),
        "items": [],
    }
    fixed = already = unresolved = 0
    new_textures = list(textures)

    for i, tex in enumerate(textures):
        real, how = resolve_texture(tex, model_dir, idx)
        if real is None:
            unresolved += 1
            report["items"].append({"index": i, "texture": tex, "status": "missing"})
            continue

        target = model_dir / _normalize(tex)
        if target.is_file():
            already += 1
            report["items"].append({"index": i, "texture": tex, "status": "ok", "via": how})
            continue

        if check_only:
            fixed += 1
            report["items"].append(
                {"index": i, "texture": tex, "status": "would_fix", "via": how, "real": str(real)}
            )
            continue

        if mode == "rewrite":
            rel = real.relative_to(model_dir).as_posix()
            new_textures[i] = rel
            fixed += 1
            report["items"].append(
                {"index": i, "texture": tex, "status": "rewritten", "to": rel, "via": how}
            )
        else:  # copy
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(real, target)
            fixed += 1
            report["items"].append(
                {"index": i, "texture": tex, "status": "copied", "from": str(real), "via": how}
            )

    if mode == "rewrite" and not check_only and new_textures != textures:
        raw = info["raw"]
        new_sec = _build_texture_section(new_textures, info["encoding"])
        new_raw = raw[: info["tex_start"]] + new_sec + raw[info["tex_end"] :]
        pmx_path.write_bytes(new_raw)

    report["summary"] = {
        "fixed": fixed,
        "already_ok": already,
        "unresolved": unresolved,
    }
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="修复 PMX 断链贴图")
    ap.add_argument(
        "--pmx",
        default="static/models/dafeiyu/大肥鱼_吊带袜.pmx",
        help="PMX 路径（默认 static/models/dafeiyu/大肥鱼_吊带袜.pmx）",
    )
    ap.add_argument("--mode", choices=["copy", "rewrite"], default="copy")
    ap.add_argument("--check", action="store_true", help="仅检查，不修改")
    ap.add_argument("--report", default="data/pmx_fix_report.json")
    args = ap.parse_args(argv)

    pmx = Path(args.pmx)
    if not pmx.is_file():
        print(f"[fix_pmx] PMX 不存在: {pmx}", file=sys.stderr)
        return 2

    try:
        rep = fix(pmx, mode=args.mode, check_only=args.check)
    except PMXError as exc:
        print(f"[fix_pmx] 解析失败: {exc}", file=sys.stderr)
        return 3

    rp = Path(args.report)
    rp.parent.mkdir(parents=True, exist_ok=True)
    rp.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")

    s = rep["summary"]
    print(
        f"[fix_pmx] total={rep['textures_total']} fixed={s['fixed']} "
        f"already_ok={s['already_ok']} unresolved={s['unresolved']} mode={args.mode}"
    )
    for it in rep["items"]:
        if it["status"] != "ok":
            print(f"  [{it['status']}] #{it['index']} {it['texture']} -> {it.get('to') or it.get('from') or ''}")
    return 0 if s["unresolved"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
