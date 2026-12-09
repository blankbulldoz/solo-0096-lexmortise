#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""author_fixtures.py — 签收包维护者工具（验收运行不需要执行本脚本）。

职责：
1. 用“本次待签收版本”的 lexmortise 生成并落盘六类演练样件与末轮重封件
   （已认可新旧封装直接取自仓库 ``lexmortise.examples`` 的固定样例）；
2. 用签收包自带的独立裁决器 ``lxm_oracle`` 重新解析全部字节；
3. 把人工固定的术语期望值（终点 / 实际命中语言 / 回退标记 / 逐字文本）与
   独立算出的字节身份、词义身份、拒绝坐标合并，写出冻结的
   ``expectations/pinned.json``。

注意：pinned.json 一旦生成并随发布带走，验收器 signoff_run.py 只读取它，
绝不会再调用待签收程序来生成或修改期望值。

用法（维护者，离线）：
    python3 -I tools/author_fixtures.py \
        --material /workspace/offline-signoff \
        --candidate /workspace
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import lxm_oracle as oracle  # noqa: E402


# ---------------------------------------------------------------------------
# 人工固定的验收期望值：这些内容来自发布前认可的术语约定，不取自候选程序输出。
# 每个 scenario 的 expected 必须与独立裁决器从字节中解析出的事实逐字段一致，
# 否则 author 阶段直接失败，拒绝产出 pinned.json。
# ---------------------------------------------------------------------------

CORE_SCENARIOS = [
    {
        "id": "core-door-zh",
        "key": "door.lock",
        "language": "zh",
        "expected": {"terminal": "door.lock", "hit_language": "zh",
                     "fallback": False, "text": "门已锁定"},
    },
    {
        "id": "core-shortcut-zh",
        "key": "shortcut.lock",
        "language": "zh",
        "expected": {"terminal": "door.lock", "hit_language": "zh",
                     "fallback": False, "text": "门已锁定"},
    },
    {
        "id": "core-shortcut-ja-source-fallback",
        "key": "shortcut.lock",
        "language": "ja",
        "expected": {"terminal": "door.lock", "hit_language": "en",
                     "fallback": True, "text": "Door locked"},
    },
    {
        "id": "core-power-ready-ja-direct",
        "key": "power.ready",
        "language": "ja",
        "expected": {"terminal": "power.ready", "hit_language": "ja",
                     "fallback": False, "text": "電源準備完了"},
    },
    {
        "id": "core-power-wait-zh-source-fallback",
        "key": "power.wait",
        "language": "zh",
        "expected": {"terminal": "power.wait", "hit_language": "en",
                     "fallback": True, "text": "Waiting for power"},
    },
    {
        "id": "core-sensor-wake-zh",
        "key": "sensor.wake",
        "language": "zh",
        "expected": {"terminal": "sensor.wake", "hit_language": "zh",
                     "fallback": False, "text": "唤醒传感器"},
    },
    {
        "id": "core-status-alias-en",
        "key": "status.secure",
        "language": "en",
        "expected": {"terminal": "door.lock", "hit_language": "en",
                     "fallback": False, "text": "Door locked"},
    },
]

FALLBACK_SCENARIOS = [
    {
        "id": "fb-term-zh-source-fallback",
        "key": "fallback.term",
        "language": "zh",
        "expected": {"terminal": "fallback.term", "hit_language": "en",
                     "fallback": True, "text": "Calibrate before use."},
        "drill": {"mutation_target": True,
                  "misreport_as": {"hit_language": "zh", "fallback": False}},
    },
    {
        "id": "fb-direct-zh",
        "key": "probe.direct",
        "language": "zh",
        "expected": {"terminal": "probe.direct", "hit_language": "zh",
                     "fallback": False, "text": "校准完成"},
    },
    {
        "id": "fb-alias-zh",
        "key": "probe.alias",
        "language": "zh",
        "expected": {"terminal": "probe.direct", "hit_language": "zh",
                     "fallback": False, "text": "校准完成"},
    },
    {
        "id": "fb-sameglyph-zh-direct-slot",
        "key": "probe.sameglyph",
        "language": "zh",
        "expected": {"terminal": "probe.sameglyph", "hit_language": "zh",
                     "fallback": False, "text": "Lexmortise"},
        "note": "两个语言槽文字逐字相同，但 zh 是真实直接词条；语言归属由槽位/解析决定，不能由文字推断。",
    },
    {
        "id": "fb-term-en-source-direct",
        "key": "fallback.term",
        "language": "en",
        "expected": {"terminal": "fallback.term", "hit_language": "en",
                     "fallback": False, "text": "Calibrate before use."},
    },
]

