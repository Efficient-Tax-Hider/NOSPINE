import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import {
  AudioLines, BookOpen, Boxes, ChartNoAxesCombined, ChevronDown, CircleHelp, Cloud,
  Command, FileOutput, FileText, Gauge, Github, KeyRound, LayoutDashboard, Library,
  LoaderCircle, LockKeyhole, Plus, Search, Settings2, ShieldCheck, Sparkles, Upload,
  WandSparkles,
} from "lucide-react";

const API = import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8765";

type Project = { id: string; title: string; author: string; language: string; content?: string };
type Hardware = { processor: string; ram_total_gb: number; disk_free_gb: number; accelerator: string; recommendation: string };
type ModelRoute = { task: string; engine: string; model: string };
type Module =
  | "overview" | "manuscript" | "layout" | "cover" | "translation" | "audio"
  | "distribution" | "models" | "plugins" | "connections";

const groups: { title: string; items: { id: Module; label: string; icon: typeof BookOpen }[] }[] = [
  { title: "WORKSPACE", items: [
    { id: "overview", label: "Overview", icon: LayoutDashboard },
    { id: "manuscript", label: "Manuscript", icon: BookOpen },
    { id: "layout", label: "Layout & export", icon: FileOutput },
    { id: "cover", label: "Cover studio", icon: Boxes },
    { id: "translation", label: "Translation", icon: WandSparkles },
    { id: "audio", label: "Audiobook", icon: AudioLines },
    { id: "distribution", label: "Distribution", icon: ChartNoAxesCombined },
  ] },
  { title: "LOCAL INFRASTRUCTURE", items: [
    { id: "models", label: "Models & hardware", icon: Gauge },
    { id: "plugins", label: "GitHub plugins", icon: Github },
    { id: "connections", label: "API connections", icon: KeyRound },
  ] },
];

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  headers.set("X-Nospine-Client", "nospine-desktop");
  const response = await fetch(`${API}${path}`, { ...init, headers });
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`;
    try { message = (await response.json()).detail ?? message; } catch { /* use HTTP status */ }
    throw new Error(message);
  }
  return response.json() as Promise<T>;
}

function App() {
  const [module, setModule] = useState<Module>("overview");
  const [projects, setProjects] = useState<Project[]>([]);
  const [activeId, setActiveId] = useState("");
  const [project, setProject] = useState<Project | null>(null);
  const [hardware, setHardware] = useState<Hardware | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const refreshProjects = useCallback(async () => {
    try {
      const list = await api<Project[]>("/api/projects");
      setProjects(list);
      if (!activeId && list[0]) setActiveId(list[0].id);
      if (activeId && list.some((item) => item.id === activeId)) setProject(await api<Project>(`/api/projects/${activeId}`));
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not reach the local API"); }
  }, [activeId]);

  useEffect(() => {
    let mounted = true;
    const initialize = async () => {
      for (let attempt = 0; attempt < 12 && mounted; attempt += 1) {
        try {
          const [list, report] = await Promise.all([
            api<Project[]>("/api/projects"),
            api<Hardware>("/api/hardware"),
          ]);
          if (!mounted) return;
          setProjects(list);
          setHardware(report);
          setActiveId((current) => current || list[0]?.id || "");
          setError("");
          return;
        } catch {
          await new Promise((resolve) => window.setTimeout(resolve, 750));
        }
      }
      if (mounted) setError("The local NOSPINE service is not responding. Restart the desktop app and try again.");
    };
    void initialize();
    return () => { mounted = false; };
  }, []);

  useEffect(() => {
    if (!activeId) { setProject(null); return; }
    api<Project>(`/api/projects/${activeId}`).then(setProject).catch((reason) => {
      setError(reason instanceof Error ? reason.message : "Could not load book");
    });
  }, [activeId]);

  useEffect(() => {
    const navigate = (event: Event) => setModule((event as CustomEvent<Module>).detail);
    window.addEventListener("nospine-navigate", navigate);
    return () => window.removeEventListener("nospine-navigate", navigate);
  }, []);

  const activeProject = useMemo(() => projects.find((item) => item.id === activeId), [projects, activeId]);
  const run = async (action: () => Promise<unknown>, success: string) => {
    setBusy(true); setError(""); setNotice("");
    try { await action(); setNotice(success); await refreshProjects(); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Action failed"); }
    finally { setBusy(false); }
  };
  const createProject = async () => {
    const title = window.prompt("Book title");
    if (!title?.trim()) return;
    const author = window.prompt("Author name", "") ?? "";
    const language = window.prompt("Primary language code (for example: he, en)", "he");
    if (!language?.trim()) return;
    try {
      const result = await api<Project>("/api/projects", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: title.trim(), author: author.trim(), language: language.trim() }),
      });
      setProjects((current) => [result, ...current]); setActiveId(result.id); setProject(result); setModule("manuscript");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not create book"); }
  };

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand"><div className="brand-mark">N</div><div><strong>NOSPINE</strong><span>LOCAL PUBLISHING STUDIO</span></div></div>
        <button className="book-switcher" onClick={() => projects.length && setActiveId(projects[(projects.findIndex((item) => item.id === activeId) + 1) % projects.length].id)}>
          <div className="book-cover-mini"><BookOpen size={16} /></div>
          <div className="book-switch-copy"><span>ACTIVE BOOK</span><strong>{activeProject?.title ?? "Choose a project"}</strong></div>
          <ChevronDown size={15} />
        </button>
        <nav className="side-nav" aria-label="Main navigation">
          {groups.map((group) => <div className="nav-group" key={group.title}>
            <p className="nav-heading">{group.title}</p>
            {group.items.map(({ id, label, icon: Icon }) => (
              <button key={id} className={`nav-link ${module === id ? "active" : ""}`} onClick={() => setModule(id)}>
                <Icon size={17} strokeWidth={1.8} /><span>{label}</span>
                {id === "models" && <span className="nav-dot" aria-label="Local" />}
              </button>
            ))}
          </div>)}
        </nav>
        <div className="sidebar-bottom">
          <div className="privacy-card"><ShieldCheck size={17} /><div><strong>Your work stays here</strong><span>Local storage · no NOSPINE cloud</span></div></div>
          <button className="nav-link" onClick={() => setModule("connections")}><Settings2 size={17} /><span>Settings & keys</span></button>
          <div className="profile"><div className="avatar">NS</div><div><strong>Local workspace</strong><span>Personal edition</span></div><CircleHelp size={17} /></div>
        </div>
      </aside>
      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumb"><span>Workspace</span><span className="crumb-slash">/</span><strong>{groups.flatMap((group) => group.items).find((item) => item.id === module)?.label ?? "Overview"}</strong></div>
          <div className="top-actions">
            <span className="local-pill"><span /> LOCAL ONLY</span>
            <button className="icon-button" aria-label="Search"><Search size={18} /></button>
            <button className="icon-button" aria-label="Commands"><Command size={18} /></button>
            <div className="avatar avatar-small">NS</div>
          </div>
        </header>
        <div className="page-scroll">
          {error && <div className="alert error-alert" role="alert">{error}<button onClick={() => setError("")}>Dismiss</button></div>}
          {notice && <div className="alert success-alert" role="status">{notice}<button onClick={() => setNotice("")}>Dismiss</button></div>}
          {module === "overview" && <Overview project={project} projects={projects} hardware={hardware} onOpen={setModule} onCreate={createProject} />}
          {module === "manuscript" && <Manuscript project={project} busy={busy} run={run} onRefresh={refreshProjects} />}
          {module === "layout" && <Layout project={project} busy={busy} run={run} />}
          {module === "cover" && <Cover busy={busy} run={run} />}
          {module === "translation" && <Translation project={project} busy={busy} run={run} />}
          {module === "audio" && <AudioModule project={project} busy={busy} run={run} />}
          {module === "distribution" && <Distribution project={project} busy={busy} run={run} />}
          {module === "models" && <Models hardware={hardware} busy={busy} run={run} />}
          {module === "plugins" && <Plugins busy={busy} run={run} />}
          {module === "connections" && <Connections busy={busy} run={run} />}
          <footer className="page-footer"><span>NOSPINE DESKTOP <span className="footer-version">v0.1.0</span></span><span>Local-first by design <span className="footer-spark">✳</span></span></footer>
        </div>
      </main>
    </div>
  );
}

function PageTitle({ eyebrow, title, description, action }: { eyebrow: string; title: string; description: string; action?: ReactNode }) {
  return <div className="page-title"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{description}</p></div>{action}</div>;
}

function Overview({ project, projects, hardware, onOpen, onCreate }: {
  project: Project | null; projects: Project[]; hardware: Hardware | null; onOpen: (module: Module) => void; onCreate: () => void;
}) {
  const words = project?.content?.trim().split(/\s+/).filter(Boolean).length ?? 0;
  return <div className="page-content">
    <PageTitle eyebrow="YOUR DESK, YOUR BOOKS" title="Good morning, writer." description="A quiet workspace for taking a manuscript all the way to publication." action={<button className="button button-primary" onClick={onCreate}><Plus size={17} /> New book</button>} />
    <section className="hero-card">
      <div className="hero-copy"><div className="hero-kicker"><span className="status-pulse" /> YOUR STUDIO IS READY</div><h2>Make room for<br /><em>the story.</em></h2>
        <p>Write, refine, design, and prepare your book for the world — with your files staying on this computer.</p>
        <button className="button button-light" onClick={() => onOpen(project ? "manuscript" : "models")}>{project ? "Continue your manuscript" : "Set up your studio"} <span>↗</span></button>
      </div>
      <div className="hero-art" aria-hidden="true"><div className="art-glow" /><div className="book-art back" /><div className="book-art front"><span>N</span><i>THE ART<br />OF BEGINNING</i><small>A NOVEL</small></div><div className="art-spark spark-one">✳</div><div className="art-spark spark-two">✦</div></div>
      <div className="hero-caption"><span><span className="caption-dot" /> PRIVATE BY DEFAULT</span><span>NO ACCOUNT REQUIRED</span></div>
    </section>
    <div className="section-heading"><div><div className="eyebrow">IN PROGRESS</div><h2>Your bookshelf</h2></div><button className="text-button" onClick={onCreate}><Plus size={15} /> Add a book</button></div>
    {projects.length === 0 ? <div className="empty-card"><Library size={23} /><strong>Your bookshelf is waiting.</strong><span>Create your first book to start a local project.</span><button className="button button-outline" onClick={onCreate}>Create a book <Plus size={15} /></button></div> :
      <div className="book-grid">{projects.slice(0, 3).map((item, index) => <button className="project-card" key={item.id} onClick={() => onOpen("manuscript")}>
        <div className={`project-cover cover-tone-${index % 3}`}><span className="cover-topline">A WORK IN PROGRESS</span><BookOpen size={24} strokeWidth={1.2} /><strong>{item.title}</strong><small>{item.author || "Untitled author"}</small></div>
        <div className="project-card-meta"><strong>{item.title}</strong><span>{item.id === project?.id ? `${words.toLocaleString()} words` : "Open manuscript"} <span>↗</span></span></div>
      </button>)}</div>}
    <div className="section-heading tools-heading"><div><div className="eyebrow">BUILT FOR THE WHOLE JOURNEY</div><h2>Publishing, in your hands</h2></div><span className="muted-count">6 LOCAL WORKFLOWS</span></div>
    <div className="workflow-grid">
      {[
        { n: "01", name: "Manuscript & bible", desc: "Refine your voice and keep details consistent.", icon: FileText, key: "manuscript" as Module },
        { n: "02", name: "Book design", desc: "Prepare print and digital-ready interiors.", icon: Boxes, key: "layout" as Module },
        { n: "03", name: "Cover & ISBN", desc: "Calculate your spine and prepare artwork.", icon: Sparkles, key: "cover" as Module },
        { n: "04", name: "Translation", desc: "Carry your story into another language.", icon: WandSparkles, key: "translation" as Module },
        { n: "05", name: "Audiobook", desc: "Create narration with your local voice engine.", icon: AudioLines, key: "audio" as Module },
        { n: "06", name: "Distribution", desc: "Package files and keep sales reports close.", icon: Cloud, key: "distribution" as Module },
      ].map(({ n, name, desc, icon: Icon, key }) => <button className="workflow-card" key={n} onClick={() => onOpen(key)}><span className="workflow-number">{n}</span><Icon size={19} /><strong>{name}</strong><span>{desc}</span><span className="card-arrow">↗</span></button>)}
    </div>
    <section className="hardware-strip"><div className="hardware-icon"><Gauge size={18} /></div><div className="hardware-main"><strong>Your computer, your AI</strong><span>{hardware ? `${hardware.accelerator} · ${hardware.ram_total_gb} GB memory` : "Checking local hardware…"}</span></div><div className="hardware-recommend"><span>MODEL FIT</span><strong>{hardware?.recommendation ?? "Detecting…"}</strong></div><button className="text-button" onClick={() => onOpen("models")}>Manage models <span>→</span></button></section>
  </div>;
}

function ModuleHeader({ title, subtitle, project }: { title: string; subtitle: string; project: Project | null }) {
  return <PageTitle eyebrow={project?.title.toUpperCase() ?? "LOCAL WORKSPACE"} title={title} description={subtitle} />;
}

function Manuscript({ project, busy, run, onRefresh }: { project: Project | null; busy: boolean; run: (action: () => Promise<unknown>, success: string) => Promise<void>; onRefresh: () => Promise<void> }) {
  const [text, setText] = useState(project?.content ?? "");
  const [diffText, setDiffText] = useState("");
  const [result, setResult] = useState("");
  const [locked, setLocked] = useState(false);
  useEffect(() => { setText(project?.content ?? ""); }, [project?.id, project?.content]);
  useEffect(() => {
    if (!project) return;
    api<{ locked: boolean }>(`/api/projects/${project.id}/bible`).then((data) => setLocked(data.locked)).catch(() => setLocked(false));
  }, [project?.id]);
  if (!project) return <EmptyProject />;
  const save = () => run(async () => { await api(`/api/projects/${project.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ content: text }) }); await onRefresh(); }, "Manuscript saved locally");
  const importFile = (file?: File) => file && run(async () => {
    const data = new FormData(); data.append("file", file);
    await api(`/api/projects/${project.id}/import`, { method: "POST", body: data });
    const latest = await api<Project>(`/api/projects/${project.id}`); setText(latest.content ?? ""); await onRefresh();
  }, "Document imported");
  return <div className="page-content">
    <ModuleHeader project={project} title="Manuscript room" subtitle="Write, import, and protect the details that make your story yours." />
    <div className="editor-toolbar"><div className="editor-tabs"><span className="editor-tab active"><FileText size={15} /> Draft</span><span className="editor-tab"><BookOpen size={15} /> Character bible</span></div>
      <label className="button button-outline file-button"><Upload size={15} /> Import document<input type="file" accept=".docx,.pdf,.md,.txt,.epub" onChange={(event) => importFile(event.target.files?.[0])} /></label>
      <button className="button button-primary" disabled={busy} onClick={() => void save()}>{busy ? <LoaderCircle className="spin" size={15} /> : null} Save draft</button>
    </div>
    <section className="editor-card"><div className="editor-info"><span className="live-dot" /> SAVED ON THIS DEVICE <span className="editor-divider">·</span> {text.trim() ? text.trim().split(/\s+/).length.toLocaleString() : 0} WORDS <span className="editor-divider">·</span> {project.language.toUpperCase()}</div>
      <input className="title-input" value={project.title} aria-label="Book title" readOnly />
      <textarea className="manuscript-input" value={text} onChange={(event) => setText(event.target.value)} placeholder="Start writing here, or import an existing manuscript…" />
    </section>
    <div className="subsection-title"><div><div className="eyebrow">CONSISTENCY COMPANION</div><h2>Character & style bible</h2></div><button className="button button-outline" onClick={() => void run(async () => { const data = await api<{ locked: boolean }> (`/api/projects/${project.id}/bible`); if (data.locked) throw new Error("Unlock the current bible before extracting a new one"); await api(`/api/projects/${project.id}/bible/extract`, { method: "POST" }); }, "Bible extracted from the current manuscript")}><Sparkles size={15} /> Extract from manuscript</button></div>
    <div className="bible-panel"><div className="bible-copy"><LockKeyhole size={18} /><div><strong>Keep names, terms, and timeline in sync</strong><span>Review extracted details, then lock the bible before editing or translating.</span></div></div>
      <button className={`button ${locked ? "button-primary" : "button-outline"}`} onClick={() => void run(async () => {
        const current = await api<{ locked: boolean; content: unknown }>(`/api/projects/${project.id}/bible`);
        if (!current.content) throw new Error("Extract a bible before locking it");
        const next = !current.locked; await api(`/api/projects/${project.id}/bible/lock`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ locked: next }) }); setLocked(next);
      }, locked ? "Bible unlocked" : "Bible locked")}>{locked ? <LockKeyhole size={15} /> : <LockKeyhole size={15} />} {locked ? "Unlock bible" : "Lock approved bible"}</button></div>
    <div className="subsection-title"><div><div className="eyebrow">EDITORIAL REVIEW</div><h2>Compare revisions</h2></div></div>
    <div className="two-column"><textarea className="field textarea" value={diffText} onChange={(event) => setDiffText(event.target.value)} placeholder="Paste a revised passage to compare paragraph by paragraph…" />
      <button className="button button-outline align-start" onClick={() => void run(async () => { const response = await api<{ unified_diff: string }>(`/api/projects/${project.id}/diff?revised_text=${encodeURIComponent(diffText)}`, { method: "POST" }); setResult(response.unified_diff || "No changes found."); }, "Revision comparison ready")}>Compare revisions</button></div>
    {result && <pre className="result-box">{result}</pre>}
  </div>;
}

