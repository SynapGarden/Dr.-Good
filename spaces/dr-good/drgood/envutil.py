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

"""Load .env files and NVIDIA keys on Windows, macOS, and Linux."""

from __future__ import annotations

import os
from pathlib import Path


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _apply_env_file(env_path: Path) -> None:
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        if key and key not in os.environ:
            os.environ[key] = value


def load_env(path: Path | None = None) -> None:
    if path is not None:
        _apply_env_file(path)
        return
    _apply_env_file(repo_root() / ".env")
    cwd_env = Path.cwd() / ".env"
    if cwd_env.resolve() != (repo_root() / ".env").resolve():
        _apply_env_file(cwd_env)


def nvidia_api_key() -> str:
    return (
        os.environ.get("NVIDIA_API_KEY", "").strip()
        or os.environ.get("NGC_API_KEY", "").strip()
    )
