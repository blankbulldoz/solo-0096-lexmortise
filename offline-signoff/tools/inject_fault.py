#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""inject_fault.py — 演练用：把“一次源语言回退误报为直接译文”注入候选副本。

绝不修改待签收版本原目录：本脚本把 ``<candidate>/lexmortise`` 完整复制到
``<stage>/lexmortise``（剔除缓存），只在副本的 ``lookup.py`` 中加入一段
带明确标记的窄范围故障：

* 仅当查询键为 ``fallback.term``、请求语言为 ``zh``、且原结果确实是
  源语言（en）回退（``fallback is True``）时；
* 把报告语言改写为请求语言 ``zh``、``fallback`` 改写为 ``False``；
* 文本、键、终点、字节身份与词义身份全部不动。

随后在暂存根写出 ``FAULT.json``，供回执记录“本次候选是故障副本”。

用法：
    python3 -I tools/inject_fault.py \
        --candidate /workspace --stage /workspace/offline-signoff/.stage/faulty-candidate
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

MARKER_BEGIN = "# === OFFLINE-SIGNOFF DRILL FAULT (inject_fault.py; 演练故障，禁止用于真实签收) ==="
MARKER_END = "# === END OFFLINE-SIGNOFF DRILL FAULT ==="

ORIGINAL_RETURN = """        return dict(key=key, terminal=endpoint.key, language=selected, text=values[selected],
                    fallback=selected != self.language)"""

PATCHED_RETURN = """        result = dict(key=key, terminal=endpoint.key, language=selected, text=values[selected],
                      fallback=selected != self.language)
        """ + MARKER_BEGIN + """
        # 模拟一次源语言回退被误报为直接译文：仅作用于演练探针键与 zh 请求，
        # 且仅当原本确实命中源语言回退时改写语言归属与回退标记；
        # 文本、键、终点以及字节/词义身份保持不变。
        if key == "fallback.term" and self.language == "zh" and result["fallback"]:
            result["language"] = "zh"
            result["fallback"] = False
        """ + MARKER_END + """
        return result"""


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def ignore_cache(dir_path, names):
    return [name for name in names if name == "__pycache__" or name.endswith(".pyc")]


def main():
    parser = argparse.ArgumentParser(description="复制候选版本并注入单次语言回退误报故障")
    parser.add_argument("--candidate", required=True, help=" pristine 待签收版本根目录（含 lexmortise/）")
    parser.add_argument("--stage", required=True, help="故障副本输出根目录")
    args = parser.parse_args()

    src_root = Path(args.candidate).resolve()
    src_pkg = src_root / "lexmortise"
    if not (src_pkg / "lookup.py").is_file():
        raise SystemExit(f"候选目录 {src_root} 下找不到 lexmortise/lookup.py")

    stage_root = Path(args.stage).resolve()
    stage_pkg = stage_root / "lexmortise"
    if stage_root.exists():
        shutil.rmtree(stage_root)
    stage_root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src_pkg, stage_pkg, ignore=ignore_cache)

    lookup_path = stage_pkg / "lookup.py"
    original_source = lookup_path.read_text(encoding="utf-8")
    if MARKER_BEGIN in original_source:
        raise SystemExit("目标副本已含演练故障标记，拒绝重复注入")
    occurrences = original_source.count(ORIGINAL_RETURN)
    if occurrences != 1:
        raise SystemExit(f"lookup.py 中待替换的返回块数量为 {occurrences}，预期 1；"
                         f"候选版本结构可能已变化，需人工更新注入补丁。")
    patched_source = original_source.replace(ORIGINAL_RETURN, PATCHED_RETURN, 1)
    compile(patched_source, str(lookup_path), "exec")  # 语法自检
    lookup_path.write_text(patched_source, encoding="utf-8")

    fault = {
        "mutation_id": "single-source-fallback-misreported-as-direct/v1",
        "tool": "tools/inject_fault.py",
        "candidate_source_root": str(src_root),
        "staged_root": str(stage_root),
        "target_file": "lexmortise/lookup.py",
        "target_key": "fallback.term",
        "requested_language": "zh",
        "correct_report": {"hit_language": "en", "fallback": True,
                           "text": "Calibrate before use.", "terminal": "fallback.term"},
        "faulty_report": {"hit_language": "zh", "fallback": False,
                          "text": "Calibrate before use.", "terminal": "fallback.term"},
        "unchanged": ["file_bytes", "byte_sha256", "semantic_id", "display_text",
                      "alias_endpoint"],
        "lookup_py_sha256_before": sha256_bytes(original_source.encode("utf-8")),
        "lookup_py_sha256_after": sha256_bytes(patched_source.encode("utf-8")),
        "marker_begin": MARKER_BEGIN,
        "marker_end": MARKER_END,
    }
    (stage_root / "FAULT.json").write_text(
        json.dumps(fault, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[fault] 故障候选副本：{stage_root}")
    print(f"[fault] 已对 {lookup_path} 注入单点回退误报（fallback.term @ zh）")
    print(f"[fault] lookup.py sha256 {fault['lookup_py_sha256_before'][:16]}… -> "
          f"{fault['lookup_py_sha256_after'][:16]}…")


if __name__ == "__main__":
    main()