function Layout({ project, busy, run }: { project: Project | null; busy: boolean; run: (action: () => Promise<unknown>, success: string) => Promise<void> }) {
  const [exportResult, setExportResult] = useState("");
  if (!project) return <EmptyProject />;
  return <div className="page-content"><ModuleHeader project={project} title="Layout & export" subtitle="Shape the reading experience, then make an ebook or print interior on this computer." />
    <div className="export-grid"><div className="export-card"><div className="export-icon epub"><BookOpen size={19} /></div><span className="eyebrow">DIGITAL EDITION</span><h2>EPUB 3.0</h2><p>Reflowable chapters, navigation and metadata for ebook platforms.</p><button className="button button-primary" disabled={busy} onClick={() => void run(async () => { const data = await api<{ path: string; validation: string }>(`/api/projects/${project.id}/export/epub`, { method: "POST" }); setExportResult(`${data.path} · EPUBCheck ${data.validation}`); }, "EPUB export complete")}>Export EPUB <span>→</span></button></div>
      <div className="export-card"><div className="export-icon pdf"><FileOutput size={19} /></div><span className="eyebrow">PRINT INTERIOR</span><h2>Print-ready PDF</h2><p>Set trim size and gutter for common paperback dimensions.</p><label className="field-label">Trim size<select className="field" id="trim-size"><option value="6x9">6 × 9 in — Trade</option><option value="5.5x8.5">5.5 × 8.5 in — Digest</option><option value="5x8">5 × 8 in — Pocket</option></select></label><button className="button button-primary" disabled={busy} onClick={() => void run(async () => { const [width, height] = (document.getElementById("trim-size") as HTMLSelectElement).value.split("x").map(Number); const data = await api<{ path: string }>(`/api/projects/${project.id}/export/pdf?trim_width_in=${width}&trim_height_in=${height}`, { method: "POST" }); setExportResult(data.path); }, "PDF export complete")}>Export PDF <span>→</span></button></div></div>
    {exportResult && <pre className="result-box">{exportResult}</pre>}<div className="notice-card"><ShieldCheck size={18} /><span><strong>Local rendering.</strong> PDF output is generated locally. For professional print submission, verify fonts, pagination, bleed, and the printer's latest template before uploading.</span></div>
  </div>;
}

