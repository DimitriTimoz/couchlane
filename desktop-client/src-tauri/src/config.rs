//! Servers and settings, stored in one file that only the user can read.

use serde::{Deserialize, Deserializer, Serialize};
use std::{fs, io::Write, path::PathBuf};

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Server {
    pub id: String,
    pub name: String,
    pub host: String,
    pub port: u16,
    pub control_port: Option<u16>,
    #[serde(rename = "auth_user")]
    pub user: Option<String>,
    #[serde(rename = "auth_password")]
    pub password: Option<String>,
    /// SHA-256 of the self-signed certificate the user accepted.
    pub fingerprint: Option<String>,
    /// Base64 SHA-256 of its public key, the form Chromium expects.
    pub public_key: Option<String>,
    /// Hardware address of its network card, to wake it up.
    pub network_card: Option<String>,
    /// Used instead of the common settings, for example for a server far away.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub settings: Option<Settings>,
}

impl Server {
    pub fn control_port(&self) -> u16 {
        // Behind a reverse proxy everything shares the HTTPS port.
        self.control_port.unwrap_or(if self.port == 443 { 443 } else { 8081 })
    }

    /// Whether the server looks like it is on the same network.
    pub fn is_local(&self) -> bool {
        match self.host.parse::<std::net::IpAddr>() {
            Ok(std::net::IpAddr::V4(ip)) => ip.is_private() || ip.is_link_local() || ip.is_loopback(),
            Ok(std::net::IpAddr::V6(ip)) => ip.is_loopback() || matches!(ip.segments()[0] & 0xffc0, 0xfe80 | 0xfc00..=0xfdc0),
            Err(_) => !self.host.contains('.') || [".local", ".lan", ".home", ".internal"].iter().any(|end| self.host.ends_with(end)),
        }
    }

