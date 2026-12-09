#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""naive_self_check.py — 反面演练：期望值由待签收程序自己生成时的“假全通过”。

它故意不使用 lxm_oracle，也不读取 pinned.json 里的 expected；只从
pinned.json 取“去哪里查哪个键/语言”的坐标，然后：

1. 第一次调用候选程序 lookup，把其输出当作“期望值”；
2. 第二次调用同一候选程序做“复验”，与自造期望值比较；
3. 对身份与拒绝码做同样的自证。

当候选程序存在语言回退误判时，本脚本仍会输出 all_pass=true —— 这正是
任务描述中“期望值也由本次待签收程序生成，回执看起来全部通过”的失效模式。
真正的验收以 signoff_run.py + pinned.json + lxm_oracle 为准。

用法：
    python3 -I tools/naive_self_check.py --material <pack> --candidate <faulty-root> \
        --out receipts/mutation/naive-self-receipt.json
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import signoff_run as sr  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="自造期望值的朴素核对（反面演示）")
    parser.add_argument("--material", default=str(HERE.parent))
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--batch", default="core")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    material = Path(args.material).resolve()
    pinned = json.loads((material / "expectations" / "pinned.json").read_text("utf-8"))
    batch_ids = pinned["batches"][args.batch]
    cand = sr.load_candidate(args.candidate)

    checks = []
    identity_checks = []
    all_pass = True

    for member_id in batch_ids:
        pin = pinned["members"][member_id]
        wire = (material / pin["file"]).read_bytes()

        # 身份自证：候选 decode + describe，再 decode 一次比较 wire/semantic id。
        try:
            bundle_a = cand["decode"](wire)
            desc_a = cand["describe"](bundle_a)
            bundle_b = cand["decode"](wire)
            identity_ok = (bundle_a.wire_id == bundle_b.wire_id
                           and bundle_a.semantic_id == bundle_b.semantic_id
                           and desc_a["wire_id"] == bundle_a.wire_id)
            identity_checks.append({"member_id": member_id, "kind": "identity_self",
                                    "accepted": True, "self_wire_id": bundle_a.wire_id,
                                    "self_semantic_id": bundle_a.semantic_id,
                                    "pass": identity_ok})
            if not identity_ok:
                all_pass = False
            lookup_bundle = bundle_a
            candidate_error = None
        except cand["Rejected"] as error:
            candidate_error = error.public()
            identity_checks.append({"member_id": member_id, "kind": "structure_self",
                                    "accepted": False, "self_error": candidate_error,
                                    "pass": True})
            lookup_bundle = None

        # 错误样件：把候选自己的错误码当作期望，再解析一次确认。
        if not pin.get("structure_valid", True):
            try:
                cand["decode"](wire)
                re_error = None
            except cand["Rejected"] as error:
                re_error = error.public()
            ok = re_error == candidate_error == pin.get("expected_error") or \
                re_error == candidate_error  # 朴素流程连钉值都不看
            checks.append({"member_id": member_id, "scenario_id": "(structure)",
                           "self_expected_error": candidate_error,
                           "recheck_error": re_error, "pass": bool(ok)})
            if not ok:
                all_pass = False
            continue

        for scenario in pin.get("scenarios", []):
            key, lang, sid = scenario["key"], scenario["language"], scenario["id"]
            first = sr.candidate_lookup(cand, lookup_bundle, key, lang)
            second = sr.candidate_lookup(cand, lookup_bundle, key, lang)
            self_expected = first["hit"]
            observed = second["hit"]
            ok = (first["ok"] and second["ok"]
                  and json.dumps(self_expected, sort_keys=True, ensure_ascii=False)
                  == json.dumps(observed, sort_keys=True, ensure_ascii=False))
            checks.append({
                "member_id": member_id, "scenario_id": sid, "key": key,
                "language": lang,
                "self_generated_expected": self_expected,
                "candidate_recheck": observed,
                "pass": ok,
            })
            if not ok:
                all_pass = False

    receipt = {
        "receipt_format": "lexmortise-offline-signoff/naive-self-receipt-1",
        "warning": ("本回执的期望值由待签收程序自身输出生成，属于被本签收包明确禁止的"
                    "循环验证；即使候选存在语言回退误判也会全部通过。请以 "
                    "signoff_run.py 生成的 pinned 回执为准。"),
        "candidate": cand["info"],
        "batch": args.batch,
        "all_pass": all_pass,
        "check_count": len(checks),
        "failed_checks": sum(1 for c in checks if not c["pass"]),
        "identity_checks": identity_checks,
        "checks": checks,
    }
    out = Path(args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[naive] all_pass={all_pass} checks={len(checks)} failed={receipt['failed_checks']}")
    print(f"[naive] -> {out}")
    return 0 if all_pass else 1


if __name__ == "__main__":
    sys.exit(main())
