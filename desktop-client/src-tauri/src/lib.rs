//! Commands called by the interface (ui/app.js).

mod config;
mod controller;
mod net;
mod player;
mod update;

use config::{Config, Server, Settings};
use net::{Connections, Failure};
use reqwest::Method;
use serde::Serialize;
use std::path::{Path, PathBuf};
use std::sync::{atomic::{AtomicBool, Ordering}, Mutex};
use std::time::Duration;
use tauri::{ipc, AppHandle, Manager, State};

struct App {
    config: Mutex<Config>,
    connections: Connections,
    playing: AtomicBool,
}

impl App {
    fn server(&self, id: &str) -> Result<Server, Failure> {
        self.config.lock().unwrap().servers.iter().find(|server| server.id == id).cloned()
            .ok_or(Failure::Refused { message: "This server no longer exists.".into() })
    }

    /// Change the configuration, and keep the change only when it could be saved.
    fn change<T>(&self, change: impl FnOnce(&mut Config) -> Result<T, String>) -> Result<T, String> {
        let mut current = self.config.lock().unwrap();
        let mut next = current.clone();
        let result = change(&mut next)?;
        config::save(&next)?;
        *current = next;
        Ok(result)
    }
}

fn refused(message: impl Into<String>) -> Failure {
    Failure::Refused { message: message.into() }
}

/// What the interface may know. The password stays here.
#[derive(Serialize)]
struct ServerView {
    id: String,
    name: String,
    address: String,
    user: String,
    has_password: bool,
    can_wake: bool,
    settings: Option<Settings>,
}

#[derive(Serialize)]
struct Overview {
    servers: Vec<ServerView>,
    settings: Settings,
    native: bool,
    version: &'static str,
}

#[tauri::command]
fn overview(app: AppHandle, state: State<App>) -> Overview {
    let config = state.config.lock().unwrap();
    let view = |server: &Server| ServerView {
        id: server.id.clone(),
        name: server.name.clone(),
        address: format!("{}:{}", server.url_host(), server.port),
        user: server.user.clone().unwrap_or_default(),
        has_password: server.password.as_ref().is_some_and(|password| !password.is_empty()),
        can_wake: server.network_card.is_some(),
        settings: server.settings.clone(),
    };
    Overview {
        servers: config.servers.iter().map(view).collect(),
        settings: config.settings.clone(),
        native: player::find_native(app.path().resource_dir().ok()).is_some(),
        version: env!("CARGO_PKG_VERSION"),
    }
}

#[tauri::command]
fn save_server(state: State<App>, id: Option<String>, name: String, address: String, user: String, password: String) -> Result<String, String> {
    let (host, port) = config::parse_address(&address)?;
    let id = state.change(|config| {
        let position = id.as_ref().and_then(|id| config.servers.iter().position(|server| &server.id == id));
        let mut server = position.map(|i| config.servers[i].clone()).unwrap_or_default();
        if (&server.host, server.port) != (&host, port) {
            // Another machine: what was accepted for the previous one does not apply.
            (server.fingerprint, server.public_key, server.control_port, server.network_card) = (None, None, None, None);
            if password.is_empty() {
                server.password = None;
            }
        }
        server.name = if name.trim().is_empty() { host.clone() } else { name.trim().to_string() };
        (server.host, server.port) = (host, port);
        server.user = Some(user.trim().to_string()).filter(|user| !user.is_empty());
        if !password.is_empty() {
            server.password = Some(password);
        }
        let id = match position {
            Some(i) => { config.servers[i] = server; config.servers[i].id.clone() }
            None => {
                let now = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap_or_default();
                server.id = format!("server-{}", now.as_nanos());
                config.servers.push(server);
                config.servers[config.servers.len() - 1].id.clone()
            }
        };
        Ok(id)
    })?;
    state.connections.forget(&id);
    Ok(id)
}

#[tauri::command]
fn delete_server(state: State<App>, id: String) -> Result<(), String> {
    state.change(|config| { config.servers.retain(|server| server.id != id); Ok(()) })?;
    state.connections.forget(&id);
    Ok(())
}

#[tauri::command]
fn save_settings(state: State<App>, settings: Settings, id: Option<String>, own: bool) -> Result<(), String> {
    state.change(|config| config.set_settings(settings, id.as_deref(), own))
}

#[tauri::command]
fn trust_certificate(state: State<App>, id: String, fingerprint: String, public_key: String) -> Result<(), String> {
    state.change(|config| {
        let server = config.servers.iter_mut().find(|server| server.id == id).ok_or("This server no longer exists.")?;
        (server.fingerprint, server.public_key) = (Some(fingerprint), Some(public_key));
        Ok(())
    })
}