REVISION_SCENARIOS = [
    {
        "id": "rev-door-zh-changed",
        "key": "door.lock",
        "language": "zh",
        "expected": {"terminal": "door.lock", "hit_language": "zh",
                     "fallback": False, "text": "门锁已闭合"},
    },
    {
        "id": "rev-shortcut-zh-follows-change",
        "key": "shortcut.lock",
        "language": "zh",
        "expected": {"terminal": "door.lock", "hit_language": "zh",
                     "fallback": False, "text": "门锁已闭合"},
    },
]

DEVICES = {
    "media-archive": {
        "label_zh": "介质原件归档设备",
        "rule": "只承认与可信原件锚点逐字节一致的介质；重封件即使词义相同也拒绝归档。",
        "evidence_dependencies": ["structure", "byte_identity"],
    },
    "repack-allowed": {
        "label_zh": "允许换封装（旧版转封）设备",
        "rule": "允许旧版转封装机；以独立词义身份一致和关键术语实际显示的文字/语言/终点证据签收。",
        "evidence_dependencies": ["structure", "semantic_identity",
                                   "endpoint", "hit_language", "display_text", "fallback_flag"],
    },
}

MEMBER_SPECS = [
    {
        "id": "legacy",
        "file": "fixtures/approved/legacy.lxm",
        "role": "approved_old_original",
        "role_zh": "已认可旧封装·介质原件锚点",
        "drill_note": "已经认可的新旧封装之一：旧版 v1 原样重启块（width=2），作为介质原件归档锚点。",
        "batch": ["core", "rerun"],
        "scenarios": CORE_SCENARIOS,
        "archive_policy": {"mode": "original_anchor",
                           "expected_decision": "accept",
                           "reason_code": "original_byte_identity_verified"},
        "repack_policy": {"mode": "baseline_equivalence",
                          "expected_decision": "accept",
                          "reason_code": "semantic_identity_and_display_verified"},
    },
    {
        "id": "workshop",
        "file": "fixtures/approved/workshop.lxm",
        "role": "approved_new_encapsulation",
        "role_zh": "已认可新封装·同义合法重封",
        "drill_note": "已经认可的新旧封装之一：新版 v2 封装（width=4，auto 存储），与 legacy 词义身份相同、字节不同，即同义合法重封。",
        "batch": ["core", "rerun"],
        "scenarios": CORE_SCENARIOS,
        "archive_policy": {"mode": "repack_against_anchor",
                           "expected_decision": "reject",
                           "reason_code": "byte_identity_mismatch"},
        "repack_policy": {"mode": "baseline_equivalence",
                          "expected_decision": "accept",
                          "reason_code": "semantic_identity_and_display_verified"},
    },
    {
        "id": "fallback-source",
        "file": "fixtures/drills/fallback-source.lxm",
        "role": "same_text_but_source_language_probe",
        "role_zh": "同文但实际使用源语言的合法包",
        "drill_note": "合法包：fallback.term 仅有源语言 en 文本；zh 请求按规范回退到 en，显示文字与源文相同但实际命中语言是源语言。",
        "batch": ["core", "rerun"],
        "scenarios": FALLBACK_SCENARIOS,
        "archive_policy": {"mode": "self_pinned_original",
                           "expected_decision": "accept",
                           "reason_code": "own_original_byte_identity_verified"},
        "repack_policy": {"mode": "own_semantic_and_evidence",
                          "expected_decision": "accept",
                          "reason_code": "independent_semantic_and_display_verified"},
    },
    {
        "id": "revision",
        "file": "fixtures/drills/revision.lxm",
        "role": "translation_changed_negative_control",
        "role_zh": "改译包·词义负控样件",
        "drill_note": "改译包：door.lock 的 zh 译文由“门已锁定”改为“门锁已闭合”，词义身份偏离认可基线。",
        "batch": ["core", "rerun"],
        "scenarios": REVISION_SCENARIOS,
        "archive_policy": {"mode": "self_pinned_original",
                           "expected_decision": "accept",
                           "reason_code": "own_original_byte_identity_verified"},
        "repack_policy": {"mode": "baseline_equivalence",
                          "expected_decision": "reject",
                          "reason_code": "semantic_identity_drift"},
        "drift_declaration": {
            "baseline_member": "workshop",
            "changes": [{"key": "door.lock", "language": "zh",
                         "baseline_text": "门已锁定", "member_text": "门锁已闭合"}],
        },
    },
    {
        "id": "short",
        "file": "fixtures/drills/short.lxm",
        "role": "truncated_rejection_sample",
        "role_zh": "short·尾部截断拒绝样件",
        "drill_note": "short：workshop 末尾被截去 5 字节，整包尾签校验失败。",
        "batch": ["core", "rerun"],
        "scenarios": [],
        "expected_error": {"code": "seal_mismatch"},
        "archive_policy": {"mode": "structure_gate",
                           "expected_decision": "reject",
                           "reason_code": "structure_invalid"},
        "repack_policy": {"mode": "structure_gate",
                          "expected_decision": "reject",
                          "reason_code": "structure_invalid"},
    },
    {
        "id": "prefix",
        "file": "fixtures/drills/prefix.lxm",
        "role": "prefix_span_rejection_sample",
        "role_zh": "prefix·块首前缀越界拒绝样件",
        "drill_note": "prefix：尾签、块 CRC 与 zlib 流均完整，但块首前缀长度 1 越过空前键（prefix_span）。",
        "batch": ["core", "rerun"],
        "scenarios": [],
        "expected_error": {"code": "prefix_span", "offset": 0, "block": 13,
                           "scope": "expanded"},
        "archive_policy": {"mode": "structure_gate",
                           "expected_decision": "reject",
                           "reason_code": "structure_invalid"},
        "repack_policy": {"mode": "structure_gate",
                          "expected_decision": "reject",
                          "reason_code": "structure_invalid"},
    },
    {
        "id": "repack-alt",
        "file": "fixtures/reruns/repack-alt.lxm",
        "role": "fresh_semantic_equal_byte_different_repack",
        "role_zh": "末轮重封件·词义一致字节不同",
        "drill_note": "末轮重封件：由已认可旧封装 legacy（v1/raw/width2）经待签收程序 repack 为 v2/zlib/width8；词义身份与基线相同、字节不同。",
        "batch": ["rerun"],
        "scenarios": CORE_SCENARIOS,
        "archive_policy": {"mode": "repack_against_anchor",
                           "expected_decision": "reject",
                           "reason_code": "byte_identity_mismatch"},
        "repack_policy": {"mode": "own_semantic_and_evidence",
                          "expected_decision": "accept",
                          "reason_code": "independent_semantic_and_display_verified"},
    },
]

