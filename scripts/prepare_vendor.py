#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""一次性准备 static/vendor：下载 Babylon.js / babylon-mmd，解包，修复扩展名，校验。

为什么需要它：
- @babylonjs/core 的 ESM 已带 `.js` 扩展名，浏览器原生可用。
- babylon-mmd 的 ESM 是“打包器风格”：`from "./Loader/index"`、`from "@babylonjs/core/Misc/logger"`、
  `from "../wasm/spr"` 都是无扩展名/目录导入，原生浏览器 ESM 无法解析，必须一次性改写。
- 单线程 Bullet WASM 通过 `new URL('index_bg.wasm', import.meta.url)` 定位，
  因此必须原样保留 `esm/Runtime/Optimized/wasm/spr/` 目录结构。

用法：
  python scripts/prepare_vendor.py
  python scripts/prepare_vendor.py --skip-download      # 仅重新跑 codemod + 校验
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import shutil
import sys
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "static" / "vendor"
BJS_DIR = VENDOR / "babylonjs-core"
MMD_DIR = VENDOR / "babylon-mmd"
MMD_ESM = MMD_DIR / "esm"
CACHE = ROOT / "data" / "vendor_cache"
MANIFEST = VENDOR / "WASM_MANIFEST.json"

BABYLON_VERSION = "9.15.0"
MMD_VERSION = "1.3.0"

UA = {"User-Agent": "dafeiyu-vendor-prep/1.0"}

# 静态 import / export from / 动态 import() / 副作用 import
SPEC_RE = re.compile(
    r'(?P<pre>\bfrom\s*|\bimport\s*\(\s*|\bimport\s+)(?P<q>["\'])(?P<spec>[^"\']+)(?P=q)'
)


def log(msg: str) -> None:
    print(msg, flush=True)


def _get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def _download(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        log(f"  缓存命中 {dest.name} ({dest.stat().st_size} B)")
        return dest
    log(f"  下载 {url}")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=300) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f)
    log(f"  完成 {dest.name} ({dest.stat().st_size} B)")
    return dest


def download_packages() -> tuple[Path, Path]:
    CACHE.mkdir(parents=True, exist_ok=True)
    log("解析 tarball 地址 ...")
    bjs_meta = _get_json(f"https://registry.npmjs.org/@babylonjs/core/{BABYLON_VERSION}")
    mmd_meta = _get_json(f"https://registry.npmjs.org/babylon-mmd/{MMD_VERSION}")
    bjs_tgz = _download(bjs_meta["dist"]["tarball"], CACHE / f"babylonjs-core-{BABYLON_VERSION}.tgz")
    mmd_tgz = _download(mmd_meta["dist"]["tarball"], CACHE / f"babylon-mmd-{MMD_VERSION}.tgz")
    return bjs_tgz, mmd_tgz


def _safe_members(tar: tarfile.TarFile, prefix: str, want: tuple[str, ...]):
    for m in tar.getmembers():
        if not m.isfile() or not m.name.startswith(prefix):
            continue
        rel = m.name[len(prefix):]
        if not rel:
            continue
        if rel.endswith((".d.ts", ".map", ".md")):
            continue
        if not rel.endswith(want):
            continue
        yield m, rel


def extract(bjs_tgz: Path, mmd_tgz: Path) -> None:
    if BJS_DIR.exists():
        shutil.rmtree(BJS_DIR)
    BJS_DIR.mkdir(parents=True, exist_ok=True)
    log("解包 @babylonjs/core ...")
    n = 0
    with tarfile.open(bjs_tgz, "r:gz") as tar:
        for m, rel in _safe_members(tar, "package/", (".js", ".json")):
            out = BJS_DIR / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(tar.extractfile(m).read())
            n += 1
    log(f"  babylonjs-core: {n} files")

    if MMD_ESM.exists():
        shutil.rmtree(MMD_ESM)
    MMD_ESM.mkdir(parents=True, exist_ok=True)
    log("解包 babylon-mmd/esm ...")
    n = 0
    with tarfile.open(mmd_tgz, "r:gz") as tar:
        for m, rel in _safe_members(tar, "package/esm/", (".js", ".wasm", ".json")):
            out = MMD_ESM / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(tar.extractfile(m).read())
            n += 1
    log(f"  babylon-mmd/esm: {n} files")


def _skip(spec: str) -> bool:
    return (
        spec.startswith(("http://", "https://", "data:", "node:"))
        or spec.endswith((".js", ".json", ".wasm", ".css"))
    )


def _add_ext(spec: str, base_abs: Path, root_dir: Path) -> str | None:
    """若 base_abs 不存在，尝试补 .js 或 /index.js；返回新 spec 或 None。"""
    if spec.endswith((".js", ".json", ".wasm")):
        return spec
    if (base_abs.parent / (base_abs.name + ".js")).exists():
        return spec + ".js"
    if base_abs.with_name(base_abs.name + ".js").exists():
        return spec + ".js"
    if (base_abs / "index.js").exists():
        return spec + "/index.js"
    return None


