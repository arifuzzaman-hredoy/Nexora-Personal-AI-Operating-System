//! NEXORA desktop shell entry point (Tauri v2).
//!
//! Deliberately boring: one window pointed at the central NEXORA web app.
//! There are NO custom commands, NO filesystem/shell APIs exposed to the web
//! content and NO local data store. Authentication, memory, approvals and
//! computer control all remain properties of the central backend (same
//! session/CSRF/reauth rules as the browser). Background operation = the
//! existing backend scheduler; native OS notifications can be added later
//! behind the same approval policy.
//!
//! The one native behaviour: on launch we best-effort start the bundled
//! `nexora-agent.exe` sidecar (when present next to this executable with a
//! paired `agent_config.json`) so the loopback PC bridge on 127.0.0.1:8765 is
//! up whenever the owner opens NEXORA. The agent enforces its own single-
//! instance lock, so a second launch (or the Windows autostart shortcut) is a
//! harmless no-op.

fn spawn_local_agent() {
    let exe = match std::env::current_exe() {
        Ok(path) => path,
        Err(_) => return,
    };
    let Some(dir) = exe.parent() else {
        return;
    };
    let agent = dir.join("nexora-agent.exe");
    if !agent.is_file() {
        return;
    }
    // Config: prefer the file paired next to the installed executables, then
    // the per-user copy under %LOCALAPPDATA%\NEXORA.
    let mut config = dir.join("agent_config.json");
    if !config.is_file() {
        if let Some(local_app_data) = std::env::var_os("LOCALAPPDATA") {
            let fallback =
                std::path::PathBuf::from(local_app_data).join("NEXORA").join("agent_config.json");
            if fallback.is_file() {
                config = fallback;
            }
        }
    }
    if !config.is_file() {
        return;
    }
    let mut cmd = std::process::Command::new(&agent);
    cmd.arg("--config").arg(&config).current_dir(dir);
    if let Some(local_app_data) = std::env::var_os("LOCALAPPDATA") {
        let log_dir = std::path::PathBuf::from(local_app_data).join("NEXORA");
        cmd.arg("--log").arg(log_dir.join("agent.log"));
    }
    #[cfg(target_os = "windows")]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    let _ = cmd.spawn();
}

fn main() {
    spawn_local_agent();
    tauri::Builder::default()
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(|app, _shortcut, event| {
                    use tauri::Emitter;
                    use tauri::Manager;
                    use tauri_plugin_global_shortcut::ShortcutState;
                    if event.state() != ShortcutState::Pressed {
                        return;
                    }
                    // System-wide Jarvis wake: tell the webview to toggle
                    // voice listening. Deliberately NO show()/set_focus():
                    // the owner's current app keeps the foreground and its
                    // focus; Jarvis just starts/stops listening (the web UI
                    // shows its mini HUD pill in response).
                    if let Some(window) = app.get_webview_window("main") {
                        let _ = window.emit("nexora:toggle-voice", ());
                    }
                })
                .build(),
        )
        .setup(|app| {
            use tauri_plugin_global_shortcut::GlobalShortcutExt;
            // Ctrl+Shift+Space toggles Jarvis listening from ANY Windows app
            // (WhatsApp, Chrome, YouTube, editors...). Registration failure
            // (another app owns the combo) is non-fatal: the shell still runs.
            let _ = app.global_shortcut().register("Ctrl+Shift+Space");
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running the NEXORA desktop shell");
}
