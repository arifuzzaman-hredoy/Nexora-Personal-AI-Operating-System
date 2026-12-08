//! NEXORA desktop shell entry point (Tauri v2).
//!
//! Deliberately boring: one window pointed at the central NEXORA web app.
//! There are NO custom commands, NO filesystem/shell APIs and NO local data
//! store. Authentication, memory, approvals and computer control all remain
//! properties of the central backend (same session/CSRF/reauth rules as the
//! browser). Background operation = the existing backend scheduler; native
//! OS notifications can be added later behind the same approval policy.

fn main() {
    tauri::Builder::default()
        .run(tauri::generate_context!())
        .expect("error while running the NEXORA desktop shell");
}