def fix_spec(spec: str, current_file: Path) -> str:
    if _skip(spec):
        return spec
    if spec == "@babylonjs/core":
        return spec
    if spec.startswith("@babylonjs/core/"):
        rel = spec[len("@babylonjs/core/"):]
        if (BJS_DIR / (rel + ".js")).exists():
            return spec + ".js"
        if (BJS_DIR / rel / "index.js").exists():
            return spec + "/index.js"
        if (BJS_DIR / rel).is_file():
            return spec
        raise ValueError(f"无法解析 {spec!r} @ {current_file}")
    if spec.startswith("."):
        base = current_file.parent / spec
        if base.is_file():
            return spec
        if (base.parent / (base.name + ".js")).exists():
            return spec + ".js"
        if (base / "index.js").exists():
            return spec + "/index.js"
        raise ValueError(f"无法解析 {spec!r} @ {current_file}")
    return spec  # 其他裸模块保持原样


def codemod() -> dict:
    log("修复 babylon-mmd ESM 扩展名 ...")
    files = sorted(MMD_ESM.rglob("*.js"))
    rewrites = 0
    changed = 0
    errors: list[str] = []

    def repl(m: re.Match) -> str:
        nonlocal rewrites
        spec = m.group("spec")
        try:
            new = fix_spec(spec, cur)
        except ValueError as exc:
            errors.append(str(exc))
            return m.group(0)
        if new != spec:
            rewrites += 1
        return f"{m.group('pre')}{m.group('q')}{new}{m.group('q')}"

    for f in files:
        cur = f
        text = f.read_text(encoding="utf-8")
        out_lines = []
        local = 0
        for line in text.splitlines(keepends=True):
            if line.lstrip().startswith(("//", "/*", "*")):
                out_lines.append(line)
                continue
            new_line = SPEC_RE.sub(repl, line)
            if new_line != line:
                local += 1
            out_lines.append(new_line)
        if local:
            f.write_text("".join(out_lines), encoding="utf-8")
            changed += 1
    return {"files": len(files), "changed_files": changed, "rewrites": rewrites, "errors": errors}


def validate() -> dict:
    log("校验所有 import 目标 ...")
    unresolved: list[str] = []
    checked = 0
    for f in sorted(MMD_ESM.rglob("*.js")):
        text = f.read_text(encoding="utf-8")
        for line in text.splitlines():
            if line.lstrip().startswith(("//", "/*", "*")):
                continue
            for m in SPEC_RE.finditer(line):
                spec = m.group("spec")
                # 校验阶段不能用 _skip（它会把已带 .js 的目标也跳过）
                if spec.startswith(("http://", "https://", "data:", "node:")):
                    continue
                if spec == "@babylonjs/core":
                    continue
                if spec.startswith("@babylonjs/core/"):
                    rel = spec[len("@babylonjs/core/"):]
                    ok = (BJS_DIR / rel).is_file() or (BJS_DIR / rel / "index.js").is_file()
                elif spec.startswith("."):
                    ok = (f.parent / spec).is_file()
                else:
                    continue
                checked += 1
                if not ok:
                    unresolved.append(f"{f.relative_to(MMD_ESM)} -> {spec}")
    return {"checked": checked, "unresolved": unresolved}


def write_manifest() -> dict:
    wasm = MMD_ESM / "Runtime" / "Optimized" / "wasm" / "spr" / "index_bg.wasm"
    glue = MMD_ESM / "Runtime" / "Optimized" / "wasm" / "spr" / "index.js"
    info = {
        "babylonjs_core": BABYLON_VERSION,
        "babylon_mmd": MMD_VERSION,
        "wasm_instance": "MmdWasmInstanceTypeSPR (single-thread, physics, release)",
        "wasm_file": str(wasm.relative_to(VENDOR)) if wasm.exists() else None,
        "wasm_size": wasm.stat().st_size if wasm.exists() else None,
        "wasm_sha256": hashlib.sha256(wasm.read_bytes()).hexdigest() if wasm.exists() else None,
        "glue_file": str(glue.relative_to(VENDOR)) if glue.exists() else None,
        "glue_exists": glue.exists(),
        "wasm_uses_import_meta": bool(glue.exists() and "import.meta.url" in glue.read_text(encoding="utf-8", errors="ignore")),
    }
    MANIFEST.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    return info


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="准备 Babylon/babylon-mmd vendor 资源")
    ap.add_argument("--skip-download", action="store_true")
    args = ap.parse_args(argv)

    VENDOR.mkdir(parents=True, exist_ok=True)

    if not args.skip_download:
        bjs_tgz, mmd_tgz = download_packages()
    else:
        bjs_tgz = CACHE / f"babylonjs-core-{BABYLON_VERSION}.tgz"
        mmd_tgz = CACHE / f"babylon-mmd-{MMD_VERSION}.tgz"
        if not bjs_tgz.exists() or not mmd_tgz.exists():
            log("[错误] 缓存 tarball 不存在，先不带 --skip-download 运行一次")
            return 2

    extract(bjs_tgz, mmd_tgz)
    result = codemod()
    log(f"  files={result['files']} changed={result['changed_files']} rewrites={result['rewrites']}")
    if result["errors"]:
        log(f"  codemod 错误 {len(result['errors'])} 条：")
        for e in result["errors"][:20]:
            log("   " + e)
        return 3

    v = validate()
    log(f"  checked={v['checked']} unresolved={len(v['unresolved'])}")
    for u in v["unresolved"][:20]:
        log("   " + u)

    info = write_manifest()
    log(
        f"  WASM: {info['wasm_file']} size={info['wasm_size']} "
        f"import_meta={info['wasm_uses_import_meta']}"
    )

    if v["unresolved"]:
        return 1
    if not (info["glue_exists"] and info["wasm_size"]):
        log("[错误] SPR WASM 缺失")
        return 4
    log("[完成] vendor 就绪")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