/// Milliseconds the server needs to answer.
#[tauri::command]
async fn ping(state: State<'_, App>, id: String) -> Result<f64, Failure> {
    let server = state.server(&id)?;
    state.connections.get(&server).map_err(refused)?.ping().await
}

fn check_path(path: &str) -> Result<(), Failure> {
    if path.starts_with("/api/") { Ok(()) } else { Err(refused("Invalid request")) }
}

#[tauri::command]
async fn api(state: State<'_, App>, id: String, method: String, path: String, body: Option<serde_json::Value>) -> Result<serde_json::Value, Failure> {
    check_path(&path)?;
    let server = state.server(&id)?;
    let method = if method == "POST" { Method::POST } else { Method::GET };
    let connection = state.connections.get(&server).map_err(refused)?;
    // Extracting a large archive takes minutes without any data on the connection.
    let limit = Duration::from_secs(if path.starts_with("/api/roms/extract") { 3600 } else { 60 });
    let response = connection.request(&server, method, &path, |request| {
        let request = request.timeout(limit);
        match &body { Some(body) => request.json(body), None => request }
    }).await?;
    response.json().await.map_err(|_| Failure::Unreachable { message: "The answer of the server is incomplete.".into() })
}

/// Covers and captures, which need the login.
#[tauri::command]
async fn picture(state: State<'_, App>, id: String, path: String) -> Result<ipc::Response, Failure> {
    check_path(&path)?;
    let server = state.server(&id)?;
    let response = state.connections.get(&server).map_err(refused)?.request(&server, Method::GET, &path, |request| request).await?;
    let data = response.bytes().await.map_err(|_| Failure::Unreachable { message: "The picture is incomplete.".into() })?;
    Ok(ipc::Response::new(data.to_vec()))
}

/// The packet that starts a sleeping machine: 6 bytes FF, then its address 16 times.
fn wake_packet(address: &str) -> Option<Vec<u8>> {
    let bytes: Vec<u8> = address.split(':').map(|part| u8::from_str_radix(part, 16)).collect::<Result<_, _>>().ok()?;
    (bytes.len() == 6).then(|| [vec![0xff; 6], bytes.repeat(16)].concat())
}

/// Remember how to wake this server up, told by the server while it is on.
#[tauri::command]
fn remember_card(state: State<App>, id: String, address: String) -> Result<(), String> {
    if wake_packet(&address).is_none() || state.server(&id).is_ok_and(|server| server.network_card.as_ref() == Some(&address)) {
        return Ok(());
    }
    state.change(|config| {
        let server = config.servers.iter_mut().find(|server| server.id == id).ok_or("This server no longer exists.")?;
        server.network_card = Some(address);
        Ok(())
    })
}

#[tauri::command]
async fn wake(state: State<'_, App>, id: String) -> Result<(), Failure> {
    let server = state.server(&id)?;
    let packet = server.network_card.as_deref().and_then(wake_packet).ok_or_else(|| refused("Connect to this server once first."))?;
    let send = async {
        let socket = tokio::net::UdpSocket::bind("0.0.0.0:0").await?;
        socket.set_broadcast(true)?;
        for _ in 0..3 {
            socket.send_to(&packet, "255.255.255.255:9").await?;
        }
        // For a server on another network, whose router forwards the packet.
        let _ = socket.send_to(&packet, (server.host.as_str(), 9)).await;
        Ok::<_, std::io::Error>(())
    };
    send.await.map_err(|_| refused("This device is not connected to a network."))
}

/// The piece of the file is the raw body of the call, so it is not converted to text.
#[tauri::command]
async fn send_chunk(state: State<'_, App>, request: ipc::Request<'_>) -> Result<serde_json::Value, Failure> {
    let header = |name: &str| request.headers().get(name).and_then(|value| value.to_str().ok()).unwrap_or_default().to_string();
    let (id, query) = (header("server"), header("query"));
    let ipc::InvokeBody::Raw(data) = request.body() else { return Err(refused("Invalid upload")) };
    let data = bytes::Bytes::copy_from_slice(data);
    let server = state.server(&id)?;
    let path = format!("/api/roms/upload_chunk?{query}");
    let connection = state.connections.get(&server).map_err(refused)?;
    let response = connection.request(&server, Method::POST, &path, |request| {
        request.header("Content-Type", "application/octet-stream").body(data.clone())
    }).await?;
    response.json().await.map_err(|_| Failure::Unreachable { message: "The answer of the server is incomplete.".into() })
}

