"""role.sh records the session beside every answer: the card a judge pass is named by."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "review" / "bin" / "role.sh"


def test_role_writes_a_session_card_beside_the_answer(tmp_path):
    prompt = tmp_path / "judge.prompt.md"
    prompt.write_text("Score the cells.\n")
    out = tmp_path / "judge.md"
    out.write_text("[]\n")  # the human agent's answer already exists, so the role completes

    rc = subprocess.run([str(ROLE), "human", "judge", str(tmp_path), str(prompt), str(out)],
                        capture_output=True, text=True).returncode

    assert rc == 0
    card = json.loads((tmp_path / "judge.md.card.json").read_text())
    assert card["agent"] == "human"
    assert card["role"] == "judge"
    assert card["model"] == "human"
    assert card["sampling"] == "provider default"
    assert card["started_at"] <= card["finished_at"]


def test_a_human_role_without_an_answer_asks_for_one_and_writes_no_card(tmp_path):
    prompt = tmp_path / "reviewer.prompt.md"
    prompt.write_text("Review.\n")
    out = tmp_path / "reviewer.md"

    proc = subprocess.run([str(ROLE), "human", "reviewer", str(tmp_path), str(prompt), str(out)],
                          capture_output=True, text=True)

    assert proc.returncode == 3
    assert "write your answer to" in proc.stdout
    assert not (tmp_path / "reviewer.md.card.json").exists()


def test_judge_match_compares_the_canonical_cards_not_the_actor_names():
    import importlib.util
    spec = importlib.util.spec_from_file_location("run_eval_driver2", ROOT / "scripts" / "run-eval.py")
    assert spec and spec.loader
    review = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(review)

    def summary(model, effort="high", brief="b1", actor="p1", aggregation="single-pass"):
        return {"recorded": True, "aggregation": aggregation, "canonical": [actor],
                "cards": [{"actor_id": actor, "model": model, "reasoning_effort": effort, "brief_sha256": brief}]}

    assert review.judge_match(summary("gpt-6-astra"), summary("gpt-6-astra", actor="other"))
    assert not review.judge_match(summary("gpt-6-astra"), summary("claude-opus-5-5"))
    assert not review.judge_match(summary("gpt-6-astra"), summary("gpt-6-astra", effort="medium"))
    assert not review.judge_match(summary("gpt-6-astra"), summary("gpt-6-astra", brief="b2"))
    assert not review.judge_match(summary("gpt-6-astra"), {"recorded": False, "cards": [], "canonical": []})
    blinded = summary("gpt-6-astra")
    blinded["cards"][0]["blinded"] = True
    unblinded = summary("gpt-6-astra")
    unblinded["cards"][0]["blinded"] = False
    assert not review.judge_match(blinded, unblinded)


def test_role_invokes_stub_claude_codex_and_gemini_with_matching_session_cards(tmp_path):
    import os

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for cli, version_out in (("claude", "claude-code 2.0"), ("codex", "codex-cli 0.160.1"), ("gemini", "gemini-cli 1.0")):
        stub = bin_dir / cli
        stub.write_text(
            "#!/usr/bin/env bash\n"
            f'if [ "${{1:-}}" = "--version" ]; then echo "{version_out}"; exit 0; fi\n'
            f'printf "%s\\n" "$@" > "{tmp_path}/{cli}.args"\n'
            "out_Next=0\n"
            'for arg in "$@"; do\n'
            '  if [ "$out_Next" = 1 ]; then echo "[]" > "$arg"; out_Next=0; fi\n'
            '  if [ "$arg" = "-o" ]; then out_Next=1; fi\n'
            "done\n"
            'echo "[]"\n'
        )
        stub.chmod(0o755)

    prompt = tmp_path / "judge.prompt.md"
    prompt.write_text("Score.\n")
    base_env = {k: v for k, v in os.environ.items() if k not in ("REVIEW_MODEL", "REVIEW_REASONING")}
    base_env["PATH"] = f"{bin_dir}:{os.environ.get('PATH', '')}"

    # 1. Claude explicit model & effort
    c_out = tmp_path / "claude.md"
    rc = subprocess.run([str(ROLE), "claude", "judge", str(tmp_path), str(prompt), str(c_out)],
                        env={**base_env, "REVIEW_MODEL": "claude-opus-5-5", "REVIEW_REASONING": "high"},
                        capture_output=True, text=True).returncode
    assert rc == 0
    c_args = (tmp_path / "claude.args").read_text().splitlines()
    c_card = json.loads((tmp_path / "claude.md.card.json").read_text())
    assert "--model" in c_args and c_args[c_args.index("--model") + 1] == c_card["model"] == "claude-opus-5-5"
    assert "--effort" in c_args and c_args[c_args.index("--effort") + 1] == c_card["reasoning_effort"] == "high"

    # 2. Codex default model & effort
    x_out = tmp_path / "codex.md"
    rc = subprocess.run([str(ROLE), "codex", "judge", str(tmp_path), str(prompt), str(x_out)],
                        env=base_env, capture_output=True, text=True).returncode
    assert rc == 0
    x_args = (tmp_path / "codex.args").read_text().splitlines()
    x_card = json.loads((tmp_path / "codex.md.card.json").read_text())
    assert "-m" in x_args and x_args[x_args.index("-m") + 1] == x_card["model"] == "gpt-6.1-sol"
    assert f'model_reasoning_effort="{x_card["reasoning_effort"]}"' in x_args
    assert x_card["reasoning_effort"] == "medium"

    # 3. Gemini default records unrecorded rather than Codex defaults
    g_out = tmp_path / "gemini.md"
    rc = subprocess.run([str(ROLE), "gemini", "judge", str(tmp_path), str(prompt), str(g_out)],
                        env=base_env, capture_output=True, text=True).returncode
    assert rc == 0
    g_card = json.loads((tmp_path / "gemini.md.card.json").read_text())
    assert g_card["agent"] == "gemini"
    assert g_card["model"] == "unrecorded"
    assert g_card["reasoning_effort"] == "unrecorded"
