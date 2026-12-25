//! Start the player: the native Kyber client, or a browser window that shows only the stream.
//! Only one runs at a time, and the main window comes back when it ends.

use crate::config::{Server, Settings};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

const CLIENT: &str = if cfg!(windows) { "kyclient.exe" } else { "kyclient" };

/// The client shipped with the application, or one installed on the system.
pub fn find_native(resources: Option<PathBuf>) -> Option<PathBuf> {
    // Kyber has no build for Intel Macs, and the shipped one cannot run there.
    let bundled = if cfg!(all(target_os = "macos", target_arch = "x86_64")) { None } else { resources }
        .map(|dir| dir.join("binaries"))
        .into_iter()
        .flat_map(|dir| [dir.join("kyclient.app/Contents/MacOS").join(CLIENT), dir.join("kyclient").join(CLIENT), dir.join(CLIENT)]);
    let installed = std::env::var_os("PATH").map(|path| std::env::split_paths(&path).collect::<Vec<_>>()).unwrap_or_default();
    let known = ["/usr/local/bin", "/opt/homebrew/bin", "/usr/bin", "/Applications/Kyber-Client.app/Contents/MacOS", "C:\\Program Files\\Kyber"];
    bundled
        .chain(installed.into_iter().filter(|dir| dir.is_absolute()).map(|dir| dir.join(CLIENT)))
        .chain(known.iter().map(|dir| Path::new(dir).join(CLIENT)))
        .find(|path| is_program(path))
}

fn is_program(path: &Path) -> bool {
    // Older packages shipped an empty file or a shell script as a placeholder.
    let mut start = [0u8; 2];
    std::fs::File::open(path).and_then(|mut file| std::io::Read::read_exact(&mut file, &mut start)).is_ok() && &start != b"#!"
}

/// The native player keeps one bitrate. The browser window follows the connection by itself.
fn bitrate(server: &Server, settings: &Settings) -> u32 {
    match settings.bitrate {
        0 if server.is_local() => 40_000_000,
        0 => 20_000_000,
        chosen => chosen,
    }
}

pub fn native_arguments(server: &Server, settings: &Settings, token: &str) -> Vec<String> {
    let mut arguments: Vec<String> = [
        ("--port", server.port.to_string()),
        ("--auth-token", token.to_string()),
        ("--bitrate", bitrate(server, settings).to_string()),
        ("--video-codec", settings.codec.clone()),
        ("--protocol", if settings.transport == "websocket" { "websocket" } else { "kymux" }.to_string()),
        ("--kymux-video", "gopstream".into()),
        ("--kymux-audio", "unreliable_fec".into()),
        ("--audio-buffer", "80".into()),
        ("--gamepad-force-xbox360", "true".into()),
        ("--keyboard-grab", "true".into()),
    ]
    .into_iter()
    .flat_map(|(name, value)| [name.to_string(), value])
    .collect();
    if let Some(fingerprint) = &server.fingerprint {
        arguments.extend(["--tls-fingerprint".into(), format!("sha256:{fingerprint}")]);
    }
    arguments.extend(["--".into(), server.host.clone()]);
    arguments
}

pub fn native_command(client: &Path, server: &Server, settings: &Settings, token: &str) -> Command {
    let mut command = Command::new(client);
    command.args(native_arguments(server, settings, token));
    #[cfg(target_os = "linux")]
    if let Some(runtime) = client.parent().map(|dir| dir.join("kyclient-runtime/lib")).filter(|dir| dir.is_dir()) {
        // AppRun prepends its own libraries. The client needs its own VLC build first.
        let platform = runtime.join("x86_64-linux-gnu");
        let mut paths = vec![runtime, platform.clone()];
        if let Some(inherited) = std::env::var_os("LD_LIBRARY_PATH") {
            paths.extend(std::env::split_paths(&inherited));
        }
        if let Ok(joined) = std::env::join_paths(paths) {
            command.env("LD_LIBRARY_PATH", joined);
        }
        command.env("VLC_PLUGIN_PATH", platform.join("vlc/plugins"));
    }
    command
}

/// The page shows only the stream when it is opened this way. The part after "#" is never
/// sent over the network, and the page removes it from its address.
pub fn browser_url(server: &Server, settings: &Settings, token: &str) -> String {
    let fragment = tauri::Url::parse_with_params("https://x/", [
        ("player", "1"),
        ("token", token),
        ("control", &server.control_port().to_string()),
        // The desktop client has already set the size of the display.
        ("resolution", "server"),
        ("rate", &settings.rate.to_string()),
        ("bitrate", &settings.bitrate.to_string()),
        ("codec", &settings.codec),
        ("transport", &settings.transport),
        ("stats", if settings.stats { "1" } else { "0" }),
    ])
    .ok()
    .and_then(|url| url.query().map(str::to_string))
    .unwrap_or_default();
    format!("https://{}:{}/webclient/#{fragment}", server.url_host(), server.port)
}