function Cover({ busy, run }: { busy: boolean; run: (action: () => Promise<unknown>, success: string) => Promise<void> }) {
  const [pageCount, setPageCount] = useState(250); const [isbn, setIsbn] = useState(""); const [dimensions, setDimensions] = useState(""); const [trim, setTrim] = useState("6x9");
  return <div className="page-content"><PageTitle eyebrow="COVER STUDIO" title="Build the outside." description="Calculate a print-wrap cover from your trim size, paper stock, and page count." />
    <div className="cover-layout"><section className="form-card"><div className="eyebrow">PRINT SPECIFICATIONS</div><h2>Cover dimensions</h2><div className="field-grid">
      <label className="field-label">Page count<input className="field" type="number" min="1" value={pageCount} onChange={(event) => setPageCount(Number(event.target.value))} /></label>
      <label className="field-label">Trim size<select className="field" value={trim} onChange={(event) => setTrim(event.target.value)}><option value="6x9">6 × 9 in</option><option value="5.5x8.5">5.5 × 8.5 in</option><option value="5x8">5 × 8 in</option></select></label>
      <label className="field-label">Paper stock<select className="field" id="paper-stock"><option value="cream">Cream</option><option value="white">White</option></select></label>
      <label className="field-label">ISBN-13 (optional)<input className="field" value={isbn} onChange={(event) => setIsbn(event.target.value)} placeholder="9780306406157" /></label>
    </div><button className="button button-primary" disabled={busy} onClick={() => void run(async () => { const [width, height] = trim.split("x").map(Number); const data = await api<{ cover_width_in: number; cover_height_in: number; spine_width_in: number; barcode_svg?: string }>("/api/cover/calculate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ page_count: pageCount, trim_width_in: width, trim_height_in: height, paper: (document.getElementById("paper-stock") as HTMLSelectElement).value, isbn: isbn || null }) }); setDimensions(`${data.cover_width_in} × ${data.cover_height_in} in · spine ${data.spine_width_in} in${data.barcode_svg ? " · barcode ready" : ""}`); }, "Cover calculations ready")}>Calculate wrap <span>→</span></button></section>
      <section className="cover-preview"><div className="eyebrow">PRINT WRAP PREVIEW</div><div className="wrap-diagram"><div className="wrap-back"><span>BACK</span><i>Synopsis and<br />author bio</i></div><div className="wrap-spine" /><div className="wrap-front"><span>FRONT COVER</span><strong>YOUR<br />STORY</strong><small>AUTHOR NAME</small></div></div>{dimensions && <div className="dimensions-result"><strong>{dimensions}</strong><span>Includes 0.125 in bleed on all outer edges</span></div>}</section></div>
    <div className="notice-card"><Sparkles size={18} /><span>Layered cover artwork and print templates are coming online separately. This tool currently calculates the cover wrap and creates a standards-compliant vector ISBN-13 barcode.</span></div>
  </div>;
}

function Translation({ project, busy, run }: { project: Project | null; busy: boolean; run: (action: () => Promise<unknown>, success: string) => Promise<void> }) {
  const [target, setTarget] = useState("Hebrew"); const [provider, setProvider] = useState("ollama"); const [model, setModel] = useState("qwen2.5:7b"); const [translated, setTranslated] = useState("");
  useEffect(() => {
    api<ModelRoute[]>("/api/model-routes").then((routes) => {
      const route = routes.find((item) => item.task === "translation");
      if (route) { setProvider(route.engine); setModel(route.model); }
    }).catch(() => undefined);
  }, []);
  if (!project) return <EmptyProject />;
  return <div className="page-content"><ModuleHeader project={project} title="Translation room" subtitle="Translate a manuscript with your local model or a provider connected with your own key." />
    <div className="translation-settings form-card"><div className="field-grid"><label className="field-label">Target language<input className="field" value={target} onChange={(event) => setTarget(event.target.value)} /></label><label className="field-label">Engine<select className="field" value={provider} onChange={(event) => setProvider(event.target.value)}><option value="ollama">Ollama — local</option><option value="openai">OpenAI</option><option value="anthropic">Anthropic</option><option value="google">Google Gemini</option><option value="groq">Groq</option><option value="openrouter">OpenRouter</option><option value="deepl">DeepL</option></select></label><label className="field-label">Model<input className="field" value={model} onChange={(event) => setModel(event.target.value)} /></label></div><button className="button button-primary" disabled={busy || !project.content} onClick={() => void run(async () => { const data = await api<{ translated_text: string }>(`/api/projects/${project.id}/translate`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ project_id: project.id, target_language: target, provider, model }) }); setTranslated(data.translated_text); }, "Translation received — review before saving")}>{busy ? <LoaderCircle className="spin" size={15} /> : <WandSparkles size={15} />} Translate book <span>→</span></button></div>
    <div className="translation-columns"><div className="translation-pane"><span className="eyebrow">SOURCE · {project.language.toUpperCase()}</span><div className="translation-text">{project.content || "Add manuscript text to begin."}</div></div><div className="translation-pane"><span className="eyebrow">TRANSLATION · {target.toUpperCase()}</span><div className="translation-text">{translated || "Your translated text will appear here for review."}</div></div></div>
    <div className="notice-card"><LockKeyhole size={18} /><span>When available, the approved character bible glossary is included in the translation prompt. External providers receive manuscript content directly from your computer.</span></div>
  </div>;
}

function AudioModule({ project, busy, run }: { project: Project | null; busy: boolean; run: (action: () => Promise<unknown>, success: string) => Promise<void> }) {
  const [voice, setVoice] = useState(""); const [model, setModel] = useState("");
  if (!project) return <EmptyProject />;
  return <div className="page-content"><ModuleHeader project={project} title="Audiobook studio" subtitle="Create narration locally with Piper and package it as an M4B audio file." />
    <section className="form-card narrow-card"><div className="audio-icon"><AudioLines size={22} /></div><div className="eyebrow">LOCAL TEXT-TO-SPEECH</div><h2>Give your words a voice.</h2><p>Choose an installed Piper voice model. Your manuscript and generated audio stay in your local workspace.</p>
      <label className="field-label">Piper voice model path<input className="field" value={voice} onChange={(event) => setVoice(event.target.value)} placeholder="C:\Users\you\models\en_US-voice-medium.onnx" /></label>
      <label className="field-label">Piper executable<input className="field" value={model} onChange={(event) => setModel(event.target.value)} placeholder="piper (or absolute path)" /></label>
      <button className="button button-primary" disabled={busy || !voice} onClick={() => void run(() => api(`/api/projects/${project.id}/audiobook`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ project_id: project.id, voice_model: voice, piper_executable: model || "piper" }) }), "Audiobook generated locally")}>{busy ? <LoaderCircle className="spin" size={15} /> : <AudioLines size={15} />} Generate audiobook</button>
    </section><div className="notice-card"><ShieldCheck size={18} /><span>Install Piper and ffmpeg locally first. Voice cloning is not enabled by this starter; use a model only when its license and the speaker's consent allow it.</span></div>
  </div>;
}