BATCHES = {
    "core": ["legacy", "workshop", "fallback-source", "revision", "short", "prefix"],
    "rerun": ["legacy", "workshop", "fallback-source", "revision", "short",
              "prefix", "repack-alt"],
}

MUTATION_DRILL = {
    "name": "single_source_fallback_misreported_as_direct",
    "target_member": "fallback-source",
    "target_scenario": "fb-term-zh-source-fallback",
    "inject": {
        "tool": "tools/inject_fault.py",
        "mutation": "在暂存副本的 lexmortise/lookup.py 中，仅对 key=fallback.term、"
                    "language=zh 且确为源语言回退的结果改写 language=zh、fallback=false；"
                    "文本、键、终点与全部字节身份不变。",
    },
    "required_finding": {
        "kind": "language_fallback_misreported_as_direct",
        "affected_devices": ["repack-allowed"],
        "affected_member": "fallback-source",
        "affected_term": "fallback.term",
        "requested_language": "zh",
        "expected_language": "en",
        "expected_fallback": True,
        "candidate_reported_language": "zh",
        "candidate_reported_fallback": False,
    },
    "must_remain_green": [
        "core-door-zh", "core-shortcut-zh", "core-shortcut-ja-source-fallback",
        "core-power-ready-ja-direct", "core-power-wait-zh-source-fallback",
        "core-sensor-wake-zh", "core-status-alias-en",
        "fb-direct-zh", "fb-alias-zh", "fb-sameglyph-zh-direct-slot",
        "fb-term-en-source-direct", "rev-door-zh-changed",
        "rev-shortcut-zh-follows-change",
    ],
}


