#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use tauri::Manager;
use tauri_plugin_shell::ShellExt;

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .setup(|app| {
            // Spawn bundled backend sidecar if available
            if let Ok(cmd) = app.shell().sidecar("ncc-backend") {
                let _ = cmd.spawn();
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
