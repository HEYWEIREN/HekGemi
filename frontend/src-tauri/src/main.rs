use std::process::{Child, Command, Stdio};
use std::sync::Mutex;

struct Daemon(Mutex<Option<Child>>);

impl Drop for Daemon {
    fn drop(&mut self) {
        if let Some(child) = self.0.get_mut().ok().and_then(Option::as_mut) {
            let _ = child.kill();
        }
    }
}

fn main() {
    let daemon = Command::new("mini-web")
        .args(["--host", "127.0.0.1", "--port", "8000"])
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .ok();
    tauri::Builder::default()
        .manage(Daemon(Mutex::new(daemon)))
        .run(tauri::generate_context!())
        .expect("failed to run HekGemi desktop");
}
