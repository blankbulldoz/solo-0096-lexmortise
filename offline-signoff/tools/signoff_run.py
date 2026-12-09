#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""signoff_run.py — 离线签收回执生成器（资料包 + 待签收版本 + Python 标准库）。

用法：

    python3 -I tools/signoff_run.py \
        --material /path/to/offline-signoff \
        --candidate /path/to/lexmortise-release-root \
        --batch core --run-id baseline \
        --out /path/to/receipt-dir

本脚本：
1. 只从 ``expectations/pinned.json`` 读取事先固定的期望值（绝不调用候选程序
   生成期望）；
2. 用同包自带的独立裁决器 ``lxm_oracle`` 从 .lxm 字节重算事实；
3. 以显式路径导入“待签收版本”的 ``lexmortise``，调用其 decode/describe/
   Lookup/receive 取得候选程序的实际输出（不启动任何服务、不装第三方依赖）；
4. 按两类设备策略（media-archive 原件字节归档；repack-allowed 词义+显示证据
   转封签收）逐成员给出结论，并生成 JSON + 中文 Markdown 回执。

退出码：0 全部核对通过；3 候选程序与固定期望存在不符（回执已生成）；
2 资料包自身完整性问题或用法错误。
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import lxm_oracle as oracle  # noqa: E402

EXIT_OK = 0
EXIT_FINDINGS = 3
EXIT_MATERIAL = 2

DEVICE_ORDER = ["media-archive", "repack-allowed"]
POLICY_KEY = {"media-archive": "archive_policy", "repack-allowed": "repack_policy"}


def utc_now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def short_hash(value, length=16):
    return value[:length] if isinstance(value, str) else value


def load_candidate(root):
    """以显式路径加载待签收版本；返回候选 API 句柄与身份记录。"""
    root = Path(root).resolve()
    if not (root / "lexmortise").is_dir():
        raise SystemExit(
            f"候选根目录 {root} 下没有 lexmortise/ 包；"
            f"--candidate 应指向“包含 lexmortise 目录的待签收版本根目录”。")
    # 确保不会误导入工作目录或别处的同名包。
    sys.path.insert(0, str(root))
    for name in list(sys.modules):
        if name == "lexmortise" or name.startswith("lexmortise."):
            del sys.modules[name]
    try:
        import lexmortise  # noqa: F401
        from lexmortise.decode import decode as candidate_decode
        from lexmortise.inspection import describe as candidate_describe
        from lexmortise.lookup import Lookup as CandidateLookup
        from lexmortise.receiving import receive as candidate_receive
        from lexmortise.build import repack as candidate_repack
        from lexmortise.faults import Rejected as CandidateRejected
    except Exception as error:  # 候选本身不可导入属于验收失败，交回执记录
        raise SystemExit(f"待签收程序无法从 {root} 导入：{type(error).__name__}: {error}")

    lookup_file = Path(CandidateLookup.__module__.replace(".", "/"))
    lookup_path = root / "lexmortise" / "lookup.py"
    candidate_info = {
        "root": str(root),
        "package_dir": str(root / "lexmortise"),
        "lookup_py": str(lookup_path),
        "lookup_py_sha256": sha256_file(lookup_path) if lookup_path.is_file() else None,
        "loaded_lookup_module_file": getattr(sys.modules["lexmortise.lookup"], "__file__", None),
    }
    fault_path = root / "FAULT.json"
    if fault_path.is_file():
        try:
            candidate_info["fault_injection"] = json.loads(fault_path.read_text("utf-8"))
        except json.JSONDecodeError:
            candidate_info["fault_injection"] = {"raw": fault_path.read_text("utf-8")}
    return {
        "decode": candidate_decode,
        "describe": candidate_describe,
        "Lookup": CandidateLookup,
        "receive": candidate_receive,
        "repack": candidate_repack,
        "Rejected": CandidateRejected,
        "info": candidate_info,
    }


def candidate_lookup(cand, wire_bundle, key, language):
    try:
        hit = cand["Lookup"](wire_bundle, language).get(key)
        return {"ok": True, "hit": hit, "error": None}
    except cand["Rejected"] as error:
        return {"ok": False, "hit": None, "error": error.public()}


def evidence_devices(pinned_devices, tokens):
    """把发生偏差的证据字段映射到依赖该证据的设备画像。"""
    affected = []
    for profile_id in DEVICE_ORDER:
        deps = set(pinned_devices.get(profile_id, {}).get("evidence_dependencies", []))
        if deps & set(tokens):
            affected.append(profile_id)
    return affected