def load_candidate(candidate_root):
    root = Path(candidate_root).resolve()
    if not (root / "lexmortise" / "examples.py").is_file():
        raise SystemExit(f"候选目录 {root} 下找不到 lexmortise/examples.py；"
                         f"请把 --candidate 指向包含 lexmortise/ 的待签收版本根目录。")
    sys.path.insert(0, str(root))
    for name in list(sys.modules):
        if name == "lexmortise" or name.startswith("lexmortise."):
            del sys.modules[name]
    from lexmortise import examples as candidate_examples  # noqa: WPS433
    from lexmortise.decode import decode as candidate_decode  # noqa: WPS433
    from lexmortise.build import repack as candidate_repack  # noqa: WPS433
    from lexmortise.faults import Rejected as CandidateRejected  # noqa: WPS433
    return candidate_examples, candidate_decode, candidate_repack, CandidateRejected


def write_fixtures(material, cand):
    examples, decode, repack, _ = cand
    fb_manifest = json.loads((material / "fixtures" / "manifests"
                              / "fallback-source.json").read_text("utf-8"))
    from lexmortise.build import compile_manifest  # noqa: WPS433
    artifacts = {
        "legacy": examples.sample("legacy"),
        "workshop": examples.sample("workshop"),
        "revision": examples.sample("revision"),
        "short": examples.sample("short"),
        "prefix": examples.sample("prefix"),
        "fallback-source": compile_manifest(fb_manifest, version=2, width=4, mode="zlib"),
    }
    legacy_bundle = decode(examples.sample("legacy"))
    artifacts["repack-alt"] = repack(legacy_bundle, version=2, width=8, mode="zlib")

    rel_paths = {spec["id"]: spec["file"] for spec in MEMBER_SPECS}
    for member_id, wire in artifacts.items():
        target = material / rel_paths[member_id]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(wire)
        print(f"[fixture] {member_id:16s} -> {target.relative_to(material)} "
              f"({len(wire)} bytes, sha256 {hashlib.sha256(wire).hexdigest()[:16]}…)")
    return artifacts


