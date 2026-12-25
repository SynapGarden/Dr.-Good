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

"""Stage D: local KERMT ADMET predictions when a GPU and checkpoint exist."""

from __future__ import annotations

import csv
import os
import shutil
import subprocess
import sys
from pathlib import Path

from drgood.envutil import repo_root
from drgood.io_util import write_json, write_text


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
    if (local / "code" / "main.py").is_file():
        return local / "code"
    if (local / "main.py").is_file():
        return local
    return None


def _gpu_available() -> bool:
    if shutil.which("nvidia-smi") is None:
        return False
    try:
        result = subprocess.run(
            ["nvidia-smi", "-L"],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return False
    return result.returncode == 0 and "GPU" in (result.stdout or "")


def run(run_dir: Path) -> dict[str, str | bool]:
    out_dir = run_dir / "stage_d"
    out_dir.mkdir(parents=True, exist_ok=True)
    smiles_path = run_dir / "stage_c" / "kermt_input_smiles.csv"
    reasons = []
    if not smiles_path.is_file():
        reasons.append("Stage C did not write kermt_input_smiles.csv")
    if not _gpu_available():
        reasons.append("no local NVIDIA GPU was detected")
    checkpoint = _checkpoint()
    if checkpoint is None:
        reasons.append("KERMT checkpoint not found; set KERMT_CHECKPOINT or place models/model.pt")
    kermt_home = _kermt_home()
    if kermt_home is None:
        reasons.append("KERMT code not found; set KERMT_HOME to a clone of NVIDIA-BioNeMo/KERMT")

    if reasons:
        status = {"stage": "D", "ran": False, "reason": "; ".join(reasons)}
        write_json(out_dir / "status.json", status)
        write_text(
            out_dir / "summary.md",
            "# Stage D\n\nStage D did not run. " + status["reason"] + ".\n"
            "No ADMET numbers were estimated or substituted.\n",
        )
        return status

    output = out_dir / "predictions.csv"
    predict_csv = out_dir / "kermt_smiles.csv"
    rows = []
    with smiles_path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            smiles = (row.get("smiles") or "").strip()
            if smiles:
                rows.append({"smiles": smiles})
    with predict_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["smiles"])
        writer.writeheader()
        writer.writerows(rows)
    command = [
        sys.executable,
        str(kermt_home / "main.py"),
        "predict",
        "--data_path",
        str(predict_csv),
        "--checkpoint_path",
        str(checkpoint),
        "--no_features_scaling",
        "--use_cuikmolmaker_featurization",
        "--features_generator",
        "rdkit_2d_normalized_cuik_molmaker",
        "--output_path",
        str(output),
    ]
    completed = subprocess.run(command, check=False, capture_output=True, text=True)
    if completed.returncode != 0 or not output.is_file():
        status = {
            "stage": "D",
            "ran": False,
            "reason": "KERMT prediction failed",
            "stderr": (completed.stderr or "")[-2000:],
        }
        write_json(out_dir / "status.json", status)
        write_text(out_dir / "summary.md", "# Stage D\n\nStage D failed. No ADMET numbers were substituted.\n")
        return status

    status = {"stage": "D", "ran": True, "predictions": str(output)}
    write_json(out_dir / "status.json", status)
    write_text(out_dir / "summary.md", "# Stage D\n\nKERMT predictions were written to predictions.csv.\n")
    return status