def evaluate_device(profile_id, member, pin_member, wire_sha, oracle_bundle,
                     oracle_error, baseline_semantic):
    """独立设备策略引擎：只依据 oracle 事实与 pinned 信任记录裁决。"""
    policy = pin_member[POLICY_KEY[profile_id]]
    mode = policy["mode"]
    if not pin_member.get("structure_valid", True) or oracle_bundle is None:
        return {"decision": "reject", "reason_code": "structure_invalid",
                "basis": {"oracle_error": oracle_error,
                          "pinned_expected_error": pin_member.get("expected_error")}}

    byte_pin_match = wire_sha == pin_member["byte_sha256"]
    semantic_match = oracle_bundle.semantic_id == pin_member["semantic_id"]

    if profile_id == "media-archive":
        if mode == "original_anchor":
            anchor = pin_member["byte_sha256"]
            if byte_pin_match and wire_sha == anchor:
                return {"decision": "accept",
                        "reason_code": "original_byte_identity_verified",
                        "basis": {"sha256": wire_sha, "matches_pinned_original": True}}
            return {"decision": "reject", "reason_code": "byte_identity_mismatch",
                    "basis": {"member_sha256": wire_sha, "anchor_sha256": anchor}}
        if mode == "repack_against_anchor":
            anchor = pinned_anchor_hash(pin_member)
            if wire_sha == anchor:
                return {"decision": "accept",
                        "reason_code": "original_byte_identity_verified",
                        "basis": {"sha256": wire_sha, "matches_anchor": True}}
            return {"decision": "reject", "reason_code": "byte_identity_mismatch",
                    "basis": {"member_sha256": wire_sha, "archived_original_sha256": anchor,
                              "note": "重封件字节不同于介质原件；归档设备只收原件。"}}
        if mode == "self_pinned_original":
            if byte_pin_match:
                return {"decision": "accept",
                        "reason_code": "own_original_byte_identity_verified",
                        "basis": {"sha256": wire_sha, "matches_member_pin": True}}
            return {"decision": "reject", "reason_code": "pinned_byte_mismatch",
                    "basis": {"member_sha256": wire_sha,
                              "pinned_sha256": pin_member["byte_sha256"]}}
        if mode == "structure_gate":
            return {"decision": "reject", "reason_code": "structure_invalid",
                    "basis": oracle_error}

    if profile_id == "repack-allowed":
        if mode == "baseline_equivalence":
            if oracle_bundle.semantic_id != baseline_semantic:
                diff = oracle.semantic_diff(
                    load_oracle_bundle_cached(pin_member["_baseline_path"]),
                    oracle_bundle) if "_baseline_path" in pin_member else None
                drift = pin_member.get("drift_declaration")
                return {"decision": "reject", "reason_code": "semantic_identity_drift",
                        "basis": {"member_semantic_id": oracle_bundle.semantic_id,
                                  "baseline_semantic_id": baseline_semantic,
                                  "oracle_diff": diff,
                                  "declared_drift": drift}}
            return {"decision": "accept",
                    "reason_code": "semantic_identity_and_display_verified",
                    "basis": {"semantic_id": oracle_bundle.semantic_id,
                              "matches_approved_baseline": True}}
        if mode == "own_semantic_and_evidence":
            if semantic_match:
                return {"decision": "accept",
                        "reason_code": "independent_semantic_and_display_verified",
                        "basis": {"semantic_id": oracle_bundle.semantic_id,
                                  "matches_member_pin": True}}
            return {"decision": "reject", "reason_code": "semantic_identity_mismatch",
                    "basis": {"oracle_semantic_id": oracle_bundle.semantic_id,
                              "pinned_semantic_id": pin_member["semantic_id"]}}
        if mode == "structure_gate":
            return {"decision": "reject", "reason_code": "structure_invalid",
                    "basis": oracle_error}
    raise ValueError(f"未知设备策略 {profile_id}/{mode}")


_BASELINE_CACHE = {}


def pinned_anchor_hash(pin_member):
    # 由 run() 在调用前把 anchors 注入 pin_member["_anchors"]。
    return pin_member["_anchors"]["original_byte_sha256"]


def load_oracle_bundle_cached(path):
    if path not in _BASELINE_CACHE:
        _BASELINE_CACHE[path] = oracle.parse_file(path)
    return _BASELINE_CACHE[path]


