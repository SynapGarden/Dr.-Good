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

"""Stage C: NVIDIA NIM molecule generation, docking, and binding scores."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from drgood.guardrails import ProviderBlocked
from drgood.http import request, session
from drgood.io_util import read_json, write_csv, write_json, write_text

MOLMIM_URL = "https://health.api.nvidia.com/v1/biology/nvidia/molmim/generate"
DIFFDOCK_URLS = (
    "https://health.api.nvidia.com/v1/molecular-docking/diffdock/generate",
    "https://health.api.nvidia.com/v1/biology/mit/diffdock",
)
BOLTZ_URL = "https://health.api.nvidia.com/v1/biology/mit/boltz2/predict"
STATUS_URL = "https://health.api.nvidia.com/v1/status/{task_id}"
NVIDIA_RETRIES = 1
POLL_ATTEMPTS = 36
POLL_SECONDS = 5
STAGE_C_BUDGET_SECONDS = 12 * 60


def _headers(key: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def _safe_text(text: object, key: str) -> str:
    cleaned = str(text)
    if key:
        cleaned = cleaned.replace(key, "[hidden]")
    return cleaned


def _atom_pdb(path: Path) -> str:
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("ATOM")]
    return "\n".join(lines)


def _parse_molmim(payload: Any) -> list[str]:
    molecules = payload.get("molecules") if isinstance(payload, dict) else None
    if isinstance(molecules, str):
        molecules = json.loads(molecules)
    smiles = []
    for item in molecules or []:
        sample = item.get("sample") if isinstance(item, dict) else None
        if sample:
            smiles.append(sample)
    return smiles


def _notify(progress: Callable[[str], None] | None, message: str) -> None:
    if progress:
        progress(message)


def _check_budget(deadline: float) -> None:
    if time.monotonic() > deadline:
        raise TimeoutError("Stage C reached the 12-minute public-demo budget")


def _poll_if_needed(sess, response, key: str) -> Any:
    if response.status_code == 200:
        return response.json()
    task_id = response.headers.get("nvcf-reqid") or response.headers.get("NVCF-REQID")
    if response.status_code == 202 and task_id:
        for _ in range(POLL_ATTEMPTS):
            time.sleep(POLL_SECONDS)
            poll = request(
                sess,
                "GET",
                STATUS_URL.format(task_id=task_id),
                headers=_headers(key),
                timeout=30,
                retries=NVIDIA_RETRIES,
            )
            if poll.status_code == 200:
                return poll.json()
            if poll.status_code not in {202, 404}:
                poll.raise_for_status()
        raise TimeoutError(f"NVIDIA NIM task {task_id} did not finish")
    response.raise_for_status()
    return response.json()


def generate_analogs(sess, key: str, smiles: str, n: int = 2) -> list[str]:
    response = request(
        sess,
        "POST",
        MOLMIM_URL,
        headers=_headers(key),
        json={
            "algorithm": "CMA-ES",
            "smi": smiles,
            "num_molecules": n,
            "property_name": "QED",
            "min_similarity": 0.9,
            "particles": 30,
            "iterations": 20,
        },
        timeout=120,
        retries=NVIDIA_RETRIES,
    )
    payload = _poll_if_needed(sess, response, key)
    return _parse_molmim(payload)


def dock(sess, key: str, protein: str, smiles: str) -> dict[str, Any]:
    payload_body = {
        "protein": protein,
        "ligand": smiles,
        "ligand_file_type": "txt",
        "num_poses": 10,
        "time_divisions": 20,
        "steps": 18,
        "save_trajectory": False,
    }
    last_error: Exception | None = None
    payload: dict[str, Any] = {}
    for url in DIFFDOCK_URLS:
        try:
            response = request(
                sess,
                "POST",
                url,
                headers=_headers(key),
                json=payload_body,
                timeout=180,
                retries=NVIDIA_RETRIES,
            )
            if response.status_code == 404:
                continue
            payload = _poll_if_needed(sess, response, key)
            last_error = None
            break
        except ProviderBlocked:
            raise
        except Exception as exc:
            last_error = exc
    if last_error and not payload:
        raise last_error
    confidences = payload.get("position_confidence") or payload.get("pose_confidence") or []
    return {
        "status": payload.get("status") or ("success" if confidences else "failed"),
        "details": payload.get("details") or "",
        "diffdock_confidence": confidences[0] if confidences else None,
    }


def boltz_score(sess, key: str, sequence: str, smiles: str) -> dict[str, Any]:
    response = request(
        sess,
        "POST",
        BOLTZ_URL,
        headers={**_headers(key), "NVCF-POLL-SECONDS": "180"},
        json={
            "polymers": [{"id": "A", "molecule_type": "protein", "sequence": sequence}],
            "ligands": [{"id": "L1", "smiles": smiles, "predict_affinity": True}],
            "recycling_steps": 1,
            "sampling_steps": 50,
            "diffusion_samples": 1,
        },
        timeout=240,
        retries=NVIDIA_RETRIES,
    )
    payload = _poll_if_needed(sess, response, key)
    affinities = payload.get("affinities") or {}
    ligand = affinities.get("L1") or affinities
    pred = ligand.get("affinity_pred_value")
    prob = ligand.get("affinity_probability_binary") or ligand.get("binding_probability")
    if isinstance(pred, list):
        pred = pred[0] if pred else None
    if isinstance(prob, list):
        prob = prob[0] if prob else None
    return {"affinity_pred_value": pred, "binding_probability": prob}


def run(
    run_dir: Path,
    api_key: str | None = None,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    key = (api_key or "").strip()
    targets = read_json(run_dir / "stage_b" / "targets.json")
    eligible = [row for row in targets if row.get("eligible_for_stage_c")]
    out_dir = run_dir / "stage_c"
    out_dir.mkdir(parents=True, exist_ok=True)
    if not key:
        status = {
            "stage": "C",
            "ran": False,
            "reason": "NVIDIA_API_KEY is missing. Stage C needs an NVIDIA NIM API key from https://build.nvidia.com/.",
            "eligible_drugs": len(eligible),
        }
        write_json(out_dir / "status.json", status)
        write_text(out_dir / "summary.md", "# Stage C\n\nStage C did not run. An NVIDIA NIM API key is required.\n")
        return status
    if not eligible:
        status = {
            "stage": "C",
            "ran": False,
            "reason": (
                "Stage C scores small molecules given as SMILES. "
                "Vaccines, antibodies, and other large molecules stay outside that path. "
                "Stage B found no drug with a small-molecule structure, a named protein target, and an experimental structure."
            ),
            "eligible_drugs": 0,
        }
        write_json(out_dir / "status.json", status)
        write_text(out_dir / "summary.md", "# Stage C\n\nStage C did not run. No eligible drugs were found.\n")
        return status

    sess = session()
    try:
        return _run_eligible(run_dir, sess, key, eligible, out_dir, progress)
    except ProviderBlocked as exc:
        reason = _safe_text(exc, key)
        status = {
            "stage": "C",
            "ran": False,
            "blocked": True,
            "reason": reason,
            "eligible_drugs": len(eligible),
        }
        write_json(out_dir / "status.json", status)
        write_text(
            out_dir / "summary.md",
            "# Stage C\n\nStage C was blocked. "
            + reason
            + "\nNo substitute scores were generated.\n",
        )
        return status
    except Exception as exc:
        reason = _safe_text(exc, key)
        status = {
            "stage": "C",
            "ran": False,
            "reason": f"Stage C stopped before scores were finished: {reason}",
            "eligible_drugs": len(eligible),
        }
        write_json(out_dir / "status.json", status)
        write_text(
            out_dir / "summary.md",
            "# Stage C\n\nStage C did not finish. "
            + reason
            + "\nNo substitute scores were generated.\n",
        )
        return status


def _write_stage_c_outputs(out_dir, analog_rows, dock_rows, boltz_rows, kermt_rows, eligible, ran: bool, reason: str) -> dict[str, Any]:
    if analog_rows:
        write_csv(out_dir / "analogs.csv", analog_rows)
    if dock_rows:
        write_csv(out_dir / "diffdock_results.csv", dock_rows)
    if boltz_rows:
        write_csv(out_dir / "boltz2_results.csv", boltz_rows)
    if kermt_rows:
        write_csv(out_dir / "kermt_input_smiles.csv", kermt_rows, fieldnames=["name", "role", "smiles", "target"])
    status = {
        "stage": "C",
        "ran": ran,
        "eligible_drugs": len(eligible),
        "analogs": len([row for row in analog_rows if row.get("status") == "molmim"]),
        "note": "Docking and binding scores are hypotheses, not clinical proof.",
        "reason": reason,
    }
    write_json(out_dir / "status.json", status)
    write_text(
        out_dir / "summary.md",
        "# Stage C — NVIDIA NIM molecule scores\n\n"
        + (reason or "MolMIM, DiffDock, and Boltz-2 ran through NVIDIA NIM with a visitor key.")
        + "\nThese scores are hypotheses, not clinical proof.\n",
    )
    return status


def _run_eligible(run_dir, sess, key, eligible, out_dir, progress):
    analog_rows = []
    dock_rows = []
    boltz_rows = []
    kermt_rows = []
    deadline = time.monotonic() + STAGE_C_BUDGET_SECONDS
    try:
        for row in eligible:
            drug = row["drug"]
            smiles = row["smiles"]
            protein = _atom_pdb(Path(row["pdb_path"]))
            kermt_rows.append({"name": drug, "role": "drug", "smiles": smiles, "target": row.get("target") or ""})
            _check_budget(deadline)
            _notify(progress, f"Stage C: MolMIM 1/1 for {drug}")
            try:
                analogs = generate_analogs(sess, key, smiles)
            except ProviderBlocked:
                raise
            except Exception as exc:
                analog_rows.append({"drug": drug, "candidate": drug, "smiles": smiles, "status": f"molmim failed: {_safe_text(exc, key)}"})
                analogs = []
            analog_rows.append({"drug": drug, "candidate": drug, "smiles": smiles, "status": "parent"})
            cousin_scores = []
            dock_total = len(analogs) + 1
            for index, analog in enumerate(analogs, start=1):
                candidate = f"{drug}_cousin_{index}"
                analog_rows.append({"drug": drug, "candidate": candidate, "smiles": analog, "status": "molmim"})
                kermt_rows.append({"name": candidate, "role": "cousin", "smiles": analog, "target": row.get("target") or ""})
                _check_budget(deadline)
                _notify(progress, f"Stage C: DiffDock {index}/{dock_total} ({candidate})")
                try:
                    docked = dock(sess, key, protein, analog)
                except ProviderBlocked:
                    raise
                except Exception as exc:
                    docked = {"status": "failed", "details": _safe_text(exc, key), "diffdock_confidence": None}
                dock_rows.append({"drug": drug, "candidate": candidate, "role": "cousin", **docked})
                if docked.get("diffdock_confidence") is not None:
                    cousin_scores.append((docked["diffdock_confidence"], candidate, analog))
            _check_budget(deadline)
            _notify(progress, f"Stage C: DiffDock {dock_total}/{dock_total} (parent molecule {drug})")
            try:
                parent_dock = dock(sess, key, protein, smiles)
            except ProviderBlocked:
                raise
            except Exception as exc:
                parent_dock = {"status": "failed", "details": _safe_text(exc, key), "diffdock_confidence": None}
            dock_rows.append({"drug": drug, "candidate": drug, "role": "drug", **parent_dock})

            best = max(cousin_scores, default=None)
            score_set = [("drug", drug, smiles)]
            if best:
                score_set.append(("cousin", best[1], best[2]))
            boltz_total = len(score_set) * 2
            boltz_index = 0
            for role, candidate, candidate_smiles in score_set:
                repeats = []
                for run_id in ("1", "2"):
                    boltz_index += 1
                    _check_budget(deadline)
                    _notify(progress, f"Stage C: Boltz-2 {boltz_index}/{boltz_total} ({candidate} repeat {run_id}/2)")
                    try:
                        scored = boltz_score(sess, key, row["sequence"], candidate_smiles)
                        status = "success"
                        details = ""
                    except ProviderBlocked:
                        raise
                    except Exception as exc:
                        scored = {"affinity_pred_value": None, "binding_probability": None}
                        status = "failed"
                        details = _safe_text(exc, key)
                    repeats.append(scored)
                    boltz_rows.append(
                        {
                            "drug": drug,
                            "candidate": candidate,
                            "role": role,
                            "run": run_id,
                            "status": status,
                            "details": details,
                            **scored,
                        }
                    )
            if len(repeats) == 2 and None not in (
                repeats[0]["affinity_pred_value"],
                repeats[1]["affinity_pred_value"],
            ):
                stable = "yes"
            else:
                stable = "no"
            for item in boltz_rows:
                if item["candidate"] == candidate:
                    item["rank_stable"] = stable
    except TimeoutError as exc:
        return _write_stage_c_outputs(
            out_dir,
            analog_rows,
            dock_rows,
            boltz_rows,
            kermt_rows,
            eligible,
            False,
            _safe_text(exc, key) + ". Partial NVIDIA scores were kept. Missing scores were not substituted.",
        )

    return _write_stage_c_outputs(
        out_dir,
        analog_rows,
        dock_rows,
        boltz_rows,
        kermt_rows,
        eligible,
        True,
        "MolMIM, DiffDock, and Boltz-2 ran through NVIDIA NIM with a visitor key.",
    )