function Distribution({ project, busy, run }: { project: Project | null; busy: boolean; run: (action: () => Promise<unknown>, success: string) => Promise<void> }) {
  const [isbn, setIsbn] = useState(""); const [description, setDescription] = useState("");
  const [sales, setSales] = useState<{ source: string; units: number; revenue: number; currency: string | null }[]>([]);
  const [packagePath, setPackagePath] = useState("");
  useEffect(() => {
    if (!project) return;
    api<{ totals: typeof sales }>(`/api/sales?project_id=${project.id}`).then((data) => setSales(data.totals)).catch(() => setSales([]));
  }, [project?.id]);
  if (!project) return <EmptyProject />;
  const importCsv = (file?: File) => file && run(async () => {
    const data = new FormData(); data.append("file", file);
    await api(`/api/sales/import?project_id=${project.id}`, { method: "POST", body: data });
    const report = await api<{ totals: typeof sales }>(`/api/sales?project_id=${project.id}`);
    setSales(report.totals);
  }, "Sales report imported");
  const preparePackage = () => void run(async () => {
    const result = await api<{ path: string }>(`/api/projects/${project.id}/distribution-package`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project_id: project.id, isbn: isbn || null, description }),
    });
    setPackagePath(result.path);
  }, "Distribution package prepared");
  return <div className="page-content"><ModuleHeader project={project} title="Distribution & sales" subtitle="Prepare platform-ready files and keep sales reports in your local dashboard." />
    <div className="distribution-grid"><section className="form-card"><div className="eyebrow">EXPORT CHECKLIST</div><h2>Ready for your next step</h2><div className="check-row"><span className="check-icon">✓</span><div><strong>EPUB manuscript</strong><small>Included in the distribution package</small></div><span className="check-status">LOCAL</span></div><div className="check-row"><span className="check-icon">✓</span><div><strong>Book metadata</strong><small>Title, author, language, description</small></div><span className="check-status">LOCAL</span></div><div className="check-row"><span className="check-icon pending-check">+</span><div><strong>Print interior</strong><small>Export from Layout & export</small></div><button className="text-button" onClick={() => window.dispatchEvent(new CustomEvent("nospine-navigate", { detail: "layout" }))}>Open →</button></div>
      <label className="field-label">ISBN-13<input className="field" value={isbn} onChange={(event) => setIsbn(event.target.value)} placeholder="Optional — add your own ISBN" /></label><label className="field-label">Book description<textarea className="field textarea small-textarea" value={description} onChange={(event) => setDescription(event.target.value)} /></label>
      <button className="button button-primary" disabled={busy} onClick={preparePackage}>Prepare package <FileOutput size={15} /></button>{packagePath && <pre className="result-box">{packagePath}</pre>}</section>
      <section className="sales-card"><div className="sales-card-heading"><div><div className="eyebrow">LOCAL SALES DASHBOARD</div><h2>Your numbers, together.</h2></div><ChartNoAxesCombined size={20} /></div>
        {sales.length ? <div className="sales-summary">{sales.map((item, index) => <div className="sales-total" key={`${item.source}-${item.currency}-${index}`}><strong>{item.source || "Imported"}</strong><span>{Number(item.units ?? 0).toLocaleString()} units · {(item.currency ?? "")} {Number(item.revenue ?? 0).toFixed(2)}</span></div>)}</div> :
          <div className="sales-empty"><div className="sales-bars"><i /><i /><i /><i /><i /><i /><i /><i /></div><strong>Sales data stays yours.</strong><span>Import a CSV report from your distributor to see units and revenue summaries here.</span></div>}
        <label className="button button-outline file-button"><Upload size={15} /> Import sales CSV<input type="file" accept=".csv,text/csv" onChange={(event) => importCsv(event.target.files?.[0])} /></label></section></div>
    <div className="notice-card"><Cloud size={18} /><span>Files are prepared locally. Upload them yourself to KDP, Draft2Digital, Google Play Books, or INaudio; automatic publisher uploads and sales APIs are not configured.</span></div>
  </div>;
}