def render_markdown(receipt):
    r = receipt
    lines = []
    add = lines.append
    add(f"# 离线签收回执 · {r['run_id']}")
    add("")
    add(f"- 生成时间（UTC）：{r['generated_utc']}")
    add(f"- 回执格式：`{r['receipt_format']}`")
    add(f"- 资料包：`{r['material']['dir']}`")
    add(f"- 固定期望值：`{r['material']['pinned_path']}`（sha256 `{r['material']['pinned_sha256'][:16]}…`）")
    add(f"- 独立裁决器：`{r['material']['oracle_path']}`（sha256 `{r['material']['oracle_sha256'][:16]}…`）")
    add(f"- 待签收版本：`{r['candidate']['root']}`")
    add(f"  - `lexmortise/lookup.py` sha256 `{r['candidate']['lookup_py_sha256'][:16]}…`")
    if r["candidate"].get("fault_injection"):
        fi = r["candidate"]["fault_injection"]
        add(f"  - ⚠️ 候选副本含演练故障注入：`{fi.get('mutation_id', fi)}`")
    add(f"- 运行方式：Python {r['generator']['python_version']}，仅标准库；未启动服务、未安装第三方依赖。")
    add("")
    gate = r["gate"]
    banner = "✅ 签收核对通过（候选程序与独立固定期望全部一致）" if gate["status"] == "pass" \
        else "❌ 签收核对未通过（发现候选程序与独立期望不符，见“复验发现”）"
    add(f"## 结论横幅：{banner}")
    add("")
    add(f"核对计数：成员 {gate['counts']['members']}；术语场景 "
        f"{gate['counts']['scenarios']}；候选符合场景 "
        f"{gate['counts']['scenario_candidate_pass']}/{gate['counts']['scenarios']}；"
        f"独立裁决符合场景 {gate['counts']['scenario_oracle_pass']}/{gate['counts']['scenarios']}；"
        f"设备策略单元 {gate['counts']['device_cells_match']}/{gate['counts']['device_cells']} "
        f"与固定期望一致。")
    add("")

    add("## 一、两类设备的签收结论矩阵")
    add("")
    add("| 批次成员 | 角色 | 介质原件归档 `media-archive` | 允许转封 `repack-allowed` |")
    add("| --- | --- | --- | --- |")
    for member_id in r["batch"]:
        m = r["members"][member_id]
        cells = r["device_matrix"]
        arch = cells["media-archive"]["cells"][member_id]
        rep = cells["repack-allowed"]["cells"][member_id]

        def cell_text(cell):
            mark = "✓" if cell["matches_pinned_expected"] else "✗"
            return f"{cell['decision']}（{cell['reason_code']}）{mark}"

        add(f"| `{member_id}` | {m['role_zh']} | {cell_text(arch)} | {cell_text(rep)} |")
    add("")
    add("> 标记 ✓/✗ 表示实际独立策略结论是否与 `pinned.json` 中事先固定的设备期望一致。")
    add("")

    add("## 二、两种身份核对（字节身份 / 词义身份）")
    add("")
    add("| 成员 | 字节数 | 整包 SHA-256（前 20） | 字节钉 | 词义身份（前 16） | 三方一致 | 结构 |")
    add("| --- | --- | --- | --- | --- | --- | --- |")
    for member_id in r["batch"]:
        ident = r["identity"][member_id]
        sem = ident.get("semantic_id") or "—"
        triple = "—" if ident.get("structure_valid") is False else (
            "✅" if ident["semantic_triple_match"] else "❌")
        struct = "合法" if ident["structure_valid"] else f"拒绝 `{ident['oracle_error']['code']}`"
        add(f"| `{member_id}` | {ident['size']} | `{short_hash(ident['wire_sha256'], 20)}` | "
            f"{'✅' if ident['byte_pin_match'] else '❌'} | `{short_hash(sem, 16)}` | {triple} | {struct} |")
    add("")
    anchors = r["anchors"]
    add(f"原件锚点：`{anchors['approved_original_member']}` 字节 SHA-256 "
        f"`{anchors['original_byte_sha256']}`；认可基线词义身份 "
        f"`{anchors['approved_baseline_semantic_id']}`。")
    add("")
    rr = r.get("runtime_repack")
    if rr:
        add("**候选 `repack` 运行时复现**：用待签收程序把原件锚点按 "
            f"`version={rr.get('options', {}).get('version')}, "
            f"width={rr.get('options', {}).get('width')}, mode={rr.get('options', {}).get('mode')}` "
            "重封，产物 "
            + (f"sha256 `{rr.get('produced_sha256')}`（{rr.get('produced_size')} 字节），"
               f"逐字节等于随包钉住的 `repack-alt.lxm`："
               f"{'✅' if rr.get('matches_pinned_repack_alt') else '❌'}；"
               f"独立裁决词义身份等于认可基线："
               f"{'✅' if rr.get('matches_approved_baseline_semantic') else '❌'}；"
               f"与原件字节不同：{'✅' if rr.get('byte_differs_from_anchor') else '❌'}。"
               if "produced_sha256" in rr else f"重封复现失败：`{rr.get('error')}`")
        )
        add("")

    add("## 三、关键术语实际显示证据（独立期望 × 独立裁决 × 候选程序）")
    add("")
    add("| 成员 / 场景 | 键 @ 请求语言 | 字段 | 固定期望 | 独立裁决 | 候选程序 | 判定 |")
    add("| --- | --- | --- | --- | --- | --- | --- |")
    for sr in r["scenario_results"]:
        loc = f"`{sr['member_id']}`<br>`{sr['scenario_id']}`"
        key_lang = f"`{sr['key']}` @ `{sr['requested_language']}`"

        def ev(e):
            if e is None:
                return "—"
            lang = e.get("hit_language", e.get("language"))
            return (f"终点 `{e['terminal']}`；语言 `{lang}`；"
                    f"回退 {str(e['fallback']).lower()}；文字“{e['text']}”")

        status = "✅" if sr["candidate_matches_pin"] and sr["oracle_matches_pin"] else "❌"
        add(f"| {loc} | {key_lang} | 全字段 | {ev(sr['expected'])} | {ev(sr['oracle_actual'])} "
            f"| {ev(sr['candidate_actual'])} | {status} |")
    add("")

    add("## 四、复验发现（候选程序与独立固定期望的偏差）")
    add("")
    if not r["findings"]:
        add("无。候选程序的全部场景输出、身份与拒绝码均与独立固定期望一致。")
    else:
        for index, finding in enumerate(r["findings"], 1):
            add(f"### 发现 {index}：{finding['title_zh']}")
            add("")
            add(f"- 发现编号：`{finding['finding_id']}`；类别：`{finding['kind']}`；严重度：{finding['severity']}")
            add(f"- 受影响设备：" + "、".join(
                f"`{p}`（{r['devices'][p]['label_zh']}）" for p in finding["affected_device_profiles"]))
            if not finding["affected_device_profiles"]:
                add("- 受影响设备：无（仅资料包完整性问题）")
            add(f"- 不受影响设备：" + "、".join(
                f"`{p}`（{r['devices'][p]['label_zh']}）"
                for p in DEVICE_ORDER if p not in finding["affected_device_profiles"]))
            add(f"- 受影响成员：`{finding['member_id']}`（`{finding['file']}`）")
            add(f"- 受影响术语：键 `{finding['key']}`；请求语言 `{finding['requested_language']}`")
            exp = finding["expected"]
            cand = finding["candidate_actual"]
            add(f"- 预期语言：**`{exp['hit_language']}`**（该成员源语言 "
                f"`{r['source_language_for'][finding['member_id']]}`）；"
                f"预期回退标记：`{str(exp['fallback']).lower()}`；预期终点 `{exp['terminal']}`；"
                f"预期逐字文本：“{exp['text']}”")
            if cand is not None:
                add(f"- 候选实际报告：语言 `{cand['language']}`；回退 "
                    f"`{str(cand['fallback']).lower()}`；终点 `{cand['terminal']}`；"
                    f"文本“{cand['text']}”")
            inv = finding.get("invariant_unchanged", {})
            if inv:
                add(f"- 保持不动的身份证据：字节 SHA-256 `{inv.get('byte_sha256')}`；"
                    f"词义身份 `{inv.get('semantic_id')}`；显示文本逐字相同："
                    f"`{str(inv.get('text_identical')).lower()}`")
            add(f"- 处置：该候选版本不得用于签发受影响设备的回执；请修复后用同一资料包、"
                f"同一批输入重跑本命令复验。")
            add("")

    add("## 五、同批保持不变的结论")
    add("")
    add(f"- 通过的术语场景 {gate['counts']['scenario_candidate_pass']}/"
        f"{gate['counts']['scenarios']}；未列入第四节的场景结论全部保留。")
    unaffected = r["summary"]["unaffected_device_conclusions"]
    if unaffected:
        add("- 设备矩阵中与本次偏差无关的结论保持不变：")
        for item in unaffected:
            add(f"  - `{item['profile']}` / `{item['member_id']}`："
                f"{item['decision']}（{item['reason_code']}）")
    add("")
    add("## 六、可重复验收步骤")
    add("")
    add("```bash")
    add("# 1) 一键演练（基线 → 注入回退误报 → 末轮重封重跑 → 对照假全通过演示）")
    add("bash offline-signoff/run.sh /path/to/lexmortise-release-root")
    add("")
    add("# 2) 或单独生成一份回执（离线、标准库、无服务）")
    add("python3 -I offline-signoff/tools/signoff_run.py \\")
    add("  --material offline-signoff \\")
    add("  --candidate /path/to/lexmortise-release-root \\")
    add("  --batch core --run-id baseline \\")
    add("  --out offline-signoff/receipts/baseline")
    add("```")
    add("")
    return "\n".join(lines) + "\n"