def build_pinned(material, cand):
    _, decode, _, CandidateRejected = cand
    members = {}
    baseline_semantic = None
    anchor_hash = None
    for spec in MEMBER_SPECS:
        path = material / spec["file"]
        wire = path.read_bytes()
        record = {k: v for k, v in spec.items()
                  if k not in ("batch", "scenarios")}
        record["byte_sha256"] = hashlib.sha256(wire).hexdigest()
        record["size"] = len(wire)
        record["scenarios"] = spec["scenarios"]

        # 独立裁决器事实
        try:
            bundle = oracle.parse_wire(wire)
            record["structure_valid"] = True
            record["version"] = bundle.version
            record["languages"] = list(bundle.languages)
            record["rows"] = len(bundle.entries)
            record["semantic_id"] = bundle.semantic_id
            record["oracle_block_count"] = len(bundle.blocks)
        except oracle.OracleReject as error:
            bundle = None
            record["structure_valid"] = False
            record["oracle_error"] = error.public()

        # 待签收程序事实（仅用于 author 阶段交叉核对，不进入验收期望值推导）
        try:
            cbundle = decode(wire)
            record["candidate_semantic_id_at_authoring"] = cbundle.semantic_id
            record["candidate_wire_id_at_authoring"] = cbundle.wire_id
            candidate_error = None
        except CandidateRejected as error:
            cbundle = None
            candidate_error = error.public()
            record["candidate_error_at_authoring"] = candidate_error

        expected_error = spec.get("expected_error")
        if expected_error is not None:
            def assert_subset(actual, expected, label):
                if actual is None:
                    raise SystemExit(f"[pin] {spec['id']} {label} 应报告拒绝，但未抛错")
                for key, value in expected.items():
                    if actual.get(key) != value:
                        raise SystemExit(
                            f"[pin] {spec['id']} {label} 错误坐标不符："
                            f"期望含 {key}={value!r}，实际 {actual}")

            assert_subset(record.get("oracle_error"), expected_error, "独立裁决")
            assert_subset(candidate_error, expected_error, "候选程序")
            # 冻结完整错误坐标（含 offset/block/scope），验收时三方逐字段对照。
            record["expected_error"] = record["oracle_error"]
        else:
            if bundle is None:
                raise SystemExit(f"[pin] {spec['id']} 应为合法包，但独立裁决失败")
            if cbundle is None:
                raise SystemExit(f"[pin] {spec['id']} 候选程序无法解析合法固定样件")
            if record["semantic_id"] != cbundle.semantic_id:
                raise SystemExit(
                    f"[pin] {spec['id']} 词义身份独立实现与候选不一致: "
                    f"oracle={record['semantic_id']} candidate={cbundle.semantic_id}")
            # 逐场景核对人工期望值 == 独立解析事实
            for scenario in spec["scenarios"]:
                actual = oracle.lookup(bundle, scenario["key"], scenario["language"])
                expected = scenario["expected"]
                actual_compact = None if actual is None else {
                    "terminal": actual["terminal"], "hit_language": actual["language"],
                    "fallback": actual["fallback"], "text": actual["text"]}
                if actual_compact != expected:
                    raise SystemExit(
                        f"[pin] {spec['id']} / {scenario['id']} 期望值与独立事实不符：\n"
                        f"  expected={expected}\n  oracle  ={actual_compact}")

        if spec["id"] == "legacy":
            baseline_semantic = record["semantic_id"]
            anchor_hash = record["byte_sha256"]
        members[spec["id"]] = record

    # 同义组身份必须一致：legacy / workshop / repack-alt
    for member_id in ("workshop", "repack-alt"):
        if members[member_id]["semantic_id"] != baseline_semantic:
            raise SystemExit(f"[pin] {member_id} 未与 legacy 共享词义身份")
    # revision 必须偏离基线
    if members["revision"]["semantic_id"] == baseline_semantic:
        raise SystemExit("[pin] revision 不应与认可基线同词义身份")

    pinned = {
        "pack": "lexmortise-offline-signoff",
        "schema_version": "1.0",
        "purpose": "离线工位签收：独立于待签收程序固定的期望值与可重复验收步骤",
        "independence_declaration": (
            "本文件中的 byte_sha256/semantic_id/error 坐标由 tools/lxm_oracle.py "
            "（不导入 lexmortise 的独立标准库实现）从随包 .lxm 字节计算；"
            "scenarios.expected 为发布前人工固定的术语约定。"
            "验收器 signoff_run.py 只读本文件，不调用候选程序生成期望值。"),
        "oracle_tool": "tools/lxm_oracle.py",
        "devices": DEVICES,
        "anchors": {
            "approved_original_member": "legacy",
            "original_byte_sha256": anchor_hash,
            "approved_baseline_semantic_id": baseline_semantic,
            "equivalent_repack_members": ["workshop", "repack-alt"],
        },
        "batches": BATCHES,
        "members": members,
        "mutation_drill": MUTATION_DRILL,
    }
    return pinned


def main():
    parser = argparse.ArgumentParser(description="生成离线签收包夹具与固定期望值（维护者工具）")
    parser.add_argument("--material", required=True, help="offline-signoff 包目录")
    parser.add_argument("--candidate", required=True, help="包含 lexmortise/ 的待签收版本根目录")
    args = parser.parse_args()
    material = Path(args.material).resolve()
    if not (material / "tools" / "lxm_oracle.py").is_file():
        raise SystemExit(f"资料包目录不正确：{material} 下缺少 tools/lxm_oracle.py")
    cand = load_candidate(args.candidate)
    write_fixtures(material, cand)
    pinned = build_pinned(material, cand)
    out = material / "expectations" / "pinned.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(pinned, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[pin] 已写出 {out.relative_to(material)}")
    print(f"[pin] 原件锚点 legacy sha256 = {pinned['anchors']['original_byte_sha256']}")
    print(f"[pin] 认可基线 semantic_id   = {pinned['anchors']['approved_baseline_semantic_id']}")


if __name__ == "__main__":
    main()
