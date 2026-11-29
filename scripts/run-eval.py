#!/usr/bin/env python3
"""Workspace wrapper for running clinical AI evaluations, gates, and blind judging.

Evaluation and blind-session judging live in targets/validation-harness
(harness-cli validate run / judge / report). This script coordinates OpenMRS
settings/module swaps when running against the local Docker stack and delegates
judging and v2 JSON packet generation to the validation harness.
Publishing is handled explicitly via scripts/publish-report.py.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

UMBRELLA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(UMBRELLA / "review" / "lib"))
from reviewkit.git import git  # noqa: E402
from reviewkit.probes import work_dir  # noqa: E402

HARNESS = UMBRELLA / "targets" / "validation-harness"
DATA = HARNESS / "datasets" / "validation"
LLM_SETTINGS = (
    "chartsearchai.llm.engine",
    "chartsearchai.llm.remote.endpointUrl",
    "chartsearchai.llm.remote.modelName",
)
HUB_TAP = f"http://host.docker.internal:{os.environ.get('HUB_TAP_PORT', '8079')}"

def harness(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["uv", "--directory", str(HARNESS), "run", "harness-cli", *args],
        capture_output=True,
        text=True,
    )


def openmrs(shell: str) -> str:
    return subprocess.run(
        ["bash", "-c", f". scripts/openmrs-settings-lib.sh; {shell}"],
        cwd=UMBRELLA,
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def rest_get(path: str) -> dict:
    return json.loads(
        openmrs(
            'openmrs_curl -fsS -u "$OPENMRS_SETTINGS_USER:$OPENMRS_SETTINGS_PASS" '
            f'"$OPENMRS_SETTINGS_BASE_URL/ws/rest/v1/{path}"'
        )
    )


@contextmanager
def run_environment(data_root: Path, set_id: str, record: Path):
    cset = json.loads((data_root / "comparison_sets" / f"{set_id}.json").read_text())
    backends = json.loads((data_root / "backends.json").read_text())
    if not any(backends[b].get("kind") == "provider_arm" for b in cset["backend_ids"]):
        yield {}
        return
    found = {
        r["property"]: r["value"]
        for r in rest_get("systemsetting?q=chartsearchai.llm&v=full")["results"]
        if r["property"] in LLM_SETTINGS
    }
    record.write_text(json.dumps(found, indent=1))
    subprocess.run([str(UMBRELLA / "scripts/parity-engine-up.sh")], check=True, cwd=UMBRELLA)
    try:
        yield {"MED_AGENT_LLM_BASE_URL": HUB_TAP}
    finally:
        for name in LLM_SETTINGS:
            if name in found:
                openmrs(f"set_openmrs_property {json.dumps(name)} {json.dumps(found[name] or '')}")
            else:
                openmrs(
                    'openmrs_curl -fsS -o /dev/null -X DELETE -u "$OPENMRS_SETTINGS_USER:'
                    '$OPENMRS_SETTINGS_PASS" "$OPENMRS_SETTINGS_BASE_URL/ws/rest/v1/'
                    f'systemsetting/{name}?purge=true"'
                )
        subprocess.run(
            ["make", "-C", str(UMBRELLA), "med-agent-hub-up"],
            check=True,
            env={k: v for k, v in os.environ.items() if k != "MED_AGENT_LLM_BASE_URL"},
        )


def run_set(
    make_target: str,
    comparison_set: str,
    out: Path,
    env: dict | None = None,
    data_root: Path | None = None,
    resume: str | None = None,
) -> Path:
    cmd = ["make", "-C", str(UMBRELLA), make_target, f"SET={comparison_set}"]
    if data_root:
        cmd.append(f"VALIDATE_DATA_ROOT={data_root}")
    if resume:
        cmd.append(f"RESUME={Path(resume).resolve()}")
    proc = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, **(env or {})})
    out.write_text(proc.stdout + proc.stderr)
    m = re.search(r"results -> (\S+)/results\.jsonl", proc.stdout)
    if proc.returncode or not m:
        raise SystemExit(f"{make_target} {comparison_set} failed; see {out}")
    run_dir = Path(m.group(1))
    return run_dir if run_dir.is_absolute() else HARNESS / run_dir


GATE_KEYS = (
    "set",
    "gold",
    "metric",
    "direction",
    "baseline_run",
    "baseline",
    "threshold",
    "date",
    "signed_off",
)


def read_gate(name: str) -> dict:
    path = UMBRELLA / "review" / "gates" / f"{name}.md"
    if not path.is_file():
        raise SystemExit(f"no gate {path}")
    rel = str(path.relative_to(UMBRELLA))
    if (
        not git(UMBRELLA, "log", "-1", "--format=%H", "--", rel, check=False).strip()
        or git(UMBRELLA, "status", "--porcelain", "--", rel).strip()
    ):
        raise SystemExit(f"{rel} must be committed, unchanged, before the gate runs")
    gate = {}
    for line in path.read_text().splitlines():
        m = re.match(r"^([a-z_]+):\s*(.+?)\s*$", line)
        if m:
            gate[m.group(1)] = m.group(2)
    missing = [k for k in GATE_KEYS if k not in gate]
    if missing:
        raise SystemExit(f"{rel} lacks {', '.join(missing)}")
    if gate["direction"] not in ("higher", "lower"):
        raise SystemExit(f"{rel}: direction must be higher or lower")
    gate["committed"] = git(UMBRELLA, "log", "-1", "--format=%h %cI", "--", rel).strip()
    return gate


def gate_passes(gate: dict, value: float | None) -> bool:
    if value is None:
        return False
    threshold = float(gate["threshold"])
    return value >= threshold if gate["direction"] == "higher" else value <= threshold


def advertised_profiles() -> dict[str, str]:
    data = rest_get("chartsearchai/models").get("data", [])
    return {m["id"]: str(m.get("label") or m["id"]) for m in data if m.get("available")}


def profile_arms(offered: dict[str, str], wanted: list[str]) -> dict[str, dict]:
    return {
        f"hub-profile-{profile}": {
            "label": offered.get(profile) or profile,
            "kind": "provider_arm",
            "provider": "hub",
            "endpointUrl": "http://med-agent-hub:8080/v1/chat/completions",
            "modelName": profile,
        }
        for profile in wanted
    }


def _resolve_data_root(raw: Path | str | None) -> Path:
    if not raw:
        return DATA
    p = Path(raw)
    if p.is_absolute():
        return p.resolve()
    if p.exists():
        return p.resolve()
    return (UMBRELLA / p).resolve()


def run_judge(args, run_dir: Path, work: Path | None = None, *, adding: bool = False) -> int:
    command = [
        "validate", "judge", "--run-dir", str(run_dir),
        "--agent", args.agent, "--judge-passes", str(args.judge_passes),
    ]
    if work is not None:
        command.extend(["--work-dir", str(work)])
    if args.blind:
        command.append("--blind")
    if adding:
        command.append("--add")
    for judge in args.judges or []:
        command.extend(["--judge", judge])
    proc = harness(*command)
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)
    return proc.returncode


def judge_match(a: dict, b: dict) -> bool:
    def key(summary: dict) -> tuple:
        cards = [c for c in summary.get("cards", []) if c.get("actor_id") in summary.get("canonical", [])]
        return (
            summary.get("aggregation") or "",
            len(cards),
            tuple(
                sorted(
                    (
                        str(c.get("model")),
                        str(c.get("reasoning_effort")),
                        str(c.get("brief_sha256")),
                        bool(c.get("blinded")),
                        int(c.get("sessions") or 1),
                    )
                    for c in cards
                )
            ),
        )

    return bool(a.get("recorded")) and bool(b.get("recorded")) and key(a) == key(b)


def judging(run_dir: Path) -> dict:
    out = subprocess.run(
        [
            "uv",
            "--directory",
            str(HARNESS),
            "run",
            "python",
            "-c",
            "import json, sys\nfrom harness.validate.judging import judge_summary\n"
            "print(json.dumps(judge_summary(sys.argv[1])))",
            str(run_dir),
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return json.loads(out)


def arm_means(run_dir: Path) -> dict[str, dict]:
    judged = [json.loads(l) for l in (run_dir / "judge.jsonl").read_text().splitlines() if l.strip()]
    out = {}
    for arm in sorted({r["backend_id"] for r in judged}):
        rs = [r for r in judged if r["backend_id"] == arm]
        mean = lambda k: round(sum(r[k] for r in rs) / len(rs), 2)
        out[arm] = {
            "cells": len(rs),
            "accuracy": mean("accuracy"),
            "completeness": mean("completeness"),
            "relevance": mean("relevance"),
            "harm": sum(r["harm"] for r in rs),
        }
    return out


def arm_table(run_dir: Path) -> list[str]:
    lines = [
        "| Arm | Cells | Accuracy | Completeness | Relevance | Harm |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for arm, m in arm_means(run_dir).items():
        lines.append(
            f"| {arm} | {m['cells']} | {m['accuracy']} | {m['completeness']} | "
            f"{m['relevance']} | {m['harm']} |"
        )
    return lines


def baseline_note(run_dir: Path, base: Path) -> str:
    mine, theirs = judging(run_dir), judging(base)
    if judge_match(mine, theirs):
        return "Like for like: the baseline was judged the same way."
    return (
        f"Not like for like: the baseline reads \"{theirs['sentence']}\" while this run reads "
        f"\"{mine['sentence']}\"."
    )


def run_full(args) -> int:
    """Run a comparison set matrix, judge it, and emit v2 JSON report packets."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out_dir = work_dir() / f"full-{stamp}"
    out_dir.mkdir(parents=True, exist_ok=True)
    explicit_data_root = getattr(args, "data_root", None)
    source = _resolve_data_root(getattr(args, "data_root", None) or DATA)
    data_root = source
    if getattr(args, "profiles", None):
        wanted = [p.strip() for p in args.profiles.split(",") if p.strip()]
        offered = advertised_profiles()
        missing = [p for p in wanted if p not in offered]
        if missing:
            raise SystemExit(
                f"not advertised by the Hub now: {', '.join(missing)} "
                f"(advertised: {', '.join(sorted(offered))})"
            )
        data_root = out_dir / "data"
        shutil.copytree(source, data_root)
        backends = json.loads((data_root / "backends.json").read_text())
        cset_path = data_root / "comparison_sets" / f"{args.set}.json"
        cset = json.loads(cset_path.read_text())
        for arm, backend in profile_arms(offered, wanted).items():
            backends[arm] = backend
            cset["backend_ids"].append(arm)
        (data_root / "backends.json").write_text(json.dumps(backends, indent=1))
        cset_path.write_text(json.dumps(cset, indent=1))
    with run_environment(data_root, args.set, out_dir / "settings-as-found.json") as env:
        run_dir = run_set(
            "validate-run",
            args.set,
            out_dir / "run.log",
            env,
            data_root if (explicit_data_root is not None or data_root != DATA) else None,
            getattr(args, "resume", None),
        )
    status = run_judge(args, run_dir, out_dir)
    if status:
        return status
    lines = [
        f"# Evaluation {args.set} ({stamp})",
        "",
        f"Run: {run_dir}",
        f"Report packet: {run_dir / 'report-data.json'}",
        f"Local preview: python3 scripts/preview-report.py {run_dir}",
        f"Stage report:  python3 scripts/publish-report.py stage {run_dir} --slug <slug>",
        "",
        judging(run_dir)["sentence"],
        "",
    ] + arm_table(run_dir)
    if getattr(args, "baseline", None):
        base = HARNESS / "artifacts/validate" / args.baseline
        lines += [
            "",
            f"Compared with run {args.baseline}: {base}",
            baseline_note(run_dir, base),
        ]
    (out_dir / "summary.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


def rejudge(args) -> int:
    adding = bool(getattr(args, "add_judges", None))
    run_dir = Path(args.add_judges if adding else args.rejudge).resolve()
    return run_judge(args, run_dir, adding=adding)


def main() -> int:
    ap = argparse.ArgumentParser(description="Run clinical AI evaluation sets and multi-judge sessions.")
    ap.add_argument("--full", action="store_true", help="Run full evaluation matrix and judge passes")
    ap.add_argument("--set", default="full-default", help="Comparison set ID")
    ap.add_argument("--data-root", type=Path, help="Optional custom validation dataset root")
    ap.add_argument("--profiles", help="Comma-separated extra Hub profiles to evaluate")
    ap.add_argument("--baseline", help="Earlier run ID for baseline comparison")
    ap.add_argument("--agent", default="claude", choices=("claude", "codex", "gemini", "human"))
    ap.add_argument("--judge-passes", type=int, default=1)
    ap.add_argument("--judge", dest="judges", action="append", metavar="AGENT:MODEL:EFFORT[:PASSES]")
    ap.add_argument("--blind", action="store_true", help="Blind and isolate scenario bundles per session")
    ap.add_argument("--rejudge", metavar="RUN_DIR", help="Re-judge an existing run directory")
    ap.add_argument("--add-judges", metavar="RUN_DIR", help="Add judge passes to an existing run directory")
    ap.add_argument("--resume", metavar="RUN_DIR", help="Resume an interrupted or expanded run")
    args = ap.parse_args()
    if args.rejudge or args.add_judges:
        return rejudge(args)
    if args.full:
        return run_full(args)
    ap.error("Specify --full, --rejudge <run_dir>, or --add-judges <run_dir>")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
