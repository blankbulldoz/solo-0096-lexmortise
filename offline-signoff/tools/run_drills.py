#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_drills.py — 离线签收包一键演练与复验编排（仅标准库、离线、无服务）。

按任务叙述顺序执行四轮：

  0. （可选 --regenerate-fixtures）用维护者工具重建夹具与 pinned.json；
  1. baseline：对 pristine 待签收版本跑 core 批次 → 两类设备不同结论；
  2. mutation：复制候选并注入“单次源语言回退误报为直接译文”，对同一资料包、
     同一 core 批次重跑 → 必须精确指出受影响设备/术语/预期语言，其余全保留；
  3. naive：用“期望值由候选自生成”的旧办法跑故障副本 → 必须仍 all_pass
     （证明循环验证的假全通过），与 pinned 回执形成对照；
  4. alt-rerun：pristine 候选跑 rerun 批次（core + 新的词义一致字节不同
     重封件 repack-alt）→ 原件归档设备拒绝，转封设备按独立证据签收。

最后做结构化断言并写出 receipts/drill-report.md。全部演练断言成立时退出 0。

用法：
    python3 -I tools/run_drills.py --material <pack-dir> --candidate <release-root>
    bash run.sh <release-root>
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
DEFAULT_MATERIAL = TOOLS.parent


def utc_now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


EXPECTED_CORE_MATRIX = {
    "legacy": {"media-archive": ("accept", "original_byte_identity_verified"),
               "repack-allowed": ("accept", "semantic_identity_and_display_verified")},
    "workshop": {"media-archive": ("reject", "byte_identity_mismatch"),
                 "repack-allowed": ("accept", "semantic_identity_and_display_verified")},
    "fallback-source": {"media-archive": ("accept", "own_original_byte_identity_verified"),
                        "repack-allowed": ("accept", "independent_semantic_and_display_verified")},
    "revision": {"media-archive": ("accept", "own_original_byte_identity_verified"),
                 "repack-allowed": ("reject", "semantic_identity_drift")},
    "short": {"media-archive": ("reject", "structure_invalid"),
              "repack-allowed": ("reject", "structure_invalid")},
    "prefix": {"media-archive": ("reject", "structure_invalid"),
               "repack-allowed": ("reject", "structure_invalid")},
}
EXPECTED_ALT_CELLS = {
    "repack-alt": {"media-archive": ("reject", "byte_identity_mismatch"),
                   "repack-allowed": ("accept", "independent_semantic_and_display_verified")},
}


class Drill:
    def __init__(self, material: Path, candidate: Path):
        self.material = material
        self.candidate = candidate
        self.checks = []
        self.logs = []

    def check(self, name, ok, detail=""):
        self.checks.append({"name": name, "ok": bool(ok), "detail": str(detail)})
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail and not ok else ""))
        return bool(ok)

    def run_tool(self, script, args, expect_rc=(0,), label=""):
        cmd = [sys.executable, "-I", str(TOOLS / script)] + [str(a) for a in args]
        print(f"\n$ {' '.join(cmd)}")
        proc = subprocess.run(cmd, capture_output=True, text=True, cwd=str(self.material))
        self.logs.append({"label": label or script, "cmd": cmd, "rc": proc.returncode,
                          "stdout": proc.stdout[-4000:], "stderr": proc.stderr[-4000:]})
        if proc.stdout.strip():
            print(proc.stdout.strip())
        if proc.returncode not in expect_rc:
            print(proc.stderr)
        return proc

    def load_json(self, rel):
        return json.loads((self.material / rel).read_text("utf-8"))

    def matrix(self, receipt):
        out = {}
        for profile, block in receipt["device_matrix"].items():
            for member, cell in block["cells"].items():
                out.setdefault(member, {})[profile] = (cell["decision"], cell["reason_code"])
        return out

    def assert_matrix(self, receipt, expected, prefix):
        matrix = self.matrix(receipt)
        ok_all = True
        for member, profiles in expected.items():
            for profile, (decision, reason) in profiles.items():
                actual = matrix.get(member, {}).get(profile)
                ok = actual == (decision, reason)
                ok_all &= self.check(
                    f"{prefix} 矩阵 {member}/{profile} = {decision}/{reason}",
                    ok, f"actual={actual}")
        # 每个单元都必须与 pinned 期望标记一致
        mismatched = [(p, m) for p, block in receipt["device_matrix"].items()
                      for m, c in block["cells"].items()
                      if not c["matches_pinned_expected"]]
        ok_all &= self.check(f"{prefix} 全部设备单元 matches_pinned_expected",
                              not mismatched, mismatched)
        return ok_all


