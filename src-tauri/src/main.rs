#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::net::TcpStream;
use std::time::{Duration, Instant};
use tauri::Manager;
use tauri_plugin_shell::ShellExt;

fn wait_for_backend(addr: &str, timeout: Duration) {
    let deadline = Instant::now() + timeout;
    while Instant::now() < deadline {
        if TcpStream::connect(addr).is_ok() {
            return;
        }
        std::thread::sleep(Duration::from_millis(150));
    }
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .setup(|app| {
            // Spawn bundled backend sidecar if not already running
            if TcpStream::connect("127.0.0.1:8000").is_err() {
                if let Ok(cmd) = app.shell().sidecar("ncc-backend") {
                    let _ = cmd.spawn();
                }
                wait_for_backend("127.0.0.1:8000", Duration::from_secs(12));
            }

            // Navigate main window to live local server so /api/v1 and /ws connect directly
            if let Some(main_win) = app.get_webview_window("main") {
                if let Ok(url) = "http://127.0.0.1:8000/operator".parse() {
                    let _ = main_win.navigate(url);
                }
            }

            // Auto-open fullscreen frameless display window on secondary (HDMI) monitor
            if let Ok(monitors) = app.available_monitors() {
                if monitors.len() >= 2 {
                    let hdmi = &monitors[1];
                    let pos = hdmi.position();
                    let size = hdmi.size();
                    let _ = tauri::WebviewWindowBuilder::new(
                        app,
                        "display",
                        tauri::WebviewUrl::External(
                            "http://127.0.0.1:8000/display".parse().unwrap(),
                        ),
                    )
                    .title("Sangeetham HDMI Display")
                    .decorations(false)
                    .fullscreen(true)
                    .position(pos.x as f64, pos.y as f64)
                    .inner_size(size.width as f64, size.height as f64)
                    .build();
                }
            }
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running Sangeetham");
}