def run(args):
    material = Path(args.material).resolve()
    pinned_path = material / "expectations" / "pinned.json"
    if not pinned_path.is_file():
        print(f"[fatal] 找不到固定期望值 {pinned_path}", file=sys.stderr)
        return EXIT_MATERIAL
    pinned = json.loads(pinned_path.read_text("utf-8"))
    devices = pinned["devices"]
    batches = pinned["batches"]
    if args.batch not in batches:
        print(f"[fatal] 未知批次 {args.batch}，可选 {sorted(batches)}", file=sys.stderr)
        return EXIT_MATERIAL
    batch_ids = batches[args.batch]
    members_pin = pinned["members"]
    anchors = pinned["anchors"]

    oracle_path = HERE / "lxm_oracle.py"
    candidate = load_candidate(args.candidate)

    out_dir = Path(args.out).resolve() if args.out else material / "receipts" / args.run_id
    out_dir.mkdir(parents=True, exist_ok=True)

    # ---- 资料包自完整性：字节钉、oracle 重算必须与 pinned 一致 --------------
    material_problems = []
    identity = {}
    oracle_bundles = {}
    oracle_errors = {}
    wires = {}
    source_language_for = {}

    for member_id in batch_ids:
        pin = members_pin[member_id]
        file_path = material / pin["file"]
        if not file_path.is_file():
            material_problems.append(f"{member_id}: 缺少夹具文件 {pin['file']}")
            continue
        wire = file_path.read_bytes()
        wires[member_id] = wire
        wire_sha = hashlib.sha256(wire).hexdigest()
        byte_pin_match = wire_sha == pin["byte_sha256"]
        if not byte_pin_match:
            material_problems.append(
                f"{member_id}: 字节 sha256 {wire_sha} 与钉值 {pin['byte_sha256']} 不符")

        oracle_bundle = None
        oracle_error = None
        try:
            oracle_bundle = oracle.parse_wire(wire)
            oracle_bundles[member_id] = oracle_bundle
            source_language_for[member_id] = oracle_bundle.languages[0]
            if oracle_bundle.semantic_id != pin.get("semantic_id"):
                material_problems.append(
                    f"{member_id}: oracle 词义身份 {oracle_bundle.semantic_id} "
                    f"与钉值 {pin.get('semantic_id')} 不符")
        except oracle.OracleReject as error:
            oracle_error = error.public()
            oracle_errors[member_id] = oracle_error
            source_language_for[member_id] = (pin.get("languages") or ["?"])[0]
            if oracle_error != pin.get("expected_error"):
                material_problems.append(
                    f"{member_id}: oracle 错误 {oracle_error} 与钉值 "
                    f"{pin.get('expected_error')} 不符")

        # 候选程序身份（inspect 等价信息）
        candidate_bundle = None
        candidate_error = None
        candidate_describe = None
        try:
            candidate_bundle = candidate["decode"](wire)
            candidate_describe = candidate["describe"](candidate_bundle)
        except candidate["Rejected"] as error:
            candidate_error = error.public()

        semantic_triple = None
        if oracle_bundle is not None and candidate_bundle is not None:
            semantic_triple = (
                oracle_bundle.semantic_id == pin.get("semantic_id")
                == candidate_bundle.semantic_id
                and candidate_bundle.wire_id == wire_sha)
            if candidate_bundle.semantic_id != pin.get("semantic_id"):
                material_problems.append(
                    f"{member_id}: 候选词义身份 {candidate_bundle.semantic_id} "
                    f"与钉值 {pin.get('semantic_id')} 不符")
        elif pin.get("structure_valid") is False:
            if candidate_error != pin.get("expected_error"):
                material_problems.append(
                    f"{member_id}: 候选错误 {candidate_error} 与钉值 "
                    f"{pin.get('expected_error')} 不符")

        identity[member_id] = {
            "file": pin["file"],
            "role_zh": pin.get("role_zh") or (
                pin["drill_note"].split("：")[0] if pin.get("drill_note") else pin["role"]),
            "role": pin["role"],
            "size": len(wire),
            "wire_sha256": wire_sha,
            "byte_pin_match": byte_pin_match,
            "structure_valid": oracle_bundle is not None,
            "oracle_error": oracle_error,
            "candidate_error": candidate_error,
            "semantic_id": oracle_bundle.semantic_id if oracle_bundle else pin.get("semantic_id"),
            "pinned_semantic_id": pin.get("semantic_id"),
            "candidate_semantic_id": candidate_bundle.semantic_id if candidate_bundle else None,
            "candidate_wire_id": candidate_bundle.wire_id if candidate_bundle else None,
            "semantic_triple_match": bool(semantic_triple),
            "candidate_describe": candidate_describe,
            "version": oracle_bundle.version if oracle_bundle else pin.get("version"),
            "languages": list(oracle_bundle.languages) if oracle_bundle else pin.get("languages"),
        }

    if material_problems:
        receipt = {
            "receipt_format": "lexmortise-offline-signoff/receipt-1",
            "run_id": args.run_id,
            "generated_utc": utc_now_iso(),
            "gate": {"status": "material_error", "problems": material_problems},
            "material": {"dir": str(material)},
            "candidate": candidate["info"],
        }
        (out_dir / "receipt.json").write_text(
            json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("[fatal] 资料包/钉值自完整性失败：", file=sys.stderr)
        for problem in material_problems:
            print("  - " + problem, file=sys.stderr)
        return EXIT_MATERIAL

    # ---- 术语场景三方对照 ---------------------------------------------------
    scenario_results = []
    findings = []
    finding_seq = 0

    def add_finding(payload):
        nonlocal finding_seq
        finding_seq += 1
        payload["finding_id"] = f"F-SIGNOFF-{finding_seq:03d}"
        findings.append(payload)

    for member_id in batch_ids:
        pin = members_pin[member_id]
        ob = oracle_bundles.get(member_id)
        cb = None
        # 重新取得候选 bundle（上面 identity 段已 decode 过；这里复用一次解码即可）
        try:
            cb = candidate["decode"](wires[member_id])
        except candidate["Rejected"]:
            cb = None

        for scenario in pin.get("scenarios", []):
            sid = scenario["id"]
            key = scenario["key"]
            lang = scenario["language"]
            expected = scenario["expected"]

            oracle_actual = None
            oracle_error = None
            if ob is not None:
                try:
                    hit = oracle.lookup(ob, key, lang)
                    oracle_actual = None if hit is None else {
                        "key": hit["key"], "terminal": hit["terminal"],
                        "language": hit["language"], "text": hit["text"],
                        "fallback": hit["fallback"]}
                except oracle.OracleReject as error:
                    oracle_error = error.public()

            cand_result = candidate_lookup(candidate, cb, key, lang) if cb is not None else \
                {"ok": False, "hit": None, "error": "bundle_unavailable"}
            candidate_actual = None
            candidate_error = cand_result["error"]
            if cand_result["ok"] and cand_result["hit"] is not None:
                h = cand_result["hit"]
                candidate_actual = {
                    "key": h["key"], "terminal": h["terminal"],
                    "language": h["language"], "text": h["text"],
                    "fallback": h["fallback"]}

            oracle_compact = None if oracle_actual is None else {
                "terminal": oracle_actual["terminal"], "hit_language": oracle_actual["language"],
                "fallback": oracle_actual["fallback"], "text": oracle_actual["text"]}
            candidate_compact = None if candidate_actual is None else {
                "terminal": candidate_actual["terminal"],
                "hit_language": candidate_actual["language"],
                "fallback": candidate_actual["fallback"], "text": candidate_actual["text"]}

            oracle_matches = oracle_compact == expected
            candidate_matches = candidate_compact == expected
            result_record = {
                "member_id": member_id,
                "scenario_id": sid,
                "key": key,
                "requested_language": lang,
                "expected": expected,
                "oracle_actual": oracle_actual,
                "candidate_actual": candidate_actual,
                "candidate_error": candidate_error,
                "oracle_error": oracle_error,
                "oracle_matches_pin": oracle_matches,
                "candidate_matches_pin": candidate_matches,
                "oracle_candidate_agree": oracle_compact == candidate_compact,
                "drill": scenario.get("drill"),
                "note": scenario.get("note"),
            }
            scenario_results.append(result_record)

            if not candidate_matches:
                changed_tokens = []
                title_parts = []
                if candidate_compact is None:
                    changed_tokens += ["structure"]
                    title_parts.append("候选程序未返回命中")
                else:
                    # 紧凑对照结构统一使用 hit_language/fallback/text/terminal 字段名。
                    field_tokens = [
                        ("hit_language", "hit_language"),
                        ("fallback", "fallback_flag"),
                        ("text", "display_text"),
                        ("terminal", "endpoint"),
                    ]
                    for exp_field, dep_token in field_tokens:
                        if expected.get(exp_field) != candidate_compact.get(exp_field):
                            changed_tokens.append(dep_token)
                            title_parts.append(
                                f"{exp_field}: 期望 {expected.get(exp_field)!r} / "
                                f"候选 {candidate_compact.get(exp_field)!r}")
                affected = evidence_devices(devices, changed_tokens)
                text_identical = (
                    candidate_actual is not None
                    and expected.get("text") == candidate_actual.get("text"))
                add_finding({
                    "kind": "candidate_evidence_mismatch",
                    "title_zh": f"{member_id}/{sid} 候选输出偏离独立固定期望（"
                                + "；".join(title_parts) + "）",
                    "severity": "blocker",
                    "member_id": member_id,
                    "file": pin["file"],
                    "scenario_id": sid,
                    "key": key,
                    "requested_language": lang,
                    "expected": expected,
                    "oracle_actual": oracle_actual,
                    "candidate_actual": candidate_actual,
                    "candidate_error": candidate_error,
                    "changed_evidence_tokens": sorted(set(changed_tokens)),
                    "affected_device_profiles": affected,
                    "invariant_unchanged": {
                        "byte_sha256": identity[member_id]["wire_sha256"],
                        "semantic_id": identity[member_id]["semantic_id"],
                        "text_identical": text_identical,
                    },
                })

    # ---- 候选批收（receive 入口，按 MAX_BATCH=4 分块，保持原序） -----------
    batch_receive = []
    specs = [{"bytes": base64.b64encode(wires[mid]).decode("ascii")} for mid in batch_ids]
    chunk_size = 4
    for start in range(0, len(specs), chunk_size):
        chunk_specs = specs[start:start + chunk_size]
        try:
            chunk_result = candidate["receive"](chunk_specs)
            batch_receive.append({"offset": start, "members": chunk_result["members"]})
        except candidate["Rejected"] as error:
            batch_receive.append({"offset": start, "error": error.public()})

    # ---- 候选 repack 运行时复现：用候选自身把原件锚点重封为固定末轮件 ------
    # 与 author_fixtures 生成 repack-alt 时完全相同的调用；若候选 repack 确定，
    # 产物应逐字节等于随包钉住的 fixtures/reruns/repack-alt.lxm。
    runtime_repack = None
    try:
        anchor_member_id = anchors["approved_original_member"]
        anchor_bundle = candidate["decode"](wires[anchor_member_id])
        repack_options = {"version": 2, "width": 8, "mode": "zlib"}
        repacked_wire = candidate["repack"](anchor_bundle, **repack_options)
        produced_sha = hashlib.sha256(repacked_wire).hexdigest()
        rr_oracle = oracle.parse_wire(repacked_wire)
        alt_pin = members_pin.get("repack-alt")
        runtime_repack = {
            "source_member": anchor_member_id,
            "source_sha256": anchors["original_byte_sha256"],
            "options": repack_options,
            "produced_size": len(repacked_wire),
            "produced_sha256": produced_sha,
            "pinned_repack_alt_sha256": alt_pin["byte_sha256"] if alt_pin else None,
            "matches_pinned_repack_alt": bool(alt_pin)
                and produced_sha == alt_pin["byte_sha256"],
            "oracle_semantic_id": rr_oracle.semantic_id,
            "matches_approved_baseline_semantic":
                rr_oracle.semantic_id == anchors["approved_baseline_semantic_id"],
            "byte_differs_from_anchor": produced_sha != anchors["original_byte_sha256"],
        }
    except Exception as error:  # 重封链路失败必须在回执中可见
        runtime_repack = {"error": f"{type(error).__name__}: {error}"}

    # ---- 设备策略矩阵（独立裁决 + 固定策略） -------------------------------
    # 给 baseline_equivalence 的 revision 差异比对准备基线 bundle 路径
    baseline_member_id = anchors["approved_original_member"]
    baseline_path = material / members_pin[baseline_member_id]["file"]
    for mid in batch_ids:
        members_pin[mid].setdefault("_anchors", anchors)
        members_pin[mid]["_baseline_path"] = baseline_path

    device_matrix = {}
    device_cell_match_count = 0
    device_cell_total = 0
    for profile_id in DEVICE_ORDER:
        cells = {}
        for member_id in batch_ids:
            pin = members_pin[member_id]
            cell = evaluate_device(
                profile_id, member_id, pin, identity[member_id]["wire_sha256"],
                oracle_bundles.get(member_id), oracle_errors.get(member_id),
                anchors["approved_baseline_semantic_id"])
            expected_decision = pin[POLICY_KEY[profile_id]]["expected_decision"]
            cell["expected_decision"] = expected_decision
            cell["matches_pinned_expected"] = cell["decision"] == expected_decision
            device_cell_total += 1
            if cell["matches_pinned_expected"]:
                device_cell_match_count += 1
            cells[member_id] = cell
        device_matrix[profile_id] = {
            "label_zh": devices[profile_id]["label_zh"],
            "rule": devices[profile_id]["rule"],
            "cells": cells,
        }

    # 矩阵不符也作为发现（理论上资料包自洽时不会发生）
    for profile_id in DEVICE_ORDER:
        for member_id, cell in device_matrix[profile_id]["cells"].items():
            if not cell["matches_pinned_expected"]:
                add_finding({
                    "kind": "device_policy_matrix_mismatch",
                    "title_zh": f"{profile_id} 对 {member_id} 的独立策略结论 "
                                f"{cell['decision']} 与固定期望 {cell['expected_decision']} 不符",
                    "severity": "blocker",
                    "member_id": member_id,
                    "file": members_pin[member_id]["file"],
                    "key": None,
                    "requested_language": None,
                    "expected": {"decision": cell["expected_decision"]},
                    "oracle_actual": cell,
                    "candidate_actual": None,
                    "affected_device_profiles": [profile_id],
                    "invariant_unchanged": {},
                })

    scenario_pass = sum(1 for sr in scenario_results if sr["candidate_matches_pin"])
    oracle_pass = sum(1 for sr in scenario_results if sr["oracle_matches_pin"])
    gate_status = "pass" if not findings else "fail"

    affected_devices = sorted({p for f in findings for p in f["affected_device_profiles"]},
                              key=DEVICE_ORDER.index)
    unaffected_conclusions = []
    for profile_id in DEVICE_ORDER:
        if profile_id in affected_devices:
            continue
        for member_id in batch_ids:
            cell = device_matrix[profile_id]["cells"][member_id]
            unaffected_conclusions.append({
                "profile": profile_id, "member_id": member_id,
                "decision": cell["decision"], "reason_code": cell["reason_code"]})

    receipt = {
        "receipt_format": "lexmortise-offline-signoff/receipt-1",
        "run_id": args.run_id,
        "generated_utc": utc_now_iso(),
        "generator": {
            "tool": "tools/signoff_run.py",
            "python_version": sys.version.split()[0],
            "stdlib_only": True,
            "service_started": False,
            "third_party_dependencies": [],
        },
        "material": {
            "dir": str(material),
            "pinned_path": str(pinned_path),
            "pinned_sha256": sha256_file(pinned_path),
            "oracle_path": str(oracle_path),
            "oracle_sha256": sha256_file(oracle_path),
            "schema_version": pinned.get("schema_version"),
        },
        "candidate": candidate["info"],
        "batch": batch_ids,
        "devices": devices,
        "anchors": anchors,
        "members": {mid: {"role": members_pin[mid]["role"],
                          "role_zh": identity[mid]["role_zh"]} for mid in batch_ids},
        "source_language_for": source_language_for,
        "identity": identity,
        "scenario_results": scenario_results,
        "findings": findings,
        "device_matrix": device_matrix,
        "candidate_batch_receive": batch_receive,
        "runtime_repack": runtime_repack,
        "summary": {
            "headline_zh": (
                "全部核对通过：两类设备结论与独立固定期望一致。"
                if gate_status == "pass"
                else f"发现 {len(findings)} 项候选程序偏差；受影响设备："
                     + "、".join(devices[p]["label_zh"] for p in affected_devices)
                     + "。"),
            "affected_device_profiles": affected_devices,
            "unaffected_device_conclusions": unaffected_conclusions,
            "scenario_pass": scenario_pass,
            "scenario_total": len(scenario_results),
        },
        "gate": {
            "status": gate_status,
            "exit_code": EXIT_OK if gate_status == "pass" else EXIT_FINDINGS,
            "counts": {
                "members": len(batch_ids),
                "scenarios": len(scenario_results),
                "scenario_candidate_pass": scenario_pass,
                "scenario_oracle_pass": oracle_pass,
                "device_cells": device_cell_total,
                "device_cells_match": device_cell_match_count,
                "findings": len(findings),
            },
        },
    }

    (out_dir / "receipt.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md = render_markdown(receipt)
    (out_dir / "receipt.md").write_text(md, encoding="utf-8")

    print(f"[receipt] run={args.run_id} batch={args.batch} gate={gate_status} "
          f"scenarios={scenario_pass}/{len(scenario_results)} "
          f"device_cells={device_cell_match_count}/{device_cell_total} findings={len(findings)}")
    print(f"[receipt] JSON -> {out_dir / 'receipt.json'}")
    print(f"[receipt] MD   -> {out_dir / 'receipt.md'}")
    if findings:
        for finding in findings:
            print(f"  [FINDING] {finding['finding_id']} {finding['title_zh']}")
            print(f"            affected_devices={finding['affected_device_profiles']} "
                  f"member={finding['member_id']} key={finding['key']}")
    return receipt["gate"]["exit_code"]


def main():
    parser = argparse.ArgumentParser(description="离线签收回执生成器（独立期望 + 独立裁决 + 候选对照）")
    parser.add_argument("--material", default=str(HERE.parent),
                        help="offline-signoff 资料包目录（默认 tools/ 的父目录）")
    parser.add_argument("--candidate", required=True,
                        help="待签收版本根目录（其下含 lexmortise/ 包）")
    parser.add_argument("--batch", choices=sorted(json.loads(
        (HERE.parent / "expectations" / "pinned.json").read_text("utf-8"))["batches"]),
        default="core", help="pinned.json 中定义的批次")
    parser.add_argument("--run-id", default="run", help="回执运行标识（决定默认输出子目录）")
    parser.add_argument("--out", default=None, help="回执输出目录（默认 receipts/<run-id>）")
    args = parser.parse_args()
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