function Models({ hardware, busy, run }: { hardware: Hardware | null; busy: boolean; run: (action: () => Promise<unknown>, success: string) => Promise<void> }) {
  const [query, setQuery] = useState("DictaLM");
  const [results, setResults] = useState<Record<string, unknown>[]>([]);
  const [ollama, setOllama] = useState("");
  const [installed, setInstalled] = useState("");
  const [taskId, setTaskId] = useState("");
  const [task, setTask] = useState<Record<string, unknown> | null>(null);
  const [modelNotice, setModelNotice] = useState("");
  const [routes, setRoutes] = useState<ModelRoute[]>([]);
  useEffect(() => { api<ModelRoute[]>("/api/model-routes").then(setRoutes).catch(() => setRoutes([])); }, []);
  useEffect(() => {
    if (!taskId) return;
    let active = true;
    const poll = async () => {
      try {
        const status = await api<Record<string, unknown>>(`/api/tasks/${taskId}`);
        if (active) setTask(status);
      } catch {
        if (active) setTask({ status: "error", error: "Could not read download progress" });
      }
    };
    void poll();
    const timer = window.setInterval(poll, 1200);
    return () => { active = false; window.clearInterval(timer); };
  }, [taskId]);
  const search = () => void run(async () => {
    const data = await api<Record<string, unknown>[]>(`/api/models/huggingface?q=${encodeURIComponent(query)}`);
    setResults(data);
  }, "Hugging Face model search complete");
  const startDownload = (repo: string, filename: string) => void run(async () => {
    const data = await api<{ task_id: string }>("/api/models/download", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ repo_id: repo, filename }),
    });
    setTaskId(data.task_id); setTask({ status: "queued", bytes_received: 0, bytes_total: 0 });
  }, "Model download started");
  const saveRoute = (route: ModelRoute) => void run(async () => {
    await api(`/api/model-routes/${route.task}`, {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ engine: route.engine, model: route.model }),
    });
  }, `${route.task.replace("-", " ")} route saved`);
  return <div className="page-content"><PageTitle eyebrow="LOCAL AI LAB" title="Models for your machine." description="Explore models and choose what runs here. Large model weights are downloaded straight from their publisher." />
    <section className="hardware-card"><div className="hardware-icon"><Gauge size={20} /></div><div className="hardware-main"><span className="eyebrow">HARDWARE PROFILE</span><strong>{hardware?.accelerator ?? "Detecting your computer"}</strong><span>{hardware ? `${hardware.processor} · ${hardware.ram_total_gb} GB RAM · ${hardware.disk_free_gb} GB free` : "Loading local resources…"}</span></div><div className="recommendation"><span>RECOMMENDED FIT</span><strong>{hardware?.recommendation ?? "Checking…"}</strong></div></section>
    <section className="routing-card"><div className="section-heading"><div><div className="eyebrow">TASK-TO-MODEL ROUTER</div><h2>Choose an engine per task</h2></div><span className="muted-count">SAVED LOCALLY</span></div>
      {routes.map((route) => <div className="route-row" key={route.task}><strong>{route.task.replace("-", " ")}</strong><select className="field" value={route.engine} onChange={(event) => setRoutes((current) => current.map((item) => item.task === route.task ? { ...item, engine: event.target.value } : item))}><option value="ollama">Ollama</option><option value="huggingface">Hugging Face / llama.cpp</option><option value="openai">OpenAI</option><option value="anthropic">Anthropic</option><option value="google">Google Gemini</option><option value="deepl">DeepL</option><option value="local">Other local engine</option></select><input className="field" value={route.model} onChange={(event) => setRoutes((current) => current.map((item) => item.task === route.task ? { ...item, model: event.target.value } : item))} aria-label={`${route.task} model`} /><button className="button button-outline" disabled={busy} onClick={() => saveRoute(route)}>Save</button></div>)}
      {!routes.length && <span className="muted-count">Loading model routes…</span>}
    </section>
    <section className="model-search-card"><div className="section-heading"><div><div className="eyebrow">MODEL DISCOVERY</div><h2>Browse Hugging Face</h2></div><span className="direct-tag"><span /> DIRECT CONNECTION</span></div><div className="search-row"><Search size={18} /><input value={query} onChange={(event) => setQuery(event.target.value)} onKeyDown={(event) => event.key === "Enter" && search()} placeholder="Search models (e.g. Qwen, DictaLM)" /><button className="button button-primary" onClick={search}>Search</button></div>
      {results.length > 0 && <div className="model-results">{results.slice(0, 8).map((item, index) => <div className="model-row" key={String(item.id ?? index)}><div className="model-badge"><Sparkles size={15} /></div><div className="model-details"><strong>{String(item.id ?? "Model")}</strong><span>{Number(item.downloads ?? 0).toLocaleString()} downloads · {String(item.pipeline_tag ?? "model")}</span></div><button className="text-button" onClick={() => {
        const repo = String(item.id ?? "");
        const files = item.siblings as { rfilename?: string }[] | undefined;
        const filename = files?.find((file) => file.rfilename?.endsWith(".gguf"))?.rfilename;
        if (!filename) { setModelNotice("This model has no direct GGUF file. Choose a GGUF repository to use the built-in downloader."); return; }
        startDownload(repo, filename);
      }}>Download <span>↓</span></button></div>)}</div>}
    </section>
    {modelNotice && <div className="result-box">{modelNotice}</div>}
    {taskId && task && <section className="download-card"><div className="download-head"><strong>Model download</strong><span>{String(task.status ?? "queued")}</span></div><div className="progress-track"><div style={{ width: `${task.bytes_total ? Math.min(100, Number(task.bytes_received ?? 0) / Number(task.bytes_total) * 100) : 5}%` }} /></div><div className="download-foot"><span>{task.bytes_total ? `${(Number(task.bytes_received ?? 0) / 1024 ** 3).toFixed(2)} / ${(Number(task.bytes_total) / 1024 ** 3).toFixed(2)} GB` : String(task.error ?? "Preparing transfer…")}</span>{["downloading", "pausing"].includes(String(task.status)) ? <button className="text-button" onClick={() => void run(async () => { await api(`/api/models/tasks/${taskId}/pause`, { method: "POST" }); setTask((current) => current ? { ...current, status: "paused" } : current); }, "Download paused")}>Pause</button> : task.status === "paused" ? <button className="text-button" onClick={() => void run(async () => { await api(`/api/models/tasks/${taskId}/resume`, { method: "POST" }); setTask((current) => current ? { ...current, status: "downloading" } : current); }, "Download resumed")}>Resume</button> : null}</div></section>}
    <section className="ollama-card"><div className="ollama-info"><div className="ollama-logo">O</div><div><div className="eyebrow">LOCAL RUNTIME</div><h2>Ollama</h2><p>See local models or pull a new one. Ollama must already be installed and running on this computer.</p></div></div><div className="ollama-controls"><input className="field" value={ollama} onChange={(event) => setOllama(event.target.value)} placeholder="e.g. qwen2.5:7b" /><button className="button button-outline" onClick={() => void run(async () => { const data = await api<{ models?: { name: string }[] }>("/api/models/ollama"); setInstalled(data.models?.map((item) => item.name).join(", ") || "No models installed"); }, "Ollama inventory refreshed")}>Check installed</button><button className="button button-primary" disabled={busy || !ollama.includes(":")} onClick={() => void run(() => api("/api/models/ollama/pull", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ model: ollama }) }), "Ollama model pull started")}>Pull model</button></div>{installed && <div className="installed-models"><strong>Installed:</strong> {installed}</div>}</section>
    <div className="notice-card"><LockKeyhole size={18} /><span>Downloads are large and may require a Hugging Face access token for gated models. Model cards and licenses are owned by their publishers; verify usage rights before use.</span></div>
  </div>;
}

