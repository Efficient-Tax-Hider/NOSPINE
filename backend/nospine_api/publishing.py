from __future__ import annotations

import csv
import difflib
import html
import json
import re
import shutil
import subprocess
import uuid
import zipfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import httpx
import keyring
from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from reportlab.lib.pagesizes import inch
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch as rl_inch
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

from .core import OUTPUT_DIR, connect, ensure_dirs, safe_name
from .integrations import KEYRING_SERVICE

router = APIRouter(prefix="/api")
MAX_UPLOAD_BYTES = 50 * 1024 * 1024


class ProjectCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    author: str = Field(default="", max_length=200)
    language: str = Field(default="en", min_length=2, max_length=16)


class ProjectUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    author: str | None = Field(default=None, max_length=200)
    language: str | None = Field(default=None, min_length=2, max_length=16)
    content: str | None = Field(default=None, max_length=20_000_000)


class BibleLock(BaseModel):
    locked: bool


class CoverRequest(BaseModel):
    page_count: int = Field(ge=1, le=5000)
    trim_width_in: float = Field(default=6, gt=0, le=12)
    trim_height_in: float = Field(default=9, gt=0, le=15)
    paper: str = Field(default="cream", pattern=r"^(cream|white)$")
    bleed_in: float = Field(default=0.125, ge=0, le=1)
    isbn: str | None = Field(default=None, pattern=r"^(?:\d{13})?$")


class TranslationRequest(BaseModel):
    project_id: str
    target_language: str = Field(min_length=2, max_length=60)
    provider: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_.-]{1,60}$")
    model: str | None = Field(default=None, min_length=1, max_length=200)
    base_url: str | None = None


class AudioRequest(BaseModel):
    project_id: str
    piper_executable: str = "piper"
    voice_model: str = Field(min_length=1, max_length=1000)
    ffmpeg_executable: str = "ffmpeg"


class DistributionRequest(BaseModel):
    project_id: str
    isbn: str | None = None
    description: str = ""
    keywords: list[str] = Field(default_factory=list, max_length=20)
    cover_path: str | None = None


def _project(project_id: str) -> dict[str, Any]:
    with connect() as db:
        row = db.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Project not found")
    return dict(row)


def _chapter_markup(content: str) -> list[tuple[str, str]]:
    blocks = re.split(r"(?m)^\s*#{1,2}\s+(.+?)\s*$", content)
    chapters: list[tuple[str, str]] = []
    if len(blocks) == 1:
        return [("Manuscript", content)]
    intro = blocks[0].strip()
    if intro:
        chapters.append(("Introduction", intro))
    for index in range(1, len(blocks), 2):
        chapters.append((blocks[index].strip(), blocks[index + 1].strip() if index + 1 < len(blocks) else ""))
    return chapters


def _paragraphs(content: str, style: str = "Normal") -> list[Paragraph]:
    del style
    items = []
    for paragraph in re.split(r"\n\s*\n", content):
        value = paragraph.strip()
        if value:
            escaped = html.escape(value).replace("\n", "<br/>")
            items.append(Paragraph(escaped, getSampleStyleSheet()["BodyText"]))
            items.append(Spacer(1, 0.12 * rl_inch))
    return items


@router.get("/projects")
def list_projects() -> list[dict[str, Any]]:
    with connect() as db:
        return [dict(row) for row in db.execute(
            "SELECT id,title,author,language,created_at,updated_at FROM projects ORDER BY updated_at DESC"
        )]


@router.post("/projects")
def create_project(request: ProjectCreate) -> dict[str, Any]:
    project_id = str(uuid.uuid4())
    with connect() as db:
        db.execute(
            "INSERT INTO projects (id,title,author,language) VALUES (?,?,?,?)",
            (project_id, request.title, request.author, request.language),
        )
    return _project(project_id)


@router.get("/projects/{project_id}")
def get_project(project_id: str) -> dict[str, Any]:
    return _project(project_id)


