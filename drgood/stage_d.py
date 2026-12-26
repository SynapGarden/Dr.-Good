# Copyright 2026 SynapGarden
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Stage D: KERMT ADMET predictions on the Space GPU when weights and code exist."""

from __future__ import annotations

import csv
import os
import shutil
from pathlib import Path

from drgood.envutil import repo_root
from drgood.io_util import read_csv, read_json, write_csv, write_json, write_text
from drgood.kermt_infer import run_predict


def _checkpoint() -> Path | None:
    env_path = os.environ.get("KERMT_CHECKPOINT", "").strip()
    candidates = []
    if env_path:
        candidates.append(Path(env_path).expanduser())
    candidates.extend(
        [
            repo_root() / "models" / "model.pt",
            repo_root() / "model.pt",
        ]
    )
    for path in candidates:
        if path.is_file():
            return path
        if path.is_dir():
            nested = path / "model.pt"
            if nested.is_file():
                return nested
    return None


def _kermt_home() -> Path | None:
    env_path = os.environ.get("KERMT_HOME", "").strip()
    if env_path and (Path(env_path) / "main.py").is_file():
        return Path(env_path)
    local = repo_root() / "third_party" / "kermt"
    if (local / "task" / "predict.py").is_file():
        return local
    if (local / "code" / "main.py").is_file():
        return local / "code"
    if (local / "main.py").is_file():
        return local
    return None


def _gpu_available() -> bool:
    try:
        import torch
    except Exception:
        return False
    return bool(torch.cuda.is_available())


def assets_ready() -> bool:
    return _checkpoint() is not None and _kermt_home() is not None


def _stage_c_rows(run_dir: Path) -> list[dict[str, str]]:
    path = run_dir / "stage_c" / "kermt_input_smiles.csv"
    if not path.is_file():
        return []
    rows = []
    for row in read_csv(path):
        smiles = (row.get("smiles") or "").strip()
        if smiles:
            rows.append(
                {
                    "name": (row.get("name") or "").strip() or "unnamed",
                    "role": (row.get("role") or "drug").strip() or "drug",
                    "smiles": smiles,
                    "target": (row.get("target") or "").strip(),
                }
            )
    return rows


def _stage_b_rows(run_dir: Path) -> list[dict[str, str]]:
    path = run_dir / "stage_b" / "targets.json"
    if not path.is_file():
        return []
    rows = []
    seen: set[str] = set()
    for row in read_json(path):
        smiles = str(row.get("smiles") or "").strip()
        if not smiles or row.get("out_of_scope"):
            continue
        if smiles in seen:
            continue
        seen.add(smiles)
        rows.append(
            {
                "name": str(row.get("drug") or "unnamed"),
                "role": "drug",
                "smiles": smiles,
                "target": str(row.get("target") or ""),
            }
        )
    return rows


def _input_rows(run_dir: Path) -> tuple[list[dict[str, str]], str]:
    stage_c_rows = _stage_c_rows(run_dir)
    if stage_c_rows:
        return stage_c_rows, "Stage C"
    stage_b_rows = _stage_b_rows(run_dir)
    if stage_b_rows:
        return stage_b_rows, "Stage B"
    return [], ""


def _merge_predictions(input_rows: list[dict[str, str]], raw_path: Path, output_path: Path) -> None:
    raw_rows = read_csv(raw_path)
    by_smiles = {}
    for row in raw_rows:
        smiles = (row.get("smiles") or row.get("") or "").strip()
        if not smiles and row:
            smiles = next(iter(row.values()), "")
        by_smiles[smiles] = row
    merged = []
    pred_cols = [col for col in (raw_rows[0].keys() if raw_rows else []) if col not in {"", "smiles"}]
    for item in input_rows:
        pred = by_smiles.get(item["smiles"], {})
        merged_row = {
            "name": item["name"],
            "role": item["role"],
            "target": item["target"],
            "smiles": item["smiles"],
        }
        for col in pred_cols:
            merged_row[col] = pred.get(col, "")
        merged.append(merged_row)
    write_csv(output_path, merged)


def run(run_dir: Path) -> dict[str, str | bool]:
    out_dir = run_dir / "stage_d"
    out_dir.mkdir(parents=True, exist_ok=True)
    input_rows, source = _input_rows(run_dir)
    reasons = []
    if not input_rows:
        reasons.append("no small-molecule SMILES were available from Stage B or Stage C")
    if not _gpu_available():
        reasons.append("no NVIDIA GPU was available for KERMT")
    checkpoint = _checkpoint()
    if checkpoint is None:
        reasons.append("KERMT checkpoint not found; set KERMT_CHECKPOINT or place models/model.pt")
    kermt_home = _kermt_home()
    if kermt_home is None:
        reasons.append("KERMT code not found; set KERMT_HOME or vendor third_party/kermt")

    if reasons:
        status = {"stage": "D", "ran": False, "reason": "; ".join(reasons)}
        write_json(out_dir / "status.json", status)
        write_text(
            out_dir / "summary.md",
            "# Stage D\n\nStage D did not run. "
            + "; ".join(reasons)
            + ". No ADMET numbers were estimated or substituted.\n",
        )
        return status

    raw_output = out_dir / "predictions_raw.csv"
    output = out_dir / "predictions.csv"
    predict_csv = out_dir / "kermt_smiles.csv"
    ckpt_dir = out_dir / "checkpoint"
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    staged_ckpt = ckpt_dir / "model.pt"
    if checkpoint.resolve() != staged_ckpt.resolve():
        shutil.copy2(checkpoint, staged_ckpt)
    with predict_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["smiles"])
        writer.writeheader()
        writer.writerows({"smiles": row["smiles"]} for row in input_rows)
    write_csv(out_dir / "kermt_input_smiles.csv", input_rows, fieldnames=["name", "role", "smiles", "target"])
    try:
        run_predict(kermt_home, staged_ckpt, predict_csv, raw_output)
    except Exception as exc:
        status = {
            "stage": "D",
            "ran": False,
            "reason": f"KERMT prediction failed: {exc}",
        }
        write_json(out_dir / "status.json", status)
        write_text(out_dir / "summary.md", "# Stage D\n\nStage D failed. No ADMET numbers were substituted.\n")
        return status
    if not raw_output.is_file():
        status = {"stage": "D", "ran": False, "reason": "KERMT prediction failed"}
        write_json(out_dir / "status.json", status)
        write_text(out_dir / "summary.md", "# Stage D\n\nStage D failed. No ADMET numbers were substituted.\n")
        return status

    _merge_predictions(input_rows, raw_output, output)
    status = {
        "stage": "D",
        "ran": True,
        "predictions": str(output),
        "source": source,
        "molecules": len(input_rows),
    }
    write_json(out_dir / "status.json", status)
    write_text(
        out_dir / "summary.md",
        f"# Stage D\n\nKERMT predictions were written for {len(input_rows)} molecule(s) from {source}.\n",
    )
    return status