def main():
    parser = argparse.ArgumentParser(description="离线签收包一键演练")
    parser.add_argument("--material", default=str(DEFAULT_MATERIAL))
    parser.add_argument("--candidate", default=str(DEFAULT_MATERIAL.parent),
                        help="待签收版本根目录（含 lexmortise/），默认资料包上级目录")
    parser.add_argument("--regenerate-fixtures", action="store_true",
                        help="先运行 author_fixtures.py 重建夹具与 pinned.json（维护者操作）")
    args = parser.parse_args()

    material = Path(args.material).resolve()
    candidate = Path(args.candidate).resolve()
    drill = Drill(material, candidate)
    print(f"资料包 material : {material}")
    print(f"待签收 candidate: {candidate}")

    pinned_path = material / "expectations" / "pinned.json"
    if not pinned_path.is_file():
        if args.regenerate_fixtures:
            drill.run_tool("author_fixtures.py",
                           ["--material", material, "--candidate", candidate],
                           label="author_fixtures")
        else:
            raise SystemExit("缺少 expectations/pinned.json；维护者可加 --regenerate-fixtures 生成。")
    pinned = json.loads(pinned_path.read_text("utf-8"))

    if args.regenerate_fixtures and pinned_path.is_file():
        drill.run_tool("author_fixtures.py",
                       ["--material", material, "--candidate", candidate],
                       label="author_fixtures")
        pinned = json.loads(pinned_path.read_text("utf-8"))

    # 0) 夹具齐备
    missing = [m["file"] for m in pinned["members"].values()
               if not (material / m["file"]).is_file()]
    drill.check("全部随包夹具存在", not missing, missing)

    # 1) baseline（pristine 候选，core 批次）
    print("\n=== 步骤 1/4：baseline 基线回执（pristine 候选 / core 批次） ===")
    base_dir = "receipts/baseline"
    p1 = drill.run_tool("signoff_run.py",
                        ["--material", material, "--candidate", candidate,
                         "--batch", "core", "--run-id", "baseline",
                         "--out", material / base_dir],
                        expect_rc=(0,), label="baseline")
    baseline = drill.load_json(Path(base_dir) / "receipt.json") if p1.returncode == 0 else None
    if baseline is not None:
        drill.check("baseline gate=pass", baseline["gate"]["status"] == "pass",
                    baseline["gate"])
        drill.check("baseline 21 个术语场景全部符合固定期望",
                    baseline["gate"]["counts"]["scenario_candidate_pass"] == 21
                    and baseline["gate"]["counts"]["scenarios"] == 21,
                    baseline["gate"]["counts"])
        drill.assert_matrix(baseline, EXPECTED_CORE_MATRIX, "baseline")
        drill.check("baseline 候选 lookup.py 即仓库原文件",
                    baseline["candidate"]["lookup_py_sha256"]
                    == __import__("hashlib").sha256(
                        (candidate / "lexmortise" / "lookup.py").read_bytes()).hexdigest())
        rr = baseline.get("runtime_repack") or {}
        drill.check("baseline 候选 repack 逐字节复现钉住的 repack-alt 且词义守基线",
                    rr.get("matches_pinned_repack_alt") is True
                    and rr.get("matches_approved_baseline_semantic") is True
                    and rr.get("byte_differs_from_anchor") is True, rr.get("error", rr))

    # 2) 注入故障副本并跑 mutation（同一资料包、同一 core 批次）
    print("\n=== 步骤 2/4：mutation 回退误报演练（故障候选 / 同一 core 批次） ===")
    stage = material / ".stage" / "faulty-candidate"
    drill.run_tool("inject_fault.py",
                   ["--candidate", candidate, "--stage", stage],
                   expect_rc=(0,), label="inject_fault")
    fault_meta = json.loads((stage / "FAULT.json").read_text("utf-8"))
    mut_dir = "receipts/mutation"
    p2 = drill.run_tool("signoff_run.py",
                         ["--material", material, "--candidate", stage,
                          "--batch", "core", "--run-id", "mutation",
                          "--out", material / mut_dir],
                         expect_rc=(3,), label="mutation")
    mutation = drill.load_json(Path(mut_dir) / "receipt.json") if (material / mut_dir / "receipt.json").exists() else None
    if mutation is not None:
        drill.check("mutation gate=fail 且退出码 3（检出偏差）",
                    mutation["gate"]["status"] == "fail"
                    and mutation["gate"]["exit_code"] == 3, mutation["gate"])
        drill.check("mutation 恰好 1 项候选偏差发现", len(mutation["findings"]) == 1,
                    [f["kind"] for f in mutation["findings"]])
        finding = mutation["findings"][0] if mutation["findings"] else {}
        req = pinned["mutation_drill"]["required_finding"]
        drill.check("发现指向受影响成员 fallback-source",
                    finding.get("member_id") == req["affected_member"],
                    finding.get("member_id"))
        drill.check("发现指向受影响术语 fallback.term",
                    finding.get("key") == req["affected_term"], finding.get("key"))
        drill.check("发现点名请求语言 zh",
                    finding.get("requested_language") == req["requested_language"])
        exp = finding.get("expected", {})
        drill.check("固定预期语言为源语言 en",
                    exp.get("hit_language") == req["expected_language"]
                    and exp.get("fallback") is req["expected_fallback"], exp)
        cand_act = finding.get("candidate_actual") or {}
        drill.check("故障候选确把回退误报为 zh 直接译文",
                    cand_act.get("language") == req["candidate_reported_language"]
                    and cand_act.get("fallback") is req["candidate_reported_fallback"],
                    cand_act)
        ora_act = finding.get("oracle_actual") or {}
        drill.check("独立裁决仍认定 en 源语言回退（字节事实未变）",
                    ora_act.get("language") == "en" and ora_act.get("fallback") is True,
                    ora_act)
        drill.check("受影响设备仅 repack-allowed",
                    finding.get("affected_device_profiles") == req["affected_devices"],
                    finding.get("affected_device_profiles"))
        inv = finding.get("invariant_unchanged", {})
        target_pin = pinned["members"]["fallback-source"]
        drill.check("字节身份保持不动",
                    inv.get("byte_sha256") == target_pin["byte_sha256"], inv)
        drill.check("词义身份保持不动",
                    inv.get("semantic_id") == target_pin["semantic_id"], inv)
        drill.check("显示文字逐字相同", inv.get("text_identical") is True, inv)
        drill.check("mutation 候选符合场景 20/21，独立裁决 21/21",
                    mutation["gate"]["counts"]["scenario_candidate_pass"] == 20
                    and mutation["gate"]["counts"]["scenario_oracle_pass"] == 21,
                    mutation["gate"]["counts"])
        # 其余场景全部仍正确（含同包其他术语与同批其他成员的回退场景）
        failing_sids = {(r["member_id"], r["scenario_id"])
                        for r in mutation["scenario_results"] if not r["candidate_matches_pin"]}
        drill.check("唯一失败场景即注入目标",
                    failing_sids == {("fallback-source", "fb-term-zh-source-fallback")},
                    failing_sids)
        for sid in ("core-power-wait-zh-source-fallback",
                    "core-shortcut-ja-source-fallback",
                    "fb-term-en-source-direct",
                    "core-shortcut-zh"):
            rows = [r for r in mutation["scenario_results"] if r["scenario_id"] == sid]
            drill.check(f"同批其他场景保持正确：{sid}（{len(rows)} 条）",
                        bool(rows) and all(r["candidate_matches_pin"] for r in rows))
        # 设备矩阵结论与 baseline 完全一致（独立策略不受候选缺陷影响）
        if baseline is not None:
            drill.check("mutation 设备矩阵与 baseline 逐单元一致（未受影响设备结论保留）",
                        drill.matrix(mutation) == drill.matrix(baseline))
            drill.assert_matrix(mutation, EXPECTED_CORE_MATRIX, "mutation")
            base_recv = [(m.get("accepted"), m.get("error", {}).get("code") if not m.get("accepted") else None)
                         for chunk in baseline["candidate_batch_receive"] for m in chunk["members"]]
            mut_recv = [(m.get("accepted"), m.get("error", {}).get("code") if not m.get("accepted") else None)
                        for chunk in mutation["candidate_batch_receive"] for m in chunk["members"]]
            drill.check("候选 receive 批收结论两跑一致 [T,T,T,T,F(seal),F(prefix)]",
                        base_recv == mut_recv == [
                            (True, None), (True, None), (True, None), (True, None),
                            (False, "seal_mismatch"), (False, "prefix_span")],
                        mut_recv)
        drill.check("回执记录了故障候选身份与注入元数据",
                    mutation["candidate"].get("fault_injection", {}).get("mutation_id")
                    == fault_meta["mutation_id"]
                    and mutation["candidate"]["lookup_py_sha256"]
                    == fault_meta["lookup_py_sha256_after"])
        rr_mut = mutation.get("runtime_repack") or {}
        drill.check("故障副本的 repack 链路仍逐字节复现 repack-alt（故障仅限 lookup 语言判定）",
                    rr_mut.get("matches_pinned_repack_alt") is True
                    and rr_mut.get("matches_approved_baseline_semantic") is True,
                    rr_mut.get("error", rr_mut))

    # 3) 朴素自证对照（故障候选）：应当“假全通过”
    print("\n=== 步骤 3/4：naive 自生成期望值对照（应暴露假全通过） ===")
    naive_path = Path(mut_dir) / "naive-self-receipt.json"
    p3 = drill.run_tool("naive_self_check.py",
                         ["--material", material, "--candidate", stage,
                          "--batch", "core", "--out", material / naive_path],
                         expect_rc=(0,), label="naive")
    if naive_path.is_file():
        naive = drill.load_json(naive_path)
        target_checks = [c for c in naive["checks"]
                          if c.get("scenario_id") == "fb-term-zh-source-fallback"
                          and c.get("member_id") == "fallback-source"]
        swallowed = target_checks and target_checks[0]["self_generated_expected"] == {
            "key": "fallback.term", "terminal": "fallback.term", "language": "zh",
            "text": "Calibrate before use.", "fallback": False}
        drill.check("naive 循环验证对故障副本仍 all_pass=true（复现假全通过）",
                    naive.get("all_pass") is True and swallowed,
                    f"all_pass={naive.get('all_pass')} target={target_checks[:1]}")

    # 4) 末轮：词义一致、字节不同的新重封件 rerun
    print("\n=== 步骤 4/4：alt-rerun 新重封件重跑（pristine / rerun 批次） ===")
    alt_dir = "receipts/alt-rerun"
    p4 = drill.run_tool("signoff_run.py",
                         ["--material", material, "--candidate", candidate,
                          "--batch", "rerun", "--run-id", "alt-rerun",
                          "--out", material / alt_dir],
                         expect_rc=(0,), label="alt-rerun")
    alt = drill.load_json(Path(alt_dir) / "receipt.json") if p4.returncode == 0 else None
    if alt is not None:
        drill.check("alt-rerun gate=pass", alt["gate"]["status"] == "pass", alt["gate"])
        drill.check("alt-rerun 28 个场景全部符合（core21 + repack-alt 7）",
                    alt["gate"]["counts"]["scenario_candidate_pass"] == 28
                    and alt["gate"]["counts"]["scenarios"] == 28, alt["gate"]["counts"])
        drill.check("alt-rerun 14 个设备单元全部符合固定期望",
                    alt["gate"]["counts"]["device_cells_match"] == 14
                    and alt["gate"]["counts"]["device_cells"] == 14, alt["gate"]["counts"])
        drill.assert_matrix(alt, EXPECTED_CORE_MATRIX, "alt-rerun-core")
        drill.assert_matrix(alt, EXPECTED_ALT_CELLS, "alt-rerun")
        alt_id = alt["identity"]["repack-alt"]
        anchor_hash = pinned["anchors"]["original_byte_sha256"]
        drill.check("repack-alt 自身字节钉一致且三方词义身份=认可基线",
                    alt_id["byte_pin_match"] and alt_id["semantic_triple_match"]
                    and alt_id["semantic_id"] == pinned["anchors"]["approved_baseline_semantic_id"],
                    alt_id)
        drill.check("repack-alt 字节不同于原件锚点（确为另一份重封结果）",
                    alt_id["wire_sha256"] != anchor_hash
                    and alt_id["wire_sha256"] == pinned["members"]["repack-alt"]["byte_sha256"],
                    {"alt": alt_id["wire_sha256"], "anchor": anchor_hash})
        alt_arch = alt["device_matrix"]["media-archive"]["cells"]["repack-alt"]
        alt_rep = alt["device_matrix"]["repack-allowed"]["cells"]["repack-alt"]
        drill.check("原件归档设备拒绝 repack-alt（byte_identity_mismatch）",
                    alt_arch["decision"] == "reject"
                    and alt_arch["reason_code"] == "byte_identity_mismatch", alt_arch)
        drill.check("转封设备按独立词义+显示证据签收 repack-alt",
                    alt_rep["decision"] == "accept"
                    and alt_rep["reason_code"] == "independent_semantic_and_display_verified"
                    and alt_rep["matches_pinned_expected"], alt_rep)
        rr_alt = alt.get("runtime_repack") or {}
        drill.check("alt-rerun 运行时 repack 与随包 repack-alt 字节一致",
                    rr_alt.get("matches_pinned_repack_alt") is True, rr_alt.get("error", rr_alt))

    # ---- 演练报告 -----------------------------------------------------------
    report = render_report(drill, pinned, baseline, mutation, naive if naive_path.is_file() else None,
                           alt, fault_meta if 'fault_meta' in locals() else None)
    report_path = material / "receipts" / "drill-report.md"
    report_path.write_text(report, encoding="utf-8")
    print(f"\n[report] {report_path}")

    failed = [c for c in drill.checks if not c["ok"]]
    print(f"\n演练断言 {len(drill.checks) - len(failed)}/{len(drill.checks)} 通过")
    if failed:
        print("未通过的断言：")
        for c in failed:
            print(f"  - {c['name']} :: {c['detail']}")
        return 1
    print("全部演练断言通过：两种设备的不同签收结论、回退误报检出与保留范围、"
          "末轮重封策略均按预期复现。")
    return 0