@router.patch("/projects/{project_id}")
def update_project(project_id: str, request: ProjectUpdate) -> dict[str, Any]:
    _project(project_id)
    values = request.model_dump(exclude_unset=True)
    if values:
        fields = ", ".join(f"{key}=?" for key in values)
        with connect() as db:
            db.execute(
                f"UPDATE projects SET {fields}, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (*values.values(), project_id),
            )
    return _project(project_id)


def _extract_document(filename: str, data: bytes) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix in {".txt", ".md", ".markdown"}:
        return data.decode("utf-8-sig")
    if suffix == ".docx":
        with _ZipBytes(data) as archive:
            root = ET.fromstring(archive.read("word/document.xml"))
        return "\n".join(
            "".join(node.text or "" for node in paragraph.iter() if node.tag.endswith("}t"))
            for paragraph in root.iter() if paragraph.tag.endswith("}p")
        )
    if suffix == ".epub":
        with _ZipBytes(data) as archive:
            container = ET.fromstring(archive.read("META-INF/container.xml"))
            rootfile = container.find(".//{*}rootfile")
            if rootfile is None or not rootfile.attrib.get("full-path"):
                raise ValueError("EPUB package document not found")
            opf_path = Path(rootfile.attrib["full-path"])
            opf = ET.fromstring(archive.read(rootfile.attrib["full-path"]))
            manifest = {
                item.attrib["id"]: item.attrib["href"]
                for item in opf.findall(".//{*}item")
                if item.attrib.get("id") and item.attrib.get("href")
            }
            spine = [item.attrib["idref"] for item in opf.findall(".//{*}itemref")]
            text = []
            for item_id in spine:
                href = manifest.get(item_id)
                if not href:
                    continue
                chapter = ET.fromstring(archive.read(str(opf_path.parent / href)))
                text.append("".join(chapter.itertext()))
            return "\n\n".join(text)
    if suffix == ".pdf":
        try:
            from io import BytesIO

            from pypdf import PdfReader
            return "\n\n".join(page.extract_text() or "" for page in PdfReader(BytesIO(data)).pages)
        except ImportError as error:
            raise ValueError("PDF import requires the optional pypdf package") from error
    raise ValueError("Supported file formats: DOCX, PDF, Markdown, TXT, EPUB")


class _ZipBytes:
    def __init__(self, content: bytes):
        from io import BytesIO
        self.stream = BytesIO(content)
        self.archive = zipfile.ZipFile(self.stream)

    def __enter__(self) -> zipfile.ZipFile:
        return self.archive

    def __exit__(self, *args: object) -> None:
        self.archive.close()
        self.stream.close()


@router.post("/projects/{project_id}/import")
async def import_document(project_id: str, file: UploadFile = File(...)) -> dict[str, Any]:
    project = _project(project_id)
    content_bytes = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Document exceeds the 50 MB import limit")
    try:
        text = _extract_document(file.filename or "", content_bytes)
    except (ValueError, UnicodeDecodeError, KeyError, zipfile.BadZipFile, ET.ParseError) as error:
        raise HTTPException(422, f"Could not import document: {error}") from error
    merged = f"{project['content']}\n\n{text}".strip() if project["content"] else text
    return update_project(project_id, ProjectUpdate(content=merged))


@router.post("/projects/{project_id}/bible/extract")
def extract_bible(project_id: str) -> dict[str, Any]:
    project = _project(project_id)
    content = project["content"]
    names = sorted(set(re.findall(r"\b[A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,}){0,2}\b", content)))
    years = sorted(set(re.findall(r"\b(?:1[0-9]{3}|20[0-9]{2})\b", content)))
    words = Counter(re.findall(r"\b[\w'-]{4,}\b", content.lower()))
    frequent = sorted(word for word, count in words.items() if count >= 3 and not word.isdigit())
    bible = {
        "characters": [{"name": name, "notes": ""} for name in names[:200]],
        "timeline": [{"year": year, "event": ""} for year in years[:200]],
        "terms": [{"term": term, "preferred_form": term} for term in frequent[:200]],
        "locked": False,
    }
    with connect() as db:
        existing = db.execute("SELECT locked FROM bibles WHERE project_id=?", (project_id,)).fetchone()
        if existing and existing["locked"]:
            raise HTTPException(409, "Bible is locked; unlock it before re-extracting")
        db.execute(
            "INSERT INTO bibles (project_id,content_json,locked) VALUES (?,?,0) "
            "ON CONFLICT(project_id) DO UPDATE SET content_json=excluded.content_json, updated_at=CURRENT_TIMESTAMP",
            (project_id, json.dumps(bible, ensure_ascii=False)),
        )
    return bible