/// A name that is valid on every system and does not replace an existing file.
fn free_path(folder: &Path, name: &str) -> PathBuf {
    let clean: String = name.chars().map(|c| if c.is_control() || "/\\:*?\"<>|".contains(c) { '_' } else { c }).collect();
    let clean = clean.trim_matches([' ', '.']);
    let clean = if clean.is_empty() { "download" } else { clean };
    let (stem, extension) = clean.rsplit_once('.').map_or((clean, String::new()), |(stem, ext)| (stem, format!(".{ext}")));
    (1..).map(|i| folder.join(if i == 1 { clean.to_string() } else { format!("{stem} ({i}){extension}") }))
        .find(|path| !path.exists())
        .unwrap_or_else(|| folder.join(clean))
}

#[tauri::command]
async fn download(state: State<'_, App>, id: String, path: String, name: String) -> Result<String, Failure> {
    use tokio::io::AsyncWriteExt;
    check_path(&path)?;
    let server = state.server(&id)?;
    let folder = dirs::download_dir().ok_or_else(|| refused("The downloads folder was not found"))?;
    let target = free_path(&folder, &name);
    let part = target.with_file_name(format!(".{}.kyber-part", target.file_name().unwrap_or_default().to_string_lossy()));
    let connection = state.connections.get(&server).map_err(refused)?;
    let mut response = connection.request(&server, Method::GET, &path, |request| request).await?;
    let result = async {
        let mut file = tokio::fs::File::create(&part).await.map_err(|e| e.to_string())?;
        while let Some(chunk) = response.chunk().await.map_err(|_| "The download was interrupted.".to_string())? {
            file.write_all(&chunk).await.map_err(|e| e.to_string())?;
        }
        file.sync_all().await.map_err(|e| e.to_string())?;
        tokio::fs::rename(&part, &target).await.map_err(|e| e.to_string())
    }.await;
    if let Err(message) = result {
        let _ = tokio::fs::remove_file(&part).await;
        return Err(refused(message));
    }
    Ok(format!("Saved as {}", target.display()))
}

#[derive(Serialize)]
struct Discovered {
    name: String,
    address: String,
}

/// Ask the local network which servers are there.
#[tauri::command]
async fn scan() -> Result<Vec<Discovered>, String> {
    let socket = tokio::net::UdpSocket::bind("0.0.0.0:0").await.map_err(|e| e.to_string())?;
    socket.set_broadcast(true).map_err(|e| e.to_string())?;
    socket.send_to(b"KYBER_DISCOVER", "255.255.255.255:8082").await.map_err(|_| "This device is not connected to a network.")?;
    let mut found: Vec<Discovered> = Vec::new();
    let mut buffer = [0u8; 2048];
    let end = tokio::time::Instant::now() + Duration::from_millis(1500);
    while let Ok(Ok((length, from))) = tokio::time::timeout_at(end, socket.recv_from(&mut buffer)).await {
        let Ok(answer) = serde_json::from_slice::<serde_json::Value>(&buffer[..length]) else { continue };
        if answer["type"] != "kyber_server_announce" { continue }
        let port = answer["port"].as_u64().and_then(|port| u16::try_from(port).ok()).unwrap_or(8080);
        let address = format!("{}:{port}", from.ip());
        if !found.iter().any(|server| server.address == address) {
            let name = answer["name"].as_str().unwrap_or("Couchlane").chars().take(60).collect();
            found.push(Discovered { name, address });
        }
    }
    Ok(found)
}

/// The same shape with at most ``limit`` pixels: more cost much and hardly show.
fn fit(width: u32, height: u32, limit: u32) -> (u32, u32) {
    let scale = (f64::from(limit) / (f64::from(width) * f64::from(height))).sqrt().min(1.0);
    let even = |value: u32| (f64::from(value) * scale / 2.0).round() as u32 * 2;
    (even(width), even(height))
}

/// The other application that keeps the controller for itself, or None.
#[tauri::command]
async fn controller_blocked(app: AppHandle, state: State<'_, App>, id: String) -> Result<Option<controller::Blocked>, Failure> {
    let settings = state.config.lock().unwrap().settings_of(&state.server(&id)?);
    let resources = app.path().resource_dir().ok();
    let native = settings.player == "native" && player::find_native(resources.clone()).is_some();
    Ok(tauri::async_runtime::spawn_blocking(move || controller::blocked(resources, native)).await.ok().flatten())
}

#[tauri::command]
async fn install_controller_helper(app: AppHandle) -> Result<bool, String> {
    let resources = app.path().resource_dir().ok();
    tauri::async_runtime::spawn_blocking(move || controller::install(resources)).await.map_err(|e| e.to_string())?
}

struct Playing<'a>(&'a AtomicBool);

impl Drop for Playing<'_> {
    fn drop(&mut self) {
        self.0.store(false, Ordering::SeqCst);
    }
}

