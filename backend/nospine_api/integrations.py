from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import uuid
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
import keyring
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .core import KEYRING_SERVICE, PLUGINS_DIR, absolute_child, connect, ensure_dirs, safe_name

router = APIRouter(prefix="/api")
MAX_PLUGIN_ARCHIVE_BYTES = 500 * 1024 * 1024
MAX_PLUGIN_UNPACKED_BYTES = 2 * 1024 * 1024 * 1024


class PluginInstallRequest(BaseModel):
    url: str = Field(min_length=12, max_length=500)
    install_dependencies: bool = False


class PluginRunRequest(BaseModel):
    argv: list[str] = Field(min_length=1, max_length=64)
    trusted: bool = False
    timeout_seconds: int = Field(default=60, ge=1, le=600)


def _github_repo(url: str) -> tuple[str, str, str]:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in {"github.com", "www.github.com"}:
        raise HTTPException(400, "Only HTTPS GitHub repository URLs are supported")
    parts = [part for part in parsed.path.strip("/").split("/") if part]
    if len(parts) < 2:
        raise HTTPException(400, "Expected a repository URL like https://github.com/owner/repo")
    owner, repo = parts[:2]
    repo = repo.removesuffix(".git")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", owner) or not re.fullmatch(r"[A-Za-z0-9_.-]+", repo):
        raise HTTPException(400, "Invalid GitHub repository URL")
    return owner, repo, f"https://github.com/{owner}/{repo}.git"


def _extract_archive(archive: Path, destination: Path) -> None:
    with zipfile.ZipFile(archive) as source:
        root = destination.resolve()
        members = source.infolist()
        if sum(member.file_size for member in members) > MAX_PLUGIN_UNPACKED_BYTES:
            raise ValueError("Repository archive expands beyond the 2 GB safety limit")
        for member in members:
            path = (root / member.filename).resolve()
            if path != root and root not in path.parents:
                raise ValueError("Repository archive contains an unsafe path")
        source.extractall(root)
    roots = list(destination.iterdir())
    if len(roots) == 1 and roots[0].is_dir():
        temporary = destination.with_name(destination.name + "-flattened")
        roots[0].replace(temporary)
        destination.rmdir()
        temporary.replace(destination)


def _adapter_hint(directory: Path) -> dict[str, Any]:
    readme = next((p for p in directory.iterdir() if p.is_file() and p.name.lower().startswith("readme")), None)
    text = readme.read_text(encoding="utf-8", errors="replace") if readme else ""
    commands: list[str] = []
    for line in text.splitlines():
        candidate = line.strip().strip("`")
        if candidate.startswith(("python ", "python3 ", "uv run ", "npm run ", "node ", "./")):
            commands.append(candidate[:240])
    return {
        "readme": readme.name if readme else None,
        "description": next((line.lstrip("# ").strip() for line in text.splitlines() if line.strip()), ""),
        "command_hints": commands[:12],
        "review_required": True,
    }


@router.get("/plugins")
def list_plugins() -> list[dict[str, Any]]:
    ensure_dirs()
    result = []
    for path in sorted(PLUGINS_DIR.iterdir()):
        if path.is_dir():
            result.append({"name": path.name, "path": str(path), "adapter": _adapter_hint(path)})
    return result


