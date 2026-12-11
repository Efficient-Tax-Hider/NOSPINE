from __future__ import annotations

import hashlib
import json
import platform
import shutil
import subprocess
import threading
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import keyring
import psutil
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from .core import KEYRING_SERVICE, MODELS_DIR, connect, ensure_dirs, safe_name

router = APIRouter(prefix="/api")
tasks: dict[str, dict[str, Any]] = {}
_task_lock = threading.Lock()
_task_resume: dict[str, threading.Event] = {}
ROUTABLE_TASKS = ("language-editing", "translation", "cover-art", "narration")


def _update(task_id: str, **values: Any) -> None:
    with _task_lock:
        tasks.setdefault(task_id, {}).update(values)


def hardware_report() -> dict[str, Any]:
    memory = psutil.virtual_memory()
    disk = shutil.disk_usage(Path.home())
    report: dict[str, Any] = {
        "platform": platform.system(),
        "processor": platform_processor(),
        "ram_total_gb": round(memory.total / 1024**3, 1),
        "ram_available_gb": round(memory.available / 1024**3, 1),
        "disk_free_gb": round(disk.free / 1024**3, 1),
        "accelerator": "CPU",
        "vram_gb": None,
        "recommendation": "Small quantized models (3B-8B, Q4) or API-backed models",
    }
    if shutil.which("nvidia-smi"):
        try:
            output = subprocess.run(
                ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                check=True,
                capture_output=True,
                text=True,
                timeout=3,
            ).stdout.splitlines()[0]
            name, memory_mb = [part.strip() for part in output.split(",", 1)]
            vram = int(memory_mb) / 1024
            report.update(accelerator=f"NVIDIA {name}", vram_gb=round(vram, 1))
            report["recommendation"] = (
                "Large models (14B-32B, Q4/Q8)" if vram >= 16
                else "Medium models (7B-14B, Q4)" if vram >= 8
                else "Small quantized models (3B-8B, Q4)"
            )
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            report["accelerator"] = "NVIDIA GPU (details unavailable)"
    elif platform.system() == "Darwin" and platform.machine().lower() in {"arm64", "aarch64"}:
        report["accelerator"] = "Apple Silicon / ARM"
        report["vram_gb"] = report["ram_total_gb"]
        report["recommendation"] = "Unified memory: choose a model that leaves 4-6 GB for the OS"
    elif shutil.which("rocminfo"):
        report["accelerator"] = "AMD ROCm (detected)"
        report["recommendation"] = "Use an ROCm-compatible runtime and fit model to available VRAM"
    return report


def platform_processor() -> str:
    return platform.processor() or platform.machine() or "Unknown CPU"


@router.get("/hardware")
def get_hardware() -> dict[str, Any]:
    return hardware_report()


@router.get("/model-routes")
def get_model_routes() -> list[dict[str, str]]:
    defaults = {
        "language-editing": ("ollama", "qwen2.5:7b"),
        "translation": ("ollama", "qwen2.5:7b"),
        "cover-art": ("local", "flux.1-schnell"),
        "narration": ("local", "piper"),
    }
    with connect() as db:
        configured = {
            row["task"]: {"task": row["task"], "engine": row["engine"], "model": row["model"]}
            for row in db.execute("SELECT task,engine,model FROM model_routes")
        }
    return [
        configured.get(task, {"task": task, "engine": defaults[task][0], "model": defaults[task][1]})
        for task in ROUTABLE_TASKS
    ]


class ModelRouteRequest(BaseModel):
    engine: str = Field(min_length=1, max_length=80)
    model: str = Field(min_length=1, max_length=200)


@router.put("/model-routes/{task}")
def set_model_route(task: str, request: ModelRouteRequest) -> dict[str, str]:
    if task not in ROUTABLE_TASKS:
        raise HTTPException(404, "Unsupported model-routing task")
    with connect() as db:
        db.execute(
            "INSERT INTO model_routes (task,engine,model) VALUES (?,?,?) "
            "ON CONFLICT(task) DO UPDATE SET engine=excluded.engine,model=excluded.model,updated_at=CURRENT_TIMESTAMP",
            (task, request.engine, request.model),
        )
    return {"task": task, "engine": request.engine, "model": request.model}


@router.get("/models/huggingface")
async def search_huggingface(
    q: str = Query(min_length=1, max_length=200),
    task: str | None = None,
    limit: int = Query(default=20, ge=1, le=50),
) -> list[dict[str, Any]]:
    params: dict[str, Any] = {
        "search": q, "sort": "downloads", "direction": -1, "limit": limit, "expand[]": "siblings"
    }
    if task:
        params["pipeline_tag"] = task
    try:
        token = keyring.get_password(KEYRING_SERVICE, "huggingface")
    except keyring.errors.KeyringError as error:
        raise HTTPException(503, f"OS keychain is unavailable: {error}") from error
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
            response = await client.get("https://huggingface.co/api/models", params=params, headers=headers)
            response.raise_for_status()
            return response.json()
    except (httpx.HTTPError, ValueError) as error:
        raise HTTPException(502, f"Hugging Face request failed: {error}") from error


@router.get("/models/ollama")
async def list_ollama() -> dict[str, Any]:
    try:
        async with httpx.AsyncClient(timeout=4) as client:
            response = await client.get("http://127.0.0.1:11434/api/tags")
            response.raise_for_status()
            return response.json()
    except httpx.HTTPError as error:
        raise HTTPException(503, "Ollama is not responding on localhost:11434") from error