def render_report(drill, pinned, baseline, mutation, naive, alt, fault_meta):
    lines = []
    add = lines.append
    add("# 离线签收包 · 全流程演练报告")
    add("")
    add(f"- 生成时间（UTC）：{utc_now_iso()}")
    add(f"- 资料包：`{drill.material}`")
    add(f"- 待签收版本：`{drill.candidate}`")
    add("- 运行边界：`python3 -I` 仅标准库；离线；未启动 HTTP 服务；无第三方依赖。")
    add("")
    add("## 演练结论（任务验收口径）")
    add("")
    add("1. **基线（pristine）**：已认可新旧封装 `legacy`（v1 原件）与 `workshop`（v2 同义新封装）"
        "词义身份相同、字节身份不同；介质原件归档设备对 `legacy` 签收原件、对 `workshop` "
        "以 `byte_identity_mismatch` 拒绝；允许转封设备按独立词义与 7 组关键术语显示证据签收两件。")
    add("2. **回退误报复验（同一资料包、同一 core 批次、故障候选副本）**：独立固定期望值与独立裁决器"
        "精确检出唯一偏差——")
    if mutation and mutation.get("findings"):
        f = mutation["findings"][0]
        exp = f["expected"]; cand = f["candidate_actual"]
        add(f"   - 受影响设备：`{', '.join(f['affected_device_profiles'])}`"
            f"（{pinned['devices']['repack-allowed']['label_zh']}的语言/终点显示证据链）；"
            "`media-archive` 介质原件归档设备结论不受影响。")
        add(f"   - 受影响术语：`{f['member_id']}` / 键 `{f['key']}` / 请求语言 `{f['requested_language']}`。")
        add(f"   - 预期语言：**`{exp['hit_language']}`（源语言，fallback=true）**，"
            f"预期文字“{exp['text']}”、终点 `{exp['terminal']}`。")
        add(f"   - 故障候选误报为：语言 `{cand['language']}`、"
            f"fallback=`{str(cand['fallback']).lower()}`，文字仍为“{cand['text']}”；"
            "字节 SHA-256 与词义身份均未变。")
    add("   - 同批其余 20 个术语场景（含 workshop/legacy 自身的两处源语言回退与全部别名/直译场景）"
        "全部保持通过；设备矩阵与基线逐单元一致；`receive` 批收结论不变。")
    add("3. **循环验证对照**：`naive-self-receipt.json` 显示，若期望值由候选程序自生成，"
        "同一故障副本仍得到 `all_pass=true`——证明独立钉值与独立裁决器不可或缺。")
    add("4. **末轮新重封 `repack-alt`（v1/raw/width2 → v2/zlib/width8）**：词义身份仍等于认可基线、"
        "字节不同于原件锚点；原件归档设备拒绝（`byte_identity_mismatch`），"
        "允许转封设备依据独立词义身份与全部实际显示证据签收（accept）。")
    add("")
    add("## 断言明细")
    add("")
    add("| 结果 | 断言 | 细节 |")
    add("| --- | --- | --- |")
    for c in drill.checks:
        mark = "✅" if c["ok"] else "❌"
        # 通过行的关键事实已写在断言名中；细节列仅在失败时给出，避免大段 Python repr。
        detail = "" if c["ok"] else (c["detail"] or "").replace("|", "\\|").replace("\n", " ")[:300]
        add(f"| {mark} | {c['name']} | {detail} |")
    add("")
    add("## 回执产物")
    add("")
    add("- 基线回执：`receipts/baseline/receipt.md` / `receipt.json`")
    add("- 误报复验回执：`receipts/mutation/receipt.md` / `receipt.json`")
    add("- 假全通过对照：`receipts/mutation/naive-self-receipt.json`")
    add("- 末轮重封回执：`receipts/alt-rerun/receipt.md` / `receipt.json`")
    if fault_meta:
        add(f"- 故障注入元数据：`.stage/faulty-candidate/FAULT.json`（{fault_meta['mutation_id']}）")
    add("")
    add("## 两类设备最终矩阵（基线与末轮）")
    add("")
    add("| 成员 | media-archive | repack-allowed |")
    add("| --- | --- | --- |")
    if baseline:
        matrix = drill.matrix(baseline)
        for member in pinned["batches"]["core"]:
            a = matrix[member]["media-archive"]; r = matrix[member]["repack-allowed"]
            add(f"| `{member}` | {a[0]} `{a[1]}` | {r[0]} `{r[1]}` |")
    if alt:
        am = drill.matrix(alt)
        a = am["repack-alt"]["media-archive"]; r = am["repack-alt"]["repack-allowed"]
        add(f"| `repack-alt`（末轮新增） | {a[0]} `{a[1]}` | {r[0]} `{r[1]}` |")
    add("")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.exit(main())