@router.post("/plugins/install")
def install_plugin(request: PluginInstallRequest) -> dict[str, Any]:
    owner, repo, clone_url = _github_repo(request.url)
    ensure_dirs()
    destination = PLUGINS_DIR / safe_name(repo)
    archive = destination.with_suffix(".zip")
    if destination.exists() or archive.exists():
        raise HTTPException(409, f"Plugin folder already exists: {destination.name}")
    git = shutil.which("git")
    try:
        try:
            github_token = keyring.get_password(KEYRING_SERVICE, "github")
        except keyring.errors.KeyringError as error:
            raise HTTPException(503, f"OS keychain is unavailable: {error}") from error
        if git and not github_token:
            result = subprocess.run(
                [git, "clone", "--depth", "1", clone_url, str(destination)],
                capture_output=True,
                text=True,
                timeout=300,
                check=False,
            )
            if result.returncode:
                raise RuntimeError(result.stderr.strip() or "git clone failed")
        else:
            headers = {"Authorization": f"Bearer {github_token}"} if github_token else {}
            with httpx.stream(
                "GET",
                f"https://api.github.com/repos/{owner}/{repo}/zipball/HEAD",
                headers=headers,
                timeout=60,
            ) as response:
                response.raise_for_status()
                length = response.headers.get("content-length")
                if length and int(length) > MAX_PLUGIN_ARCHIVE_BYTES:
                    raise ValueError("Repository archive exceeds the 500 MB download limit")
                received = 0
                with archive.open("wb") as target:
                    for chunk in response.iter_bytes(1024 * 1024):
                        received += len(chunk)
                        if received > MAX_PLUGIN_ARCHIVE_BYTES:
                            raise ValueError("Repository archive exceeds the 500 MB download limit")
                        target.write(chunk)
            destination.mkdir()
            _extract_archive(archive, destination)
            archive.unlink(missing_ok=True)
    except (OSError, RuntimeError, httpx.HTTPError, zipfile.BadZipFile, ValueError, subprocess.TimeoutExpired) as error:
        shutil.rmtree(destination, ignore_errors=True)
        archive.unlink(missing_ok=True)
        message = str(error)
        if "git clone failed" in message and "github" not in message.lower():
            message += ". For private repositories, save a GitHub token in the OS keychain as provider 'github'."
        raise HTTPException(502, f"Could not install repository: {message}") from error

    environment = None
    if request.install_dependencies:
        uv = shutil.which("uv")
        if not uv:
            raise HTTPException(424, "uv is required to install plugin dependencies; repository files are still cloned")
        environment = destination / ".venv"
        venv = subprocess.run(
            [uv, "venv", str(environment)], capture_output=True, text=True, timeout=120, check=False
        )
        if venv.returncode:
            raise HTTPException(500, f"Could not create isolated environment: {venv.stderr[-1200:]}")
        python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        requirements = destination / "requirements.txt"
        pyproject = destination / "pyproject.toml"
        dependency_file = requirements if requirements.is_file() else pyproject if pyproject.is_file() else None
        if dependency_file:
            install = subprocess.run(
                [uv, "pip", "install", "--python", str(python), "-r", str(requirements)]
                if dependency_file == requirements
                else [uv, "pip", "install", "--python", str(python), str(destination)],
                cwd=destination,
                capture_output=True,
                text=True,
                timeout=900,
                check=False,
            )
            if install.returncode:
                raise HTTPException(500, f"Dependency installation failed: {install.stderr[-1600:]}")
    return {
        "name": destination.name,
        "path": str(destination),
        "environment": str(environment) if environment else None,
        "adapter": _adapter_hint(destination),
        "warning": "Repository source is untrusted. Review it before installing dependencies or running commands.",
    }


@router.post("/plugins/{name}/run")
def run_plugin(name: str, request: PluginRunRequest) -> dict[str, Any]:
    if not request.trusted:
        raise HTTPException(403, "Review this repository and explicitly set trusted=true before running it")
    try:
        directory = absolute_child(PLUGINS_DIR, name)
        if not directory.is_dir():
            raise HTTPException(404, "Plugin not found")
        executable = Path(request.argv[0])
        executable = (directory / executable).resolve() if not executable.is_absolute() else executable.resolve()
        if directory.resolve() not in executable.parents or not executable.is_file():
            raise HTTPException(400, "The command must be an executable file inside the plugin folder")
        args = [str(executable), *request.argv[1:]]
        result = subprocess.run(
            args,
            cwd=directory,
            capture_output=True,
            text=True,
            timeout=request.timeout_seconds,
            shell=False,
            check=False,
        )
        return {"returncode": result.returncode, "stdout": result.stdout[-20000:], "stderr": result.stderr[-20000:]}
    except subprocess.TimeoutExpired as error:
        raise HTTPException(408, "Plugin command timed out") from error
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


class SecretRequest(BaseModel):
    provider: str = Field(pattern=r"^[A-Za-z0-9_.:-]{1,100}$")
    api_key: str = Field(min_length=1, max_length=4000)


@router.put("/keys")
def save_key(request: SecretRequest) -> dict[str, str]:
    try:
        keyring.set_password(KEYRING_SERVICE, request.provider, request.api_key)
    except keyring.errors.KeyringError as error:
        raise HTTPException(503, f"OS keychain is unavailable: {error}") from error
    return {"provider": request.provider, "status": "saved"}


@router.get("/keys")
def list_keys() -> list[dict[str, str]]:
    with connect() as db:
        names = [row["name"] for row in db.execute("SELECT name FROM api_connections")]
    results = []
    for provider in sorted(set(names) | {"openai", "anthropic", "google", "deepl", "elevenlabs", "github", "huggingface"}):
        try:
            present = keyring.get_password(KEYRING_SERVICE, provider) is not None
        except keyring.errors.KeyringError as error:
            raise HTTPException(503, f"OS keychain is unavailable: {error}") from error
        results.append({"provider": provider, "configured": present})
    return results