class DownloadRequest(BaseModel):
    repo_id: str = Field(pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
    filename: str = Field(min_length=1, max_length=500)
    revision: str = Field(default="main", max_length=100)
    sha256: str | None = Field(default=None, pattern=r"^[A-Fa-f0-9]{64}$")


def _download(task_id: str, request: DownloadRequest) -> None:
    ensure_dirs()
    safe_repo = safe_name(request.repo_id.replace("/", "--"))
    target_dir = MODELS_DIR / safe_repo
    target_dir.mkdir(parents=True, exist_ok=True)
    filename = Path(request.filename)
    if filename.is_absolute() or ".." in filename.parts:
        _update(task_id, status="error", error="Invalid model filename")
        return
    target = target_dir.joinpath(*filename.parts)
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    url = (
        f"https://huggingface.co/{quote(request.repo_id, safe='/')}/resolve/"
        f"{quote(request.revision, safe='')}/{quote(request.filename, safe='/')}?download=true"
    )
    try:
        try:
            token = keyring.get_password(KEYRING_SERVICE, "huggingface")
        except keyring.errors.KeyringError as error:
            _update(task_id, status="error", error=f"OS keychain is unavailable: {error}")
            return
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        resume = _task_resume[task_id]
        while True:
            resume.wait()
            offset = partial.stat().st_size if partial.exists() else 0
            request_headers = dict(headers)
            if offset:
                request_headers["Range"] = f"bytes={offset}-"
            paused = False
            with httpx.stream("GET", url, headers=request_headers, follow_redirects=True, timeout=None) as response:
                if response.status_code == 416 and offset:
                    break
                response.raise_for_status()
                if offset and response.status_code != 206:
                    offset = 0
                total_header = response.headers.get("content-range", "").rsplit("/", 1)[-1]
                total = int(total_header) if total_header.isdigit() else int(response.headers.get("content-length", 0)) + offset
                mode = "ab" if offset else "wb"
                received = offset
                with partial.open(mode) as output:
                    for chunk in response.iter_bytes(1024 * 1024):
                        if not resume.is_set():
                            paused = True
                            break
                        output.write(chunk)
                        received += len(chunk)
                        _update(task_id, status="downloading", bytes_received=received, bytes_total=total)
            if paused:
                _update(task_id, status="paused")
                resume.wait()
                continue
            break
        digest = hashlib.sha256()
        with partial.open("rb") as source:
            for block in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(block)
        checksum = digest.hexdigest()
        if request.sha256 and checksum.lower() != request.sha256.lower():
            raise ValueError(f"SHA-256 mismatch (received {checksum})")
        partial.replace(target)
        _update(task_id, status="done", path=str(target), sha256=checksum)
    except (OSError, httpx.HTTPError, ValueError) as error:
        _update(task_id, status="error", error=str(error))


class OllamaPullRequest(BaseModel):
    model: str = Field(min_length=1, max_length=200)


def _ollama_pull(task_id: str, model: str) -> None:
    try:
        with httpx.stream("POST", "http://127.0.0.1:11434/api/pull", json={"name": model}, timeout=None) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if line:
                    event = json.loads(line)
                    _update(task_id, status="downloading", progress=event)
                    if event.get("status") == "success":
                        _update(task_id, status="done")
    except (httpx.HTTPError, ValueError) as error:
        _update(task_id, status="error", error=str(error))


@router.post("/models/download")
def download_model(request: DownloadRequest) -> dict[str, str]:
    task_id = str(uuid.uuid4())
    _update(task_id, status="queued", bytes_received=0, bytes_total=0)
    _task_resume[task_id] = threading.Event()
    _task_resume[task_id].set()
    threading.Thread(target=_download, args=(task_id, request), daemon=True).start()
    return {"task_id": task_id}


@router.post("/models/ollama/pull")
def ollama_pull(request: OllamaPullRequest) -> dict[str, str]:
    task_id = str(uuid.uuid4())
    _update(task_id, status="queued")
    threading.Thread(target=_ollama_pull, args=(task_id, request.model), daemon=True).start()
    return {"task_id": task_id}


@router.post("/models/tasks/{task_id}/pause")
def pause_download(task_id: str) -> dict[str, str]:
    with _task_lock:
        task = tasks.get(task_id)
        resume = _task_resume.get(task_id)
    if task is None or resume is None:
        raise HTTPException(404, "Resumable download task not found")
    if task.get("status") in {"done", "error"}:
        raise HTTPException(409, f"Task is already {task['status']}")
    resume.clear()
    _update(task_id, status="pausing")
    return {"task_id": task_id, "status": "pausing"}


@router.post("/models/tasks/{task_id}/resume")
def resume_download(task_id: str) -> dict[str, str]:
    with _task_lock:
        task = tasks.get(task_id)
        resume = _task_resume.get(task_id)
    if task is None or resume is None:
        raise HTTPException(404, "Resumable download task not found")
    if task.get("status") in {"done", "error"}:
        raise HTTPException(409, f"Task is already {task['status']}")
    resume.set()
    _update(task_id, status="downloading")
    return {"task_id": task_id, "status": "downloading"}


@router.get("/tasks/{task_id}")
def get_task(task_id: str) -> dict[str, Any]:
    with _task_lock:
        task = tasks.get(task_id)
    if task is None:
        raise HTTPException(404, "Task not found")
    return {"task_id": task_id, **task}