@router.get("/projects/{project_id}/bible")
def get_bible(project_id: str) -> dict[str, Any]:
    _project(project_id)
    with connect() as db:
        row = db.execute("SELECT content_json,locked FROM bibles WHERE project_id=?", (project_id,)).fetchone()
    return {"locked": bool(row["locked"]), "content": json.loads(row["content_json"])} if row else {"locked": False, "content": None}


@router.put("/projects/{project_id}/bible/lock")
def lock_bible(project_id: str, request: BibleLock) -> dict[str, bool]:
    _project(project_id)
    with connect() as db:
        row = db.execute("SELECT 1 FROM bibles WHERE project_id=?", (project_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Extract the bible before locking it")
        db.execute(
            "UPDATE bibles SET locked=?, updated_at=CURRENT_TIMESTAMP WHERE project_id=?",
            (int(request.locked), project_id),
        )
    return {"locked": request.locked}


@router.post("/projects/{project_id}/diff")
def compare_manuscript(project_id: str, revised_text: str) -> dict[str, Any]:
    original = _project(project_id)["content"].splitlines()
    revised = revised_text.splitlines()
    matcher = difflib.SequenceMatcher(a=original, b=revised)
    changes = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag != "equal":
            changes.append({
                "type": tag,
                "original_start": i1 + 1,
                "original": original[i1:i2],
                "revised_start": j1 + 1,
                "revised": revised[j1:j2],
            })
    return {"changes": changes, "unified_diff": "\n".join(difflib.unified_diff(original, revised, lineterm=""))}


@router.post("/projects/{project_id}/export/epub")
def export_epub(project_id: str) -> dict[str, Any]:
    project = _project(project_id)
    ensure_dirs()
    folder = OUTPUT_DIR / safe_name(project_id)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{safe_name(project['title'])}.epub"
    chapters = _chapter_markup(project["content"])
    opf_items = []
    spine = []
    chapters_html = []
    for index, (title, body) in enumerate(chapters, start=1):
        item_id = f"chapter-{index}"
        filename = f"{item_id}.xhtml"
        opf_items.append(f'<item id="{item_id}" href="{filename}" media-type="application/xhtml+xml"/>')
        spine.append(f'<itemref idref="{item_id}"/>')
        paragraphs = "".join(f"<p>{html.escape(line.strip())}</p>" for line in body.splitlines() if line.strip())
        chapters_html.append((filename, f'<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title>{html.escape(title)}</title></head><body><h1>{html.escape(title)}</h1>{paragraphs}</body></html>'))
    identifier = str(uuid.uuid4())
    package = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="book-id">'
        f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="book-id">{identifier}</dc:identifier>'
        f'<dc:title>{html.escape(project["title"])}</dc:title><dc:creator>{html.escape(project["author"])}</dc:creator>'
        f'<dc:language>{html.escape(project["language"])}</dc:language>'
        f'<meta property="dcterms:modified">{datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")}</meta></metadata>'
        f'<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>{"".join(opf_items)}</manifest>'
        f'<spine>{"".join(spine)}</spine></package>'
    )
    nav = '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><body><nav epub:type="toc"><ol>' + "".join(
        f'<li><a href="{filename}">{html.escape(title)}</a></li>' for (title, _), (filename, _) in zip(chapters, chapters_html)
    ) + "</ol></nav></body></html>"
    with zipfile.ZipFile(target, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        archive.writestr("META-INF/container.xml", '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        archive.writestr("OEBPS/content.opf", package)
        archive.writestr("OEBPS/nav.xhtml", nav)
        for filename, markup in chapters_html:
            archive.writestr(f"OEBPS/{filename}", markup)
    epubcheck = shutil.which("epubcheck")
    validation = "not-installed"
    if epubcheck:
        check = subprocess.run([epubcheck, str(target)], capture_output=True, text=True, timeout=120, check=False)
        validation = "passed" if check.returncode == 0 else "failed"
        if check.returncode:
            return {"path": str(target), "validation": validation, "details": (check.stdout + check.stderr)[-5000:]}
    return {"path": str(target), "validation": validation}


@router.post("/projects/{project_id}/export/pdf")
def export_pdf(project_id: str, trim_width_in: float = 6, trim_height_in: float = 9, gutter_in: float = 0.7) -> dict[str, str]:
    project = _project(project_id)
    if not (4 <= trim_width_in <= 12 and 6 <= trim_height_in <= 15 and 0.4 <= gutter_in <= 2):
        raise HTTPException(422, "Trim size or gutter is outside supported bounds")
    ensure_dirs()
    folder = OUTPUT_DIR / safe_name(project_id)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{safe_name(project['title'])}.pdf"
    styles = getSampleStyleSheet()
    story = [Paragraph(html.escape(project["title"]), styles["Title"]), Paragraph(html.escape(project["author"]), styles["Normal"]), PageBreak()]
    for title, body in _chapter_markup(project["content"]):
        story.append(Paragraph(html.escape(title), styles["Heading1"]))
        story.extend(_paragraphs(body))
        story.append(PageBreak())
    document = SimpleDocTemplate(
        str(target),
        pagesize=(trim_width_in * inch, trim_height_in * inch),
        rightMargin=0.55 * rl_inch,
        leftMargin=gutter_in * rl_inch,
        topMargin=0.7 * rl_inch,
        bottomMargin=0.7 * rl_inch,
        title=project["title"],
        author=project["author"],
    )
    document.build(story)
    return {"path": str(target), "format": "PDF", "trim": f"{trim_width_in}x{trim_height_in} in", "gutter_in": str(gutter_in)}


def isbn_valid(isbn: str) -> bool:
    if not re.fullmatch(r"\d{13}", isbn):
        return False
    total = sum(int(digit) * (1 if index % 2 == 0 else 3) for index, digit in enumerate(isbn[:12]))
    return (10 - total % 10) % 10 == int(isbn[-1])


def isbn_svg(isbn: str) -> str:
    if not isbn_valid(isbn):
        raise HTTPException(422, "ISBN must be a valid ISBN-13 checksum")
    left = [
        "0001101","0011001","0010011","0111101","0100011","0110001","0101111","0111011","0110111","0001011"
    ]
    right = [
        "1110010","1100110","1101100","1000010","1011100","1001110","1010000","1000100","1001000","1110100"
    ]
    parity = ["LLLLLL","LLGLGG","LLGGLG","LLGGGL","LGLLGG","LGGLLG","LGGGLL","LGLGLG","LGLGGL","LGGLGL"]
    first = int(isbn[0])
    bits = "101"
    for digit, kind in zip(isbn[1:7], parity[first]):
        bits += (left if kind == "L" else [
            "0100111","0110011","0011011","0100001","0011101","0111001","0000101","0010001","0001001","0010111"
        ])[int(digit)]
    bits += "01010"
    bits += "".join(right[int(digit)] for digit in isbn[7:])
    bits += "101"
    rects = []
    for index, bit in enumerate(bits):
        if bit == "1":
            rects.append(f'<rect x="{index + 10}" y="0" width="1" height="70"/>')
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="150" height="100" viewBox="0 0 115 100"><g fill="#000">{"".join(rects)}</g><text x="57" y="92" text-anchor="middle" font-family="monospace" font-size="9">{isbn}</text></svg>'


@router.post("/cover/calculate")
def calculate_cover(request: CoverRequest) -> dict[str, Any]:
    if request.isbn and not isbn_valid(request.isbn):
        raise HTTPException(422, "ISBN must be a valid ISBN-13 checksum")
    spine_per_page = 0.002252 if request.paper == "cream" else 0.002252 * 0.95
    spine = request.page_count * spine_per_page
    return {
        "spine_width_in": round(spine, 4),
        "cover_width_in": round(request.trim_width_in * 2 + spine + request.bleed_in * 2, 4),
        "cover_height_in": round(request.trim_height_in + request.bleed_in * 2, 4),
        "bleed_in": request.bleed_in,
        "barcode_svg": isbn_svg(request.isbn) if request.isbn else None,
    }


@router.post("/projects/{project_id}/translate")
async def translate_project(project_id: str, request: TranslationRequest) -> dict[str, Any]:
    project = _project(project_id)
    with connect() as db:
        bible = db.execute("SELECT content_json,locked FROM bibles WHERE project_id=?", (project_id,)).fetchone()
    glossary = json.loads(bible["content_json"]).get("terms", []) if bible and bible["locked"] else []
    glossary_text = "\n".join(f"{item['term']} => {item['preferred_form']}" for item in glossary)
    with connect() as db:
        route = db.execute("SELECT engine,model FROM model_routes WHERE task='translation'").fetchone()
    provider = request.provider or (route["engine"] if route else "ollama")
    model = request.model or (route["model"] if route else "qwen2.5:7b")
    allowed = {"ollama", "openai", "groq", "openrouter", "anthropic", "google", "deepl"}
    if provider not in allowed:
        raise HTTPException(400, f"Translation engine '{provider}' is not currently supported")
    token = None
    if provider != "ollama":
        try:
            token = keyring.get_password(KEYRING_SERVICE, provider)
        except keyring.errors.KeyringError as error:
            raise HTTPException(503, f"OS keychain is unavailable: {error}") from error
        if not token:
            raise HTTPException(400, f"No key configured for provider '{provider}'")

    chunks: list[str] = []
    current = ""
    for paragraph in project["content"].splitlines(keepends=True):
        while len(paragraph) > 7000:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(paragraph[:7000])
            paragraph = paragraph[7000:]
        if current and len(current) + len(paragraph) > 7000:
            chunks.append(current)
            current = ""
        current += paragraph
    if current:
        chunks.append(current)
    if not chunks:
        return {"translated_text": "", "source_language": project["language"], "target_language": request.target_language}

    translated: list[str] = []
    if provider == "deepl":
        endpoint = request.base_url or "https://api-free.deepl.com/v2/translate"
        headers = {"Authorization": f"DeepL-Auth-Key {token}"}
    elif provider == "anthropic":
        endpoint = request.base_url or "https://api.anthropic.com/v1/messages"
        headers = {"x-api-key": token or "", "anthropic-version": "2023-06-01"}
    elif provider == "google":
        endpoint = request.base_url or f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        headers = {"x-goog-api-key": token or ""}
    else:
        defaults = {
            "openai": "https://api.openai.com/v1",
            "groq": "https://api.groq.com/openai/v1",
            "openrouter": "https://openrouter.ai/api/v1",
        }
        endpoint = (request.base_url or defaults[provider]).rstrip("/") + "/chat/completions"
        headers = {"Authorization": f"Bearer {token}"}
    try:
        async with httpx.AsyncClient(timeout=600) as client:
            for chunk in chunks:
                prompt = (
                    f"Translate this book excerpt into {request.target_language}. Preserve paragraph breaks, "
                    "headings, names, and style. Do not add commentary. Apply the glossary consistently:\n"
                    f"{glossary_text or '(no glossary)'}\n\n{chunk}"
                )
                if provider == "ollama":
                    response = await client.post(
                        (request.base_url or "http://127.0.0.1:11434").rstrip("/") + "/api/generate",
                        json={"model": model, "prompt": prompt, "stream": False},
                    )
                elif provider == "deepl":
                    target = request.target_language.strip().lower()
                    target_code = {
                        "english": "EN", "german": "DE", "french": "FR", "spanish": "ES",
                        "italian": "IT", "portuguese": "PT", "dutch": "NL", "polish": "PL",
                        "hebrew": "HE", "japanese": "JA", "chinese": "ZH",
                    }.get(target, request.target_language[:2].upper())
                    response = await client.post(
                        endpoint,
                        data={"text": chunk, "target_lang": target_code},
                        headers=headers,
                    )
                elif provider == "anthropic":
                    response = await client.post(
                        endpoint,
                        json={"model": model, "max_tokens": 8192, "messages": [{"role": "user", "content": prompt}]},
                        headers=headers,
                    )
                elif provider == "google":
                    response = await client.post(
                        endpoint,
                        json={"contents": [{"parts": [{"text": prompt}]}]},
                        headers=headers,
                    )
                else:
                    response = await client.post(
                        endpoint,
                        json={"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0.2},
                        headers=headers,
                    )
                response.raise_for_status()
                result = response.json()
                if provider == "ollama":
                    translated.append(result["response"])
                elif provider == "deepl":
                    translated.append(result["translations"][0]["text"])
                elif provider == "anthropic":
                    translated.append("".join(item.get("text", "") for item in result.get("content", [])))
                elif provider == "google":
                    translated.append("".join(
                        part.get("text", "")
                        for part in result["candidates"][0]["content"]["parts"]
                    ))
                else:
                    translated.append(result["choices"][0]["message"]["content"])
    except httpx.HTTPError as error:
        raise HTTPException(502, f"Translation provider request failed: {error}") from error
    except (KeyError, IndexError, TypeError) as error:
        raise HTTPException(502, f"Translation provider returned an unsupported response: {error}") from error
    return {
        "translated_text": "\n".join(translated),
        "source_language": project["language"],
        "target_language": request.target_language,
        "chunks": len(chunks),
    }


@router.post("/projects/{project_id}/audiobook")
def make_audiobook(project_id: str, request: AudioRequest) -> dict[str, Any]:
    project = _project(project_id)
    piper = shutil.which(request.piper_executable) or (request.piper_executable if Path(request.piper_executable).is_file() else None)
    ffmpeg = shutil.which(request.ffmpeg_executable) or (request.ffmpeg_executable if Path(request.ffmpeg_executable).is_file() else None)
    if not piper or not ffmpeg:
        raise HTTPException(424, "Install Piper and ffmpeg locally, then configure their executable paths")
    voice = Path(request.voice_model).expanduser().resolve()
    if not voice.is_file():
        raise HTTPException(422, "Piper voice model file does not exist")
    folder = OUTPUT_DIR / safe_name(project_id) / "audio"
    folder.mkdir(parents=True, exist_ok=True)
    wav_files = []
    for index, (title, body) in enumerate(_chapter_markup(project["content"]), start=1):
        audio_path = folder / f"chapter-{index:03d}.wav"
        result = subprocess.run(
            [str(piper), "--model", str(voice), "--output_file", str(audio_path)],
            input=f"{title}\n\n{body}",
            text=True,
            capture_output=True,
            timeout=1800,
            check=False,
        )
        if result.returncode:
            raise HTTPException(500, f"Piper failed for chapter {index}: {result.stderr[-1500:]}")
        wav_files.append(audio_path)
    concat_file = folder / "chapters.txt"
    concat_file.write_text("".join(f"file '{path.as_posix()}'\n" for path in wav_files), encoding="utf-8")
    output = OUTPUT_DIR / safe_name(project_id) / f"{safe_name(project['title'])}.m4b"
    chapter_metadata = folder / "chapters.ffmeta"
    try:
        import wave
        offset_ms = 0
        lines = [";FFMETADATA1", f"title={_ffmetadata_escape(project['title'])}", ";FFMETADATA_CHAPTERS"]
        for index, ((title, _), path) in enumerate(zip(_chapter_markup(project["content"]), wav_files), start=1):
            with wave.open(str(path), "rb") as audio:
                duration = audio.getnframes() / audio.getframerate()
            end_ms = offset_ms + max(1, round(duration * 1000))
            lines.extend([
                "[CHAPTER]", "TIMEBASE=1/1000", f"START={offset_ms}", f"END={end_ms}",
                f"title={_ffmetadata_escape(title or f'Chapter {index}')}",
            ])
            offset_ms = end_ms
        chapter_metadata.write_text("\n".join(lines), encoding="utf-8")
    except (OSError, wave.Error, ZeroDivisionError) as error:
        raise HTTPException(500, f"Could not read generated chapter audio: {error}") from error
    result = subprocess.run(
        [
            str(ffmpeg), "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
            "-f", "ffmetadata", "-i", str(chapter_metadata), "-map", "0:a", "-map_metadata", "1",
            "-map_chapters", "1", "-vn", "-c:a", "aac", "-b:a", "96k", str(output),
        ],
        capture_output=True,
        text=True,
        timeout=3600,
        check=False,
    )
    if result.returncode:
        raise HTTPException(500, f"ffmpeg failed to create M4B: {result.stderr[-2000:]}")
    return {"path": str(output), "chapters": len(wav_files), "format": "m4b", "chapter_metadata": "embedded"}


def _ffmetadata_escape(value: str) -> str:
    return re.sub(r"([\\=;#])", r"\\\1", value.replace("\n", " "))


@router.post("/projects/{project_id}/distribution-package")
def distribution_package(project_id: str, request: DistributionRequest) -> dict[str, str]:
    project = _project(project_id)
    if request.isbn and not isbn_valid(request.isbn):
        raise HTTPException(422, "ISBN must be a valid ISBN-13 checksum")
    folder = OUTPUT_DIR / safe_name(project_id)
    folder.mkdir(parents=True, exist_ok=True)
    epub_path = folder / f"{safe_name(project['title'])}.epub"
    if not epub_path.exists():
        export_epub(project_id)
    metadata = {
        "title": project["title"], "author": project["author"], "language": project["language"],
        "isbn": request.isbn, "description": request.description, "keywords": request.keywords,
        "prepared_for": ["Amazon KDP", "Draft2Digital", "Google Play Books", "INaudio"],
        "note": "Upload files and enter metadata in each distributor's portal; no automatic platform upload is performed.",
    }
    metadata_path = folder / "metadata.json"
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    package = folder / f"{safe_name(project['title'])}-distribution.zip"
    with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(epub_path, epub_path.name)
        archive.write(metadata_path, metadata_path.name)
        if request.cover_path:
            cover = Path(request.cover_path).expanduser().resolve()
            if not cover.is_file():
                raise HTTPException(404, "Cover file not found")
            archive.write(cover, f"cover{cover.suffix.lower()}")
    return {"path": str(package), "metadata_path": str(metadata_path)}


@router.post("/sales/import")
async def import_sales(file: UploadFile = File(...), project_id: str | None = None) -> dict[str, Any]:
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "CSV exceeds the 50 MB import limit")
    try:
        rows = list(csv.DictReader(data.decode("utf-8-sig").splitlines()))
    except (UnicodeDecodeError, csv.Error) as error:
        raise HTTPException(422, f"Could not read sales CSV: {error}") from error
    inserted = 0
    with connect() as db:
        for row in rows:
            lowered = {key.strip().lower(): value.strip() for key, value in row.items() if key}
            date = lowered.get("date") or lowered.get("sale date") or lowered.get("order date")
            revenue_raw = lowered.get("revenue") or lowered.get("royalties") or lowered.get("amount")
            units_raw = lowered.get("units") or lowered.get("quantity") or "0"
            try:
                revenue = float((revenue_raw or "0").replace(",", "").replace("$", ""))
                units = float(units_raw.replace(",", ""))
            except ValueError:
                continue
            db.execute(
                "INSERT INTO sales (project_id,source,date,units,revenue,currency) VALUES (?,?,?,?,?,?)",
                (project_id, lowered.get("source", "imported"), date, units, revenue, lowered.get("currency")),
            )
            inserted += 1
    return {"imported_rows": inserted, "skipped_rows": len(rows) - inserted}


@router.get("/sales")
def sales_dashboard(project_id: str | None = None) -> dict[str, Any]:
    with connect() as db:
        if project_id:
            rows = db.execute(
                "SELECT source, SUM(units) AS units, SUM(revenue) AS revenue, currency FROM sales WHERE project_id=? GROUP BY source,currency",
                (project_id,),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT source, SUM(units) AS units, SUM(revenue) AS revenue, currency FROM sales GROUP BY source,currency"
            ).fetchall()
    return {"totals": [dict(row) for row in rows]}