function Plugins({ busy, run }: { busy: boolean; run: (action: () => Promise<unknown>, success: string) => Promise<void> }) {
  const [url, setUrl] = useState(""); const [plugins, setPlugins] = useState<Record<string, unknown>[]>([]);
  const refresh = () => void run(async () => { setPlugins(await api<Record<string, unknown>[]>("/api/plugins")); }, "Plugin list refreshed");
  return <div className="page-content"><PageTitle eyebrow="LOCAL EXTENSIONS" title="Bring your own tools." description="Clone public GitHub repositories into an isolated folder and review them before you run anything." />
    <section className="plugin-install-card"><div className="github-large"><Github size={24} /></div><div className="plugin-intro"><div className="eyebrow">GITHUB REPOSITORY</div><h2>Add a local plugin</h2><p>Source is downloaded to <code>~/.nospine/plugins</code>. Installing dependencies or running code executes third-party software on your device.</p></div><label className="field-label">Repository URL<input className="field" value={url} onChange={(event) => setUrl(event.target.value)} placeholder="https://github.com/owner/repository" /></label><button className="button button-primary" disabled={busy || !url} onClick={() => void run(() => api("/api/plugins/install", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ url, install_dependencies: false }) }), "Repository cloned for review")}>Clone for review <Plus size={15} /></button></section>
    <div className="section-heading"><div><div className="eyebrow">LOCAL REPOSITORIES</div><h2>Installed plugins</h2></div><button className="text-button" onClick={refresh}>Refresh ↻</button></div>
    {plugins.length ? <div className="plugin-list">{plugins.map((plugin) => <div className="plugin-row" key={String(plugin.name)}><div className="plugin-icon"><Github size={18} /></div><div className="plugin-details"><strong>{String(plugin.name)}</strong><span>{String((plugin.adapter as { description?: string })?.description ?? "Review repository files and documented CLI options")}</span></div><span className="review-pill"><ShieldCheck size={13} /> REVIEW REQUIRED</span></div>)}</div> : <div className="empty-card"><Github size={22} /><strong>No plugins cloned yet</strong><span>Start with a repository you trust. NOSPINE does not auto-run installed code.</span></div>}
    <div className="notice-card warning"><ShieldCheck size={18} /><span>Dependency installation is deliberately opt-in. Python packaging and repository build scripts may execute code. Inspect the repository and its license before enabling any tool.</span></div>
  </div>;
}