/// Returns when the player is closed.
#[tauri::command]
async fn play(app: AppHandle, state: State<'_, App>, window: tauri::Window, id: String) -> Result<(), Failure> {
    let server = state.server(&id)?;
    if state.playing.swap(true, Ordering::SeqCst) {
        return Err(refused("A stream is already open."));
    }
    let _playing = Playing(&state.playing);
    let settings = state.config.lock().unwrap().settings_of(&server);
    let connection = state.connections.get(&server).map_err(refused)?;
    // A new token, so the stream does not start with one about to expire.
    let token = connection.login(&server).await?;
    let size = match settings.resolution.as_str() {
        "server" => None,
        "auto" | "screen" => window.current_monitor().ok().flatten().map(|monitor| {
            fit(monitor.size().width, monitor.size().height, if settings.resolution == "auto" { 2560 * 1600 } else { u32::MAX })
        }),
        _ => settings.size(),
    };
    if let Some((width, height)) = size {
        let body = serde_json::json!({ "width": width, "height": height, "rate": settings.rate });
        match connection.request(&server, Method::POST, "/api/resize", |request| request.json(&body)).await {
            // The stream still works with the current size of the display.
            Ok(_) | Err(Failure::Refused { .. }) => {}
            Err(error) => return Err(error),
        }
    }
    let native = if settings.player == "native" { player::find_native(app.path().resource_dir().ok()) } else { None };
    let data = app.path().app_local_data_dir().map_err(|e| refused(e.to_string()))?;
    std::fs::create_dir_all(&data).map_err(|e| refused(e.to_string()))?;
    let command = match &native {
        Some(client) => player::native_command(client, &server, &settings, &token),
        None => player::browser_command(&server, &settings, &token, &data).map_err(refused)?,
    };
    let _ = window.hide();
    let log = data.join("player.log");
    let result = tauri::async_runtime::spawn_blocking(move || player::run(command, &log)).await;
    let _ = window.show();
    let _ = window.set_focus();
    result.map_err(|e| refused(e.to_string()))?.map_err(refused)
}

/// What to do about the version of the server.
#[tauri::command]
async fn advice(app: AppHandle, version: String) -> update::Advice {
    update::advice(&app, &version).await
}

/// Install the version of the server, and start again.
#[tauri::command]
async fn update(app: AppHandle, state: State<'_, App>, version: String, progress: ipc::Channel<u64>) -> Result<(), String> {
    if state.playing.swap(true, Ordering::SeqCst) {
        return Err("A stream is already open.".into());
    }
    let _playing = Playing(&state.playing);
    update::install(&app, &version, &progress).await
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_updater::Builder::new().build())
        .manage(App { config: Mutex::new(config::load()), connections: Default::default(), playing: Default::default() })
        .invoke_handler(tauri::generate_handler![
            overview, save_server, delete_server, save_settings, trust_certificate, ping, api, picture, send_chunk, download, scan, controller_blocked, install_controller_helper, play, remember_card, wake, advice, update
        ])
        .run(tauri::generate_context!())
        .expect("the application could not start");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn downloads_get_a_safe_new_name() {
        let folder = std::env::temp_dir().join(format!("kyber-download-test-{}", std::process::id()));
        std::fs::create_dir_all(&folder).unwrap();
        std::fs::write(folder.join("game.nsp"), "x").unwrap();
        for (name, expected) in [
            ("game.nsp", "game (2).nsp"), ("../../etc/passwd", "_.._etc_passwd"), ("..", "download"),
            ("C:\\a.exe", "C__a.exe"), ("a\nb", "a_b"),
        ] {
            assert_eq!(free_path(&folder, name), folder.join(expected), "{name}");
        }
        std::fs::remove_dir_all(folder).unwrap();
    }

    #[test]
    fn wakes_a_server() {
        let packet = wake_packet("02:00:5e:10:00:ff").unwrap();
        assert_eq!((packet.len(), &packet[..7], packet[101]), (102, &[0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 2][..], 0xff));
        for bad in ["", "02:00:5e", "zz:00:5e:10:00:ff"] {
            assert!(wake_packet(bad).is_none(), "{bad}");
        }
    }

    #[test]
    fn fits_large_screens() {
        assert_eq!(fit(1920, 1080, 2560 * 1600), (1920, 1080));
        assert_eq!(fit(3840, 2160, 2560 * 1600), (2698, 1518));
        assert_eq!(fit(3841, 2160, u32::MAX), (3842, 2160));
    }

    #[test]
    fn only_the_control_api_is_called() {
        assert!(check_path("/api/system").is_ok());
        assert!(check_path("@evil.example/api/").is_err());
    }
}
