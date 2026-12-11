use std::sync::{
    atomic::{AtomicBool, Ordering},
    Arc, Mutex,
};
use tauri::{Manager, State};
use tauri_plugin_shell::{process::{CommandChild, CommandEvent}, ShellExt};

struct Sidecar {
    child: Mutex<Option<CommandChild>>,
    running: Arc<AtomicBool>,
}

fn start_sidecar(app: &tauri::AppHandle, running: &Arc<AtomicBool>) -> Result<CommandChild, String> {
    let (mut events, child) = app
        .shell()
        .sidecar("binaries/nospine-sidecar")
        .map_err(|error| format!("Could not locate local API sidecar: {error}"))?
        .args(["--host", "127.0.0.1", "--port", "8765"])
        .spawn()
        .map_err(|error| format!("Could not start local API sidecar: {error}"))?;
    running.store(true, Ordering::SeqCst);
    let event_running = Arc::clone(running);
    tauri::async_runtime::spawn(async move {
        while let Some(event) = events.recv().await {
            if let CommandEvent::Terminated(payload) = event {
                event_running.store(false, Ordering::SeqCst);
                eprintln!("NOSPINE API sidecar exited: {:?}", payload.code);
                break;
            }
        }
    });
    Ok(child)
}

#[tauri::command]
fn local_api_url() -> &'static str {
    "http://127.0.0.1:8765"
}

#[tauri::command]
fn sidecar_running(state: State<'_, Sidecar>) -> bool {
    state.running.load(Ordering::SeqCst)
}

pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .manage(Sidecar { child: Mutex::new(None), running: Arc::new(AtomicBool::new(false)) })
        .invoke_handler(tauri::generate_handler![local_api_url, sidecar_running])
        .setup(|app| {
            let state = app.state::<Sidecar>();
            let child = start_sidecar(app.handle(), &state.running).map_err(std::io::Error::other)?;
            *state.child.lock().expect("sidecar state mutex poisoned") = Some(child);
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building NOSPINE desktop")
        .run(|app, event| {
            if let tauri::RunEvent::Exit = event {
                let state = app.state::<Sidecar>();
                state.running.store(false, Ordering::SeqCst);
                if let Some(child) = state.child.lock().ok().and_then(|mut slot| slot.take()) {
                    let _ = child.kill();
                }
            }
        });
}