function Connections({ busy, run }: { busy: boolean; run: (action: () => Promise<unknown>, success: string) => Promise<void> }) {
  const [provider, setProvider] = useState("openai"); const [key, setKey] = useState(""); const [spec, setSpec] = useState(""); const [name, setName] = useState("Custom API"); const [connections, setConnections] = useState<Record<string, unknown>[]>([]); const [connectionKeys, setConnectionKeys] = useState<Record<string, string>>({});
  const refresh = () => void run(async () => { setConnections(await api<Record<string, unknown>[]>("/api/connections")); }, "Connections refreshed");
  return <div className="page-content"><PageTitle eyebrow="BRING YOUR OWN KEY" title="Your APIs, your accounts." description="Credentials live in your operating system's keychain. Requests connect from this computer directly to each provider." />
    <div className="connections-grid"><section className="form-card"><div className="key-icon"><KeyRound size={20} /></div><div className="eyebrow">PROVIDER CREDENTIAL</div><h2>Save a key securely</h2><label className="field-label">Provider<select className="field" value={provider} onChange={(event) => setProvider(event.target.value)}><option>openai</option><option>anthropic</option><option>google</option><option>deepl</option><option>elevenlabs</option><option>github</option><option>huggingface</option></select></label><label className="field-label">API key<input className="field" type="password" autoComplete="new-password" value={key} onChange={(event) => setKey(event.target.value)} placeholder="Paste key — stored in OS keychain" /></label><button className="button button-primary" disabled={busy || !key} onClick={() => void run(async () => { await api("/api/keys", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ provider, api_key: key }) }); setKey(""); }, "Credential stored in your OS keychain")}>Save to keychain <LockKeyhole size={15} /></button></section>
      <section className="form-card"><div className="api-icon"><Command size={20} /></div><div className="eyebrow">OPENAPI / SWAGGER</div><h2>Import an API definition</h2><label className="field-label">Connection name<input className="field" value={name} onChange={(event) => setName(event.target.value)} /></label><label className="field-label">OpenAPI JSON<textarea className="field textarea small-textarea" value={spec} onChange={(event) => setSpec(event.target.value)} placeholder={'{"openapi":"3.0.0","servers":[{"url":"https://api.example.com"}],"paths":{}}'} /></label><button className="button button-outline" disabled={busy || !spec} onClick={() => void run(() => api("/api/connections/openapi", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name, spec: JSON.parse(spec) }) }), "API definition imported")}>Import connection <Plus size={15} /></button></section></div>
    <div className="section-heading"><div><div className="eyebrow">DIRECT CONNECTIONS</div><h2>Imported APIs</h2></div><button className="text-button" onClick={refresh}>Refresh ↻</button></div>
    {connections.map((connection) => <div className="connection-row" key={String(connection.id)}><div className="plugin-icon"><Cloud size={18} /></div><div className="plugin-details"><strong>{String(connection.name)}</strong><span>{String(connection.base_url)}</span></div><input className="field connection-key" type="password" autoComplete="new-password" value={connectionKeys[String(connection.id)] ?? ""} onChange={(event) => setConnectionKeys((current) => ({ ...current, [String(connection.id)]: event.target.value }))} placeholder="Optional bearer key" /><button className="button button-outline" disabled={busy || !connectionKeys[String(connection.id)]} onClick={() => void run(async () => { const id = String(connection.id); await api(`/api/connections/${id}/key`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ api_key: connectionKeys[id] }) }); setConnectionKeys((current) => ({ ...current, [id]: "" })); }, "Connection key saved to OS keychain")}>Save key</button><span className="direct-tag"><span /> LOCAL → PROVIDER</span></div>)}
    <div className="notice-card"><LockKeyhole size={18} /><span>Never paste production secrets into a public repo or chat. API keys are handled through the OS keychain and are not written to the NOSPINE database.</span></div>
  </div>;
}

function EmptyProject() { return <div className="page-content"><div className="empty-card"><BookOpen size={24} /><strong>Choose or create a book first</strong><span>Your content is stored locally in the NOSPINE workspace.</span></div></div>; }

export default App;