    /// The host as written in a URL: IPv6 addresses need brackets.
    pub fn url_host(&self) -> String {
        if self.host.contains(':') { format!("[{}]", self.host) } else { self.host.clone() }
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Settings {
    /// "auto", "screen", "server" or "<width>x<height>".
    pub resolution: String,
    #[serde(alias = "refresh_rate", deserialize_with = "number")]
    pub rate: u32,
    /// 0 chooses for the user.
    #[serde(deserialize_with = "number")]
    pub bitrate: u32,
    pub codec: String,
    /// "quic" or "websocket".
    pub transport: String,
    /// "native" or "browser".
    #[serde(alias = "player_mode")]
    pub player: String,
    pub stats: bool,
}

impl Default for Settings {
    fn default() -> Self {
        Self {
            resolution: "auto".into(),
            rate: 60,
            bitrate: 0,
            codec: "h264".into(),
            transport: "quic".into(),
            player: "native".into(),
            stats: false,
        }
    }
}

impl Settings {
    /// Replace anything unknown, for example from an older version, with a safe value.
    pub fn cleaned(mut self) -> Self {
        let default = Self::default();
        if !["auto", "screen", "server"].contains(&self.resolution.as_str()) && self.size().is_none() {
            self.resolution = default.resolution;
        }
        if !(24..=240).contains(&self.rate) {
            self.rate = default.rate;
        }
        if self.bitrate != 0 && !(1_000_000..=500_000_000).contains(&self.bitrate) {
            self.bitrate = default.bitrate;
        }
        for (value, allowed, fallback) in [
            (&mut self.codec, ["h264", "hevc"], default.codec),
            (&mut self.transport, ["quic", "websocket"], default.transport),
            (&mut self.player, ["native", "browser"], default.player),
        ] {
            if !allowed.contains(&value.as_str()) {
                *value = fallback;
            }
        }
        self
    }

    pub fn size(&self) -> Option<(u32, u32)> {
        let (width, height) = self.resolution.split_once('x')?;
        let (width, height) = (width.parse().ok()?, height.parse().ok()?);
        ((320..=7680).contains(&width) && (200..=4320).contains(&height)).then_some((width, height))
    }
}

/// Versions up to 1.0.5 stored the numbers as text.
fn number<'de, D: Deserializer<'de>>(deserializer: D) -> Result<u32, D::Error> {
    let value = serde_json::Value::deserialize(deserializer)?;
    let number = value.as_u64().or_else(|| value.as_str()?.trim().parse().ok());
    Ok(number.and_then(|n| u32::try_from(n).ok()).unwrap_or(0))
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct Config {
    pub servers: Vec<Server>,
    pub settings: Settings,
}

impl Config {
    /// The settings for this server.
    pub fn settings_of(&self, server: &Server) -> Settings {
        server.settings.as_ref().unwrap_or(&self.settings).clone()
    }

    /// Change the common settings, or those of one server. Common settings chosen
    /// from a server replace its own ones.
    pub fn set_settings(&mut self, settings: Settings, id: Option<&str>, own: bool) -> Result<(), String> {
        let settings = settings.cleaned();
        if let Some(id) = id {
            let server = self.servers.iter_mut().find(|server| server.id == id).ok_or("This server no longer exists.")?;
            server.settings = own.then(|| settings.clone());
        }
        if !own {
            self.settings = settings;
        }
        Ok(())
    }
}

fn path() -> Result<PathBuf, String> {
    let dir = dirs::config_dir().ok_or("The configuration folder was not found")?.join("kyber");
    fs::create_dir_all(&dir).map_err(|e| format!("The configuration folder cannot be created: {e}"))?;
    Ok(dir.join("config.json"))
}

pub fn parse(text: &str) -> Result<Config, serde_json::Error> {
    let mut config: Config = serde_json::from_str(text)?;
    config.settings = config.settings.cleaned();
    for server in &mut config.servers {
        server.settings = server.settings.take().map(Settings::cleaned);
    }
    Ok(config)
}

pub fn load() -> Config {
    let Ok(path) = path() else { return Config::default() };
    let Ok(text) = fs::read_to_string(&path) else { return Config::default() };
    parse(&text).unwrap_or_else(|error| {
        // Keep the unreadable file, the next save would otherwise erase the servers.
        eprintln!("[kyber] {} is not valid ({error}), it is kept as config.json.broken", path.display());
        let _ = fs::rename(&path, path.with_extension("json.broken"));
        Config::default()
    })
}

pub fn save(config: &Config) -> Result<(), String> {
    write(&path()?, config).map_err(|e| format!("The settings could not be saved: {e}"))
}

fn write(path: &std::path::Path, config: &Config) -> std::io::Result<()> {
    let part = path.with_extension("json.part");
    let _ = fs::remove_file(&part);
    let mut options = fs::OpenOptions::new();
    options.write(true).create_new(true);
    #[cfg(unix)]
    std::os::unix::fs::OpenOptionsExt::mode(&mut options, 0o600);
    let mut file = options.open(&part)?;
    file.write_all(&serde_json::to_vec_pretty(config)?)?;
    file.sync_all()?;
    drop(file);
    fs::rename(&part, path)
}

/// Read "host", "host:port", "https://host:port/path" or an IPv6 address.
pub fn parse_address(text: &str) -> Result<(String, u16), String> {
    let text = text.trim();
    let bare = text.strip_prefix("https://").or_else(|| text.strip_prefix("http://")).unwrap_or(text);
    let bare = bare.split(['/', '?', '#']).next().unwrap_or_default();
    let is_ipv6 = bare.parse::<std::net::Ipv6Addr>().is_ok();
    let full = if is_ipv6 { format!("https://[{bare}]") } else { format!("https://{bare}") };
    let url = tauri::Url::parse(&full).map_err(|_| "This address is not valid")?;
    if !url.username().is_empty() || url.password().is_some() {
        return Err("This address is not valid".into());
    }
    let host = url.host_str().ok_or("Enter the address of the server")?.trim_matches(['[', ']']).to_string();
    if host.starts_with('-') {
        return Err("This address is not valid".into());
    }
    // The URL parser drops ":443", which is a choice here: the default is 8080.
    let port = if bare.ends_with(":443") && !is_ipv6 { 443 } else { url.port().unwrap_or(8080) };
    Ok((host, port))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_the_configuration_of_older_versions() {
        let config = parse(
            r#"{"servers":[{"id":"a","name":"Rig","host":"rig.lan","port":8080,"control_port":8081,"icon":null,
                "auth_user":"gamer","auth_password":"secret"}],
                "settings":{"resolution":"native","refresh_rate":"120","bitrate":"40000000","codec":"h264",
                "kymux_video":"gopstream","kymux_audio":"unreliable_fec","audio_buffer":"80","tls_skip":true,
                "force_xbox":true,"keyboard_grab":true,"player_mode":"in_app","hud_overlay":true}}"#,
        )
        .unwrap();
        assert_eq!(config.servers[0].password.as_deref(), Some("secret"));
        assert_eq!(config.settings, Settings { rate: 120, bitrate: 40_000_000, ..Default::default() });
    }

