#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::net::TcpStream;
use std::process::Command;
use std::sync::Mutex;
use std::time::{Duration, Instant};
use tauri::{AppHandle, Manager, RunEvent, State, Window};
use tauri_plugin_shell::process::CommandChild;
use tauri_plugin_shell::ShellExt;

struct SidecarState(Mutex<Option<CommandChild>>);

fn kill_sidecar(state: &SidecarState) {
    if let Ok(mut guard) = state.0.lock() {
        if let Some(child) = guard.take() {
            #[cfg(windows)]
            {
                use std::os::windows::process::CommandExt;
                const CREATE_NO_WINDOW: u32 = 0x0800_0000;
                let pid = child.pid();
                let _ = Command::new("taskkill")
                    .args(["/PID", &pid.to_string(), "/T", "/F"])
                    .creation_flags(CREATE_NO_WINDOW)
                    .status();
            }
            let _ = child.kill();
        }
    }
}

fn wait_for_backend(addr: &str, timeout: Duration) -> bool {
    let deadline = Instant::now() + timeout;
    while Instant::now() < deadline {
        if TcpStream::connect(addr).is_ok() {
            return true;
        }
        std::thread::sleep(Duration::from_millis(150));
    }
    false
}

#[tauri::command]
fn window_minimize(window: Window) -> Result<(), String> {
    window.minimize().map_err(|e| e.to_string())
}

#[tauri::command]
fn window_toggle_maximize(window: Window) -> Result<(), String> {
    if window.is_maximized().unwrap_or(false) {
        window.unmaximize().map_err(|e| e.to_string())
    } else {
        window.maximize().map_err(|e| e.to_string())
    }
}

#[tauri::command]
fn window_close(app: AppHandle, sidecar: State<'_, SidecarState>) -> Result<(), String> {
    kill_sidecar(&sidecar);
    app.exit(0);
    Ok(())
}

#[tauri::command]
fn window_start_dragging(window: Window) -> Result<(), String> {
    window.start_dragging().map_err(|e| e.to_string())
}

#[tauri::command]
fn launch_uninstaller(app: AppHandle, sidecar: State<'_, SidecarState>) -> Result<(), String> {
    let exe_path = std::env::current_exe().map_err(|e| e.to_string())?;
    let install_dir = exe_path
        .parent()
        .ok_or_else(|| "Could not determine install directory.".to_string())?;
    let uninstaller = install_dir.join("uninstall.exe");
    if !uninstaller.exists() {
        return Err(
            "uninstall.exe not found in the install folder. Use Windows Settings -> Apps -> Installed apps -> Sangeetham -> Uninstall."
                .to_string(),
        );
    }

    Command::new(&uninstaller)
        .spawn()
        .map_err(|e| format!("Failed to launch uninstaller: {e}"))?;
    kill_sidecar(&sidecar);
    app.exit(0);
    Ok(())
}

fn main() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .manage(SidecarState(Mutex::new(None)))
        .invoke_handler(tauri::generate_handler![
            window_minimize,
            window_toggle_maximize,
            window_close,
            window_start_dragging,
            launch_uninstaller
        ])
        .setup(|app| {
            // Spawn bundled backend sidecar if not already running
            let mut backend_ready = TcpStream::connect("127.0.0.1:8000").is_ok();
            if !backend_ready {
                if let Ok(cmd) = app.shell().sidecar("sangeetham-backend") {
                    if let Ok((_rx, child)) = cmd.spawn() {
                        if let Some(state) = app.try_state::<SidecarState>() {
                            if let Ok(mut guard) = state.0.lock() {
                                *guard = Some(child);
                            }
                        }
                    }
                }
                backend_ready = wait_for_backend("127.0.0.1:8000", Duration::from_secs(15));
                if !backend_ready {
                    eprintln!("[sangeetham] Warning: backend did not become ready on 127.0.0.1:8000 within 15s.");
                }
            }

            // Navigate main window to live local server, or show a friendly error if startup failed
            if let Some(main_win) = app.get_webview_window("main") {
                if backend_ready {
                    if let Ok(url) = "http://127.0.0.1:8000/operator".parse() {
                        let _ = main_win.navigate(url);
                    }
                } else {
                    let err_html = "data:text/html;charset=utf-8,<html><body style='margin:0;height:100vh;display:flex;align-items:center;justify-content:center;background:#1b1d22;color:#f3f4f6;font-family:system-ui,sans-serif;text-align:center;padding:24px'><div><h2>Sangeetham backend failed to start</h2><p style='color:#9ca3af'>Check %LOCALAPPDATA%\\Sangeetham\\sidecar.log or verify port 8000 is available, then restart the app.</p></div></body></html>";
                    if let Ok(url) = err_html.parse() {
                        let _ = main_win.navigate(url);
                    }
                }
            }

            // Auto-open fullscreen frameless display window on secondary (HDMI) monitor
            if backend_ready {
                if let Ok(monitors) = app.available_monitors() {
                    let target_idx = std::env::var("SANGEETHAM_DISPLAY_MONITOR")
                        .ok()
                        .and_then(|v| v.parse::<usize>().ok())
                        .unwrap_or(1);
                    if let Some(hdmi) = monitors.get(target_idx).or_else(|| monitors.get(1)) {
                        if let Ok(display_url) = "http://127.0.0.1:8000/display".parse() {
                            let pos = hdmi.position();
                            let size = hdmi.size();
                            let _ = tauri::WebviewWindowBuilder::new(
                                app,
                                "display",
                                tauri::WebviewUrl::External(display_url),
                            )
                            .title("Sangeetham HDMI Display")
                            .decorations(false)
                            .fullscreen(true)
                            .position(pos.x as f64, pos.y as f64)
                            .inner_size(size.width as f64, size.height as f64)
                            .build();
                        }
                    }
                }
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building Sangeetham");

    app.run(|app_handle, event| {
        if matches!(event, RunEvent::Exit | RunEvent::ExitRequested { .. }) {
            if let Some(state) = app_handle.try_state::<SidecarState>() {
                kill_sidecar(&state);
            }
        }
    });
}
