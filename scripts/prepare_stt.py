"""一次性下载并解包 SenseVoice 中文/英文/日文/韩文/粤语 int8 模型。

用法：
    python scripts/prepare_stt.py
    python scripts/prepare_stt.py --force

模型约 163 MB（解包后约 240 MB），放到 `models/stt/`，该目录已在 .gitignore 中。
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tarfile
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
MODEL_URL = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
    "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17.tar.bz2"
)
ARCHIVE = BASE_DIR / "data" / "sensevoice.tar.bz2"
DEST = BASE_DIR / "models" / "stt"
MODEL_NAME = "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17"


def download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"[stt] 下载 {url}")
    with urllib.request.urlopen(url, timeout=60) as resp, open(dest, "wb") as fh:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = resp.read(1024 * 1024)
            if not chunk:
                break
            fh.write(chunk)
            done += len(chunk)
            if total:
                print(f"\r[stt] {done / total * 100:5.1f}%  {done / 1048576:.1f}/{total / 1048576:.1f} MB", end="")
    print()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="准备 SenseVoice STT 模型")
    ap.add_argument("--force", action="store_true", help="已存在也重新下载")
    args = ap.parse_args(argv)

    model_dir = DEST / MODEL_NAME
    model_file = model_dir / "model.int8.onnx"
    tokens_file = model_dir / "tokens.txt"
    if model_file.is_file() and tokens_file.is_file() and not args.force:
        print(f"[stt] 模型已存在：{model_dir}")
        return 0

    if args.force:
        if ARCHIVE.exists():
            ARCHIVE.unlink()
        if model_dir.exists():
            shutil.rmtree(model_dir)
    try:
        if not ARCHIVE.is_file():
            download(MODEL_URL, ARCHIVE)
        print(f"[stt] 解包到 {DEST}")
        DEST.mkdir(parents=True, exist_ok=True)
        with tarfile.open(ARCHIVE, "r:bz2") as tar:
            try:
                tar.extractall(DEST, filter="data")  # Python 3.12+
            except TypeError:
                tar.extractall(DEST)
    except Exception as exc:  # noqa: BLE001
        print(f"[stt] 准备失败：{exc}", file=sys.stderr)
        return 1
    finally:
        if ARCHIVE.exists():
            ARCHIVE.unlink()

    if not model_file.is_file() or not tokens_file.is_file():
        print(f"[stt] 解包后找不到模型文件：{model_dir}", file=sys.stderr)
        return 1
    print(f"[stt] 完成：{model_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
