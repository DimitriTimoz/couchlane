//! Requests to the control API of a server.
//!
//! Home servers use a self-signed certificate. The first one is shown to the user, and once
//! accepted it is the only one trusted for that server. A certificate from a public
//! authority is accepted as usual.

use crate::config::Server;
use base64::prelude::*;
use reqwest::{Client, Method, Response, StatusCode};
use rustls::client::danger::{HandshakeSignatureValid, ServerCertVerified, ServerCertVerifier};
use rustls::client::WebPkiServerVerifier;
use rustls::pki_types::{CertificateDer, ServerName, UnixTime};
use rustls::{CertificateError, DigitallySignedStruct, RootCertStore, SignatureScheme};
use serde::Serialize;
use sha2::{Digest, Sha256};
use std::collections::HashMap;
use std::sync::{Arc, Mutex, OnceLock};
use std::time::Duration;

#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Certificate {
    pub fingerprint: String,
    pub public_key: String,
}

impl Certificate {
    fn read(der: &[u8]) -> Option<Self> {
        let (_, certificate) = x509_parser::parse_x509_certificate(der).ok()?;
        Some(Self {
            fingerprint: Sha256::digest(der).iter().map(|b| format!("{b:02X}")).collect::<Vec<_>>().join(":"),
            public_key: BASE64_STANDARD.encode(Sha256::digest(certificate.public_key().raw)),
        })
    }
}

#[derive(Debug)]
struct Verifier {
    public: Option<Arc<WebPkiServerVerifier>>,
    provider: Arc<rustls::crypto::CryptoProvider>,
    pinned: Option<String>,
    seen: Arc<Mutex<Option<Certificate>>>,
}

impl ServerCertVerifier for Verifier {
    fn verify_server_cert(
        &self, end_entity: &CertificateDer<'_>, intermediates: &[CertificateDer<'_>],
        name: &ServerName<'_>, ocsp: &[u8], now: UnixTime,
    ) -> Result<ServerCertVerified, rustls::Error> {
        let certificate = Certificate::read(end_entity).ok_or(CertificateError::BadEncoding)?;
        if self.pinned.as_ref() == Some(&certificate.fingerprint) {
            return Ok(ServerCertVerified::assertion());
        }
        if let Some(public) = &self.public {
            if public.verify_server_cert(end_entity, intermediates, name, ocsp, now).is_ok() {
                return Ok(ServerCertVerified::assertion());
            }
        }
        *self.seen.lock().unwrap() = Some(certificate);
        Err(CertificateError::UnknownIssuer.into())
    }

    // The signatures prove that the server owns the key of the certificate.
    fn verify_tls12_signature(
        &self, message: &[u8], cert: &CertificateDer<'_>, dss: &DigitallySignedStruct,
    ) -> Result<HandshakeSignatureValid, rustls::Error> {
        rustls::crypto::verify_tls12_signature(message, cert, dss, &self.provider.signature_verification_algorithms)
    }

    fn verify_tls13_signature(
        &self, message: &[u8], cert: &CertificateDer<'_>, dss: &DigitallySignedStruct,
    ) -> Result<HandshakeSignatureValid, rustls::Error> {
        rustls::crypto::verify_tls13_signature(message, cert, dss, &self.provider.signature_verification_algorithms)
    }

    fn supported_verify_schemes(&self) -> Vec<SignatureScheme> {
        self.provider.signature_verification_algorithms.supported_schemes()
    }
}

fn public_roots() -> Arc<RootCertStore> {
    static ROOTS: OnceLock<Arc<RootCertStore>> = OnceLock::new();
    ROOTS
        .get_or_init(|| {
            let mut roots = RootCertStore::empty();
            roots.add_parsable_certificates(rustls_native_certs::load_native_certs().certs);
            Arc::new(roots)
        })
        .clone()
}

/// Why a request failed. ``Untrusted`` lets the interface ask about the certificate.
#[derive(Debug, Clone, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum Failure {
    Untrusted { certificate: Certificate, changed: bool },
    Login { message: String },
    Refused { message: String },
    Unreachable { message: String },
}

pub struct Connection {
    client: Client,
    seen: Arc<Mutex<Option<Certificate>>>,
    base: String,
    key: (String, u16, Option<String>),
    token: tokio::sync::Mutex<Option<String>>,
}

impl Connection {
    fn new(server: &Server) -> Result<Self, String> {
        // The other provider needs a C toolchain on every platform.
        #[allow(deprecated)]
        let provider = Arc::new(rustls::crypto::ring::default_provider());
        let seen = Arc::new(Mutex::new(None));
        let verifier = Verifier {
            public: WebPkiServerVerifier::builder_with_provider(public_roots(), provider.clone()).build().ok(),
            provider: provider.clone(),
            pinned: server.fingerprint.clone(),
            seen: seen.clone(),
        };
        let tls = rustls::ClientConfig::builder_with_provider(provider)
            .with_safe_default_protocol_versions()
            .map_err(|e| e.to_string())?
            .dangerous()
            .with_custom_certificate_verifier(Arc::new(verifier))
            .with_no_client_auth();
        // No total timeout: large files take as long as they need while data keeps moving.
        let client = Client::builder()
            .use_preconfigured_tls(tls)
            .connect_timeout(Duration::from_secs(6))
            .read_timeout(Duration::from_secs(60))
            .redirect(reqwest::redirect::Policy::none())
            .no_proxy()
            .tcp_nodelay(true)
            .build()
            .map_err(|e| e.to_string())?;
        Ok(Self {
            client, seen,
            base: format!("https://{}:{}", server.url_host(), server.control_port()),
            key: Self::key(server),
            token: Default::default(),
        })
    }