class OpenAPIImport(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    spec: dict[str, Any]


@router.post("/connections/openapi")
def import_openapi(request: OpenAPIImport) -> dict[str, Any]:
    servers = request.spec.get("servers", [])
    base_url = servers[0].get("url", "") if servers else ""
    if urlparse(base_url).scheme not in {"http", "https"} or not urlparse(base_url).netloc:
        raise HTTPException(400, "OpenAPI definition needs a first server URL using http or https")
    identifier = str(uuid.uuid4())
    with connect() as db:
        db.execute(
            "INSERT INTO api_connections (id,name,base_url,spec_json) VALUES (?,?,?,?)",
            (identifier, request.name.strip(), base_url.rstrip("/"), json.dumps(request.spec)),
        )
    operations = []
    for path, methods in request.spec.get("paths", {}).items():
        for method, operation in methods.items():
            if method.lower() in {"get", "post", "put", "patch", "delete"} and isinstance(operation, dict):
                operations.append({
                    "operationId": operation.get("operationId", f"{method.upper()} {path}"),
                    "method": method.upper(),
                    "path": path,
                })
    return {"id": identifier, "name": request.name, "base_url": base_url, "operations": operations}


@router.get("/connections")
def list_connections() -> list[dict[str, str]]:
    with connect() as db:
        rows = db.execute("SELECT id,name,base_url FROM api_connections ORDER BY name").fetchall()
    return [dict(row) for row in rows]


class OpenAPIRequest(BaseModel):
    method: str = Field(pattern=r"^(GET|POST|PUT|PATCH|DELETE)$")
    path: str = Field(min_length=1, max_length=1000)
    path_params: dict[str, str] = Field(default_factory=dict)
    query: dict[str, str | int | float | bool] = Field(default_factory=dict)
    body: dict[str, Any] | list[Any] | None = None


class ConnectionSecret(BaseModel):
    api_key: str = Field(min_length=1, max_length=4000)


@router.put("/connections/{connection_id}/key")
def save_connection_key(connection_id: str, request: ConnectionSecret) -> dict[str, str]:
    with connect() as db:
        exists = db.execute("SELECT 1 FROM api_connections WHERE id=?", (connection_id,)).fetchone()
    if not exists:
        raise HTTPException(404, "API connection not found")
    try:
        keyring.set_password(KEYRING_SERVICE, connection_id, request.api_key)
    except keyring.errors.KeyringError as error:
        raise HTTPException(503, f"OS keychain is unavailable: {error}") from error
    return {"connection_id": connection_id, "status": "saved"}


@router.post("/connections/{connection_id}/request")
async def run_openapi_request(connection_id: str, request: OpenAPIRequest) -> dict[str, Any]:
    with connect() as db:
        connection = db.execute(
            "SELECT name,base_url,spec_json FROM api_connections WHERE id=?", (connection_id,)
        ).fetchone()
    if not connection:
        raise HTTPException(404, "API connection not found")
    path = request.path
    for name, value in request.path_params.items():
        path = path.replace("{" + name + "}", str(value))
    if "{" in path or "}" in path or path.startswith("//") or "://" in path:
        raise HTTPException(400, "Invalid path template or missing path parameter")
    base = connection["base_url"]
    url = f"{base}/{path.lstrip('/')}"
    if urlparse(url).hostname != urlparse(base).hostname:
        raise HTTPException(400, "Request path must remain on the configured API host")
    try:
        token = keyring.get_password(KEYRING_SERVICE, connection_id)
    except keyring.errors.KeyringError as error:
        raise HTTPException(503, f"OS keychain is unavailable: {error}") from error
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        async with httpx.AsyncClient(timeout=45, follow_redirects=False) as client:
            response = await client.request(request.method, url, params=request.query, json=request.body, headers=headers)
    except httpx.HTTPError as error:
        raise HTTPException(502, f"API request failed: {error}") from error
    content_type = response.headers.get("content-type", "")
    try:
        body: Any = response.json() if "json" in content_type else response.text[:100_000]
    except ValueError:
        body = response.text[:100_000]
    return {"status": response.status_code, "body": body}


class CurlImport(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    command: str = Field(min_length=5, max_length=5000)


@router.post("/connections/curl")
def import_curl(request: CurlImport) -> dict[str, Any]:
    try:
        tokens = shlex.split(request.command.replace("\\\n", " "))
    except ValueError as error:
        raise HTTPException(400, f"Could not parse cURL command: {error}") from error
    if not tokens or Path(tokens[0]).name.lower() not in {"curl", "curl.exe"}:
        raise HTTPException(400, "Expected a cURL command")
    method = "GET"
    url = ""
    body: Any = None
    headers: dict[str, str] = {}
    index = 1
    while index < len(tokens):
        token = tokens[index]
        if token in {"-X", "--request"} and index + 1 < len(tokens):
            method = tokens[index + 1].upper()
            index += 2
        elif token in {"-H", "--header"} and index + 1 < len(tokens):
            name, separator, value = tokens[index + 1].partition(":")
            if separator:
                headers[name.strip().lower()] = value.strip()
            index += 2
        elif token in {"-d", "--data", "--data-raw", "--data-binary"} and index + 1 < len(tokens):
            raw = tokens[index + 1]
            try:
                body = json.loads(raw)
            except json.JSONDecodeError:
                body = {"raw": raw}
            index += 2
        elif token.startswith(("http://", "https://")):
            url = token
            index += 1
        else:
            index += 1
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise HTTPException(400, "cURL command needs an http(s) URL")
    result = import_openapi(OpenAPIImport(
        name=request.name,
        spec={"openapi": "3.0.0", "info": {"title": request.name, "version": "1"}, "servers": [{"url": f"{parsed.scheme}://{parsed.netloc}"}]},
    ))
    result["request_template"] = {"method": method, "path": parsed.path or "/", "query": parsed.query, "headers": headers, "body": body}
    result["note"] = "Review imported headers and credentials; the request template is not executed during import."
    return result