fn find_browser() -> Option<PathBuf> {
    let candidates: Vec<PathBuf> = if cfg!(target_os = "macos") {
        ["Brave Browser", "Google Chrome", "Microsoft Edge", "Chromium"]
            .iter().map(|name| format!("/Applications/{name}.app/Contents/MacOS/{name}").into()).collect()
    } else if cfg!(windows) {
        ["ProgramFiles", "ProgramFiles(x86)", "LocalAppData"].iter().filter_map(std::env::var_os)
            .flat_map(|root| ["Google\\Chrome\\Application\\chrome.exe", "Microsoft\\Edge\\Application\\msedge.exe",
                "BraveSoftware\\Brave-Browser\\Application\\brave.exe"].map(|path| Path::new(&root).join(path)))
            .collect()
    } else {
        ["google-chrome", "brave-browser", "microsoft-edge", "chromium", "chromium-browser"]
            .iter().map(|name| Path::new("/usr/bin").join(name)).collect()
    };
    candidates.into_iter().find(|path| path.is_file())
}

/// A window without address bar, in its own profile. It trusts only the accepted certificate,
/// and since the profile is separate the process ends with the window.
pub fn browser_command(server: &Server, settings: &Settings, token: &str, data: &Path) -> Result<Command, String> {
    let browser = find_browser().ok_or("Install Chrome, Edge or Brave to play in a browser window.")?;
    let mut command = Command::new(browser);
    command
        .args(["--no-first-run", "--no-default-browser-check", "--autoplay-policy=no-user-gesture-required"])
        .arg(format!("--user-data-dir={}", data.join("browser").display()));
    if let Some(key) = &server.public_key {
        command.arg(format!("--ignore-certificate-errors-spki-list={key}"));
    }
    command.arg(format!("--app={}", browser_url(server, settings, token)));
    Ok(command)
}

/// Run the player until it is closed. Returns an explanation when it failed to start or crashed.
pub fn run(mut command: Command, log: &Path) -> Result<(), String> {
    let output = std::fs::File::create(log).map_err(|e| format!("The log cannot be written: {e}"))?;
    let errors = output.try_clone().map_err(|e| e.to_string())?;
    let started = std::time::Instant::now();
    let status = command
        .stdin(Stdio::null()).stdout(output).stderr(errors)
        .status()
        .map_err(|e| format!("The player could not start: {e}"))?;
    if status.success() || (status.code().is_none() && started.elapsed().as_secs() > 10) {
        return Ok(());
    }
    let text = std::fs::read(log).map(|bytes| String::from_utf8_lossy(&bytes).into_owned()).unwrap_or_default();
    let reason = text.lines().rev().find(|line| line.to_lowercase().contains("error")).unwrap_or_default();
    let reason: String = reason.chars().filter(|c| !c.is_control()).take(200).collect();
    Err(format!("The player stopped unexpectedly. {reason} Details are in {}", log.display()))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn server() -> Server {
        Server {
            host: "192.0.2.1".into(), port: 8080, password: Some("the-password".into()),
            fingerprint: Some("AA:BB".into()), ..Default::default()
        }
    }

    #[test]
    fn the_password_never_leaves_the_application() {
        let arguments = native_arguments(&server(), &Settings::default(), "token").join(" ");
        let url = browser_url(&server(), &Settings::default(), "token");
        assert!(!arguments.contains("the-password") && !url.contains("the-password"));
        assert!(arguments.contains("--tls-fingerprint sha256:AA:BB") && arguments.ends_with("-- 192.0.2.1"));
        assert!(!arguments.contains("skip-verification"));
    }

    #[test]
    fn the_browser_opens_as_a_bare_player() {
        let url = browser_url(&Server { host: "fd00::1".into(), ..server() }, &Settings::default(), "a&b=c");
        assert!(url.starts_with("https://[fd00::1]:8080/webclient/#player=1&token=a%26b%3Dc&control=8081&"), "{url}");
    }

    #[test]
    fn ignores_placeholder_clients() {
        let dir = std::env::temp_dir().join(format!("kyber-player-test-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        for (content, valid) in [(&b""[..], false), (b"#!/bin/sh\n", false), (b"\x7fELF", true)] {
            std::fs::write(dir.join("client"), content).unwrap();
            assert_eq!(is_program(&dir.join("client")), valid);
        }
        std::fs::remove_dir_all(dir).unwrap();
    }
}