    fn key(server: &Server) -> (String, u16, Option<String>) {
        (server.host.clone(), server.control_port(), server.fingerprint.clone())
    }

    /// Any answer, even an error page, once the certificate is trusted.
    async fn reach(&self, request: reqwest::RequestBuilder) -> Result<Response, Failure> {
        *self.seen.lock().unwrap() = None;
        request.send().await.map_err(|error| match self.seen.lock().unwrap().take() {
            Some(certificate) => Failure::Untrusted { certificate, changed: self.key.2.is_some() },
            None => Failure::Unreachable {
                message: if error.is_timeout() { "The server did not answer in time." } else { "The server cannot be reached." }.into(),
            },
        })
    }

    async fn send(&self, request: reqwest::RequestBuilder) -> Result<Response, Failure> {
        let response = self.reach(request).await?;
        let status = response.status();
        if status.is_success() {
            return Ok(response);
        }
        let body: serde_json::Value = response.json().await.unwrap_or_default();
        let message = body["error"].as_str().map_or_else(|| format!("The server answered {status}."), str::to_string);
        Err(match status {
            StatusCode::UNAUTHORIZED => Failure::Login { message },
            _ if status.is_client_error() && status != StatusCode::TOO_MANY_REQUESTS => Failure::Refused { message },
            _ => Failure::Unreachable { message },
        })
    }

    pub async fn ping(&self) -> Result<f64, Failure> {
        let started = std::time::Instant::now();
        // A server that is still starting answers with an error, and is there all the same.
        self.reach(self.client.get(format!("{}/api/health", self.base)).timeout(Duration::from_secs(6))).await?;
        Ok(started.elapsed().as_secs_f64() * 1000.0)
    }

    pub async fn login(&self, server: &Server) -> Result<String, Failure> {
        let (Some(user), Some(password)) = (&server.user, &server.password) else {
            return Err(Failure::Login { message: "Enter the user and the password of this server.".into() });
        };
        let body = serde_json::json!({ "user": user, "password": password });
        let request = self.client.post(format!("{}/api/auth/login", self.base)).json(&body);
        let answer: serde_json::Value = self.send(request).await?.json().await.unwrap_or_default();
        answer["token"].as_str().map(str::to_string).ok_or(Failure::Unreachable {
            message: "The server runs an older version of Couchlane. Update it first.".into(),
        })
    }

    /// Send a request to ``/api/...``, logging in when needed.
    pub async fn request(
        &self, server: &Server, method: Method, path: &str,
        fill: impl Fn(reqwest::RequestBuilder) -> reqwest::RequestBuilder,
    ) -> Result<Response, Failure> {
        for attempt in 0..2 {
            let token = {
                let mut token = self.token.lock().await;
                if token.is_none() {
                    *token = Some(self.login(server).await?);
                }
                token.clone().unwrap_or_default()
            };
            let request = self.client.request(method.clone(), format!("{}{path}", self.base)).bearer_auth(&token);
            match self.send(fill(request)).await {
                Err(Failure::Login { .. }) if attempt == 0 => {
                    // The token has expired. Another request may have renewed it already.
                    let mut current = self.token.lock().await;
                    if current.as_ref() == Some(&token) {
                        *current = None;
                    }
                }
                result => return result,
            }
        }
        unreachable!("the second attempt always returns")
    }
}

/// One connection per server, so its token and its sockets are reused.
#[derive(Default)]
pub struct Connections(Mutex<HashMap<String, Arc<Connection>>>);

impl Connections {
    pub fn get(&self, server: &Server) -> Result<Arc<Connection>, String> {
        let mut all = self.0.lock().unwrap();
        if let Some(connection) = all.get(&server.id) {
            if connection.key == Connection::key(server) {
                return Ok(connection.clone());
            }
        }
        let connection = Arc::new(Connection::new(server)?);
        all.insert(server.id.clone(), connection.clone());
        Ok(connection)
    }

    pub fn forget(&self, id: &str) {
        self.0.lock().unwrap().remove(id);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Needs ``python3 tests/dev_server.py``, see tests/desktop.sh.
    #[tokio::test]
    #[ignore]
    async fn trusts_only_the_accepted_certificate() {
        let port = std::env::var("COUCHLANE_TEST_PORT").unwrap().parse().unwrap();
        let mut server = Server {
            id: "a".into(), host: "127.0.0.1".into(), port: 8080, control_port: Some(port),
            user: Some("gamer".into()), password: Some("test-password".into()), ..Default::default()
        };
        let connections = Connections::default();
        let Err(Failure::Untrusted { certificate, changed: false }) = connections.get(&server).unwrap().ping().await else {
            panic!("an unknown certificate was accepted");
        };
        server.fingerprint = Some(certificate.fingerprint.replace(':', "").chars().rev().collect());
        let refused = connections.get(&server).unwrap().ping().await;
        assert!(matches!(refused, Err(Failure::Untrusted { changed: true, .. })), "{refused:?}");

        server.fingerprint = Some(certificate.fingerprint);
        let connection = connections.get(&server).unwrap();
        connection.ping().await.unwrap();
        let answer = connection.request(&server, Method::GET, "/api/system", |r| r).await.unwrap();
        assert!(answer.json::<serde_json::Value>().await.unwrap()["hostname"].is_string());
        *connection.token.lock().await = Some("expired".into());
        connection.request(&server, Method::GET, "/api/system", |r| r).await.unwrap();

        server.password = Some("wrong".into());
        let refused = Connection::new(&server).unwrap().request(&server, Method::GET, "/api/system", |r| r).await;
        assert!(matches!(refused, Err(Failure::Login { .. })), "{refused:?}");
    }
}