    #[test]
    fn replaces_invalid_settings() {
        let settings = parse(r#"{"settings":{"resolution":"9x9","rate":9999,"bitrate":"x","codec":"--help"}}"#).unwrap().settings;
        assert_eq!(settings, Settings::default());
    }

    #[test]
    fn a_server_can_have_its_own_settings() {
        let mut config = parse(r#"{"servers":[{"id":"home"},{"id":"far","settings":{"rate":30,"codec":"--help"}}]}"#).unwrap();
        let rate = |config: &Config, i: usize| config.settings_of(&config.servers[i]).rate;
        assert_eq!((rate(&config, 0), rate(&config, 1)), (60, 30));
        assert_eq!(config.settings_of(&config.servers[1]).codec, "h264");
        let fast = Settings { rate: 120, ..Default::default() };
        config.set_settings(fast.clone(), Some("home"), true).unwrap();
        assert_eq!((rate(&config, 0), rate(&config, 1), config.settings.rate), (120, 30, 60));
        // Back to the common ones.
        config.set_settings(Settings { rate: 90, ..fast.clone() }, Some("home"), false).unwrap();
        assert_eq!((rate(&config, 0), rate(&config, 1), config.settings.rate), (90, 30, 90));
        config.set_settings(fast.clone(), None, false).unwrap();
        assert_eq!((rate(&config, 0), rate(&config, 1)), (120, 30));
        assert!(config.set_settings(fast, Some("gone"), true).is_err());
    }

    #[test]
    fn knows_the_local_network() {
        for (host, local) in [
            ("192.168.1.9", true), ("203.0.113.4", false), ("rig", true), ("rig.lan", true), ("play.example.com", false),
            ("fd00::1", true), ("fe80::1", true), ("2001:db8::1", false),
        ] {
            assert_eq!(Server { host: host.into(), ..Default::default() }.is_local(), local, "{host}");
        }
    }

    #[test]
    fn reads_addresses() {
        for (text, host, port) in [
            ("192.0.2.10", "192.0.2.10", 8080),
            (" gaming.local:9000 ", "gaming.local", 9000),
            ("https://gaming.example.com:443/webclient/", "gaming.example.com", 443),
            ("https://192.0.2.10:8080/webclient", "192.0.2.10", 8080),
            ("fd00::1", "fd00::1", 8080),
            ("[fd00::1]:9000", "fd00::1", 9000),
        ] {
            assert_eq!(parse_address(text), Ok((host.to_string(), port)), "{text}");
        }
        // The last one could be read as an option by the player.
        for text in ["", "https://", "user@host", "a b", "host:99999", "--tls-skip-verification"] {
            assert!(parse_address(text).is_err(), "{text}");
        }
    }

    #[test]
    fn saves_a_private_file() {
        let path = std::env::temp_dir().join(format!("kyber-config-test-{}.json", std::process::id()));
        write(&path, &Config::default()).unwrap();
        write(&path, &Config::default()).unwrap();
        #[cfg(unix)]
        assert_eq!(std::os::unix::fs::PermissionsExt::mode(&fs::metadata(&path).unwrap().permissions()) & 0o777, 0o600);
        parse(&fs::read_to_string(&path).unwrap()).unwrap();
        fs::remove_file(path).unwrap();
    }
}
