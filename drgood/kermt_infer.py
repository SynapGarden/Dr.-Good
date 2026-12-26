# Copyright 2026 SynapGarden
# Licensed under the Apache License, Version 2.0.

"""Run the vendored KERMT predictor without the training entrypoint."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def run_predict(
    kermt_home: Path,
    checkpoint: Path,
    data_path: Path,
    output_path: Path,
) -> None:
    kermt_home = kermt_home.resolve()
    checkpoint = checkpoint.resolve()
    data_path = data_path.resolve()
    output_path = output_path.resolve()
    inserted = False
    old_argv = sys.argv[:]
    old_cwd = Path.cwd()
    if str(kermt_home) not in sys.path:
        sys.path.insert(0, str(kermt_home))
        inserted = True
    try:
        os.chdir(kermt_home)
        sys.argv = [
            "predict",
            "predict",
            "--data_path",
            str(data_path),
            "--checkpoint_dir",
            str(checkpoint.parent),
            "--no_features_scaling",
            "--use_cuikmolmaker_featurization",
            "--features_generator",
            "rdkit_2d_normalized_cuik_molmaker",
            "--output_path",
            str(output_path),
        ]
        from kermt.util.parsing import get_newest_train_args, parse_args
        from task.predict import make_predictions, write_prediction

        args = parse_args()
        train_args = get_newest_train_args()
        avg_preds, test_smiles = make_predictions(args, train_args)
        write_prediction(avg_preds, test_smiles, args)
    finally:
        sys.argv = old_argv
        os.chdir(old_cwd)
        if inserted and sys.path and sys.path[0] == str(kermt_home):
            sys.path.pop(0)
