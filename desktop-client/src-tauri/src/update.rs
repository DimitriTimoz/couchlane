//! The application follows its server: it installs the release with the version of the server,
//! and never a newer one, so both always come from the same build. The packages are signed.

use serde::Serialize;
use std::time::Duration;
use tauri::{ipc::Channel, AppHandle};
use tauri_plugin_updater::{Update, UpdaterExt};

const RELEASES: &str = match option_env!("COUCHLANE_RELEASES") {
    Some(address) => address,
    None => "https://github.com/DimitriTimoz/kyber-gaming/releases/download",
};

type Version = (u32, u32, u32);

/// ``2.1.0``, and nothing else: this becomes a part of an address.
fn parse(text: &str) -> Option<Version> {
    let mut parts = text.split('.').map(|part| {
        (!part.is_empty() && part.len() < 6 && part.bytes().all(|b| b.is_ascii_digit())).then(|| part.parse().ok()).flatten()
    });
    let version = (parts.next()??, parts.next()??, parts.next()??);
    parts.next().is_none().then_some(version)
}

#[derive(Debug, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Advice {
    /// They work together.
    Nothing,
    /// The server is newer, and the package for this device is there.
    Update,
    /// The server is too old for this application.
    ServerIsOld,
}

fn compare(own: Version, server: Version) -> Advice {
    if server > own {
        Advice::Update
    } else if server.0 < own.0 {
        Advice::ServerIsOld
    } else {
        Advice::Nothing
    }
}

async fn find(app: &AppHandle, version: &str) -> Result<Option<Update>, String> {
    let wanted = parse(version).ok_or("Unknown version")?;
    let address = format!("{RELEASES}/v{}.{}.{}/latest.json", wanted.0, wanted.1, wanted.2);
    let text = |error: tauri_plugin_updater::Error| error.to_string();
    let update = app.updater_builder()
        .endpoints(vec![address.parse().map_err(|_| "Invalid address")?]).map_err(text)?
        .timeout(Duration::from_secs(20))
        .build().map_err(text)?
        .check().await.map_err(text)?;
    Ok(update.filter(|update| parse(&update.version) == Some(wanted)))
}

pub async fn advice(app: &AppHandle, version: &str) -> Advice {
    let (Some(own), Some(server)) = (parse(env!("CARGO_PKG_VERSION")), parse(version)) else { return Advice::Nothing };
    match compare(own, server) {
        // Without a connection to the internet, or before the release is complete, nothing is said.
        Advice::Update if !matches!(find(app, version).await, Ok(Some(_))) => Advice::Nothing,
        advice => advice,
    }
}

/// Download the release and start it. Returns only when that failed.
pub async fn install(app: &AppHandle, version: &str, progress: &Channel<u64>) -> Result<(), String> {
    let mut update = find(app, version).await?.ok_or("This version is not available")?;
    // The time to answer is short, but the package is large.
    update.timeout = Some(Duration::from_secs(3600));
    let (mut received, mut shown) = (0u64, 0u64);
    let package = update.download(|length, total| {
        received += length as u64;
        let percent = total.filter(|total| *total > 0).map_or(0, |total| received * 100 / total);
        if percent > shown {
            shown = percent;
            let _ = progress.send(percent);
        }
    }, || {}).await.map_err(|error| error.to_string())?;
    let _ = progress.send(100);
    // It can wait for a password of the system.
    tauri::async_runtime::spawn_blocking(move || update.install(package)).await
        .map_err(|error| error.to_string())?.map_err(|error| error.to_string())?;
    app.restart()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_versions() {
        assert_eq!(parse("2.10.3"), Some((2, 10, 3)));
        for bad in ["", "2", "2.1", "2.1.0.4", "2.1.x", "../../x", "2.1.0/..", "2..0", "+1.0.0", "unknown", "2.1.0-dev", "999999.0.0"] {
            assert_eq!(parse(bad), None, "{bad}");
        }
    }

    #[test]
    fn the_application_follows_its_server() {
        assert_eq!(compare((2, 0, 0), (2, 0, 1)), Advice::Update);
        assert_eq!(compare((2, 9, 0), (2, 10, 0)), Advice::Update);
        assert_eq!(compare((2, 0, 0), (3, 0, 0)), Advice::Update);
        assert_eq!(compare((2, 1, 0), (2, 1, 0)), Advice::Nothing);
        assert_eq!(compare((2, 1, 0), (2, 0, 0)), Advice::Nothing);
        assert_eq!(compare((3, 0, 0), (2, 9, 9)), Advice::ServerIsOld);
    }
}
