use std::fmt::Write as _;
use std::fs;
use std::path::Path;
use std::time::{SystemTime, UNIX_EPOCH};

use base64::engine::general_purpose::{STANDARD, URL_SAFE_NO_PAD};
use base64::Engine;
use chrono::{DateTime, Utc};
use ed25519_dalek::{Signature, Verifier, VerifyingKey};
use reqwest::{Client, Response};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

const CLOCK_SKEW_TOLERANCE_SECONDS: i64 = 300;

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct AccessStatus {
    pub status: String,
    pub trial_expires_at: Option<String>,
    pub lease_expires_at: Option<String>,
    pub message: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
struct AccessStore {
    trial_lease: Option<String>,
    last_observed_unix: Option<i64>,
}

#[derive(Debug, Deserialize)]
struct TrialClaims {
    schema: u8,
    #[serde(rename = "type")]
    token_type: String,
    trial_id: String,
    device_digest: String,
    issued_at: String,
    trial_expires_at: String,
    lease_expires_at: String,
}

#[derive(Debug, Serialize)]
struct RequestCodeBody<'a> {
    email: &'a str,
    device_digest: &'a str,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct RequestCodeResult {
    #[serde(rename(deserialize = "verification_id", serialize = "verificationId"))]
    pub verification_id: String,
    #[serde(rename(deserialize = "expires_in_seconds", serialize = "expiresInSeconds"))]
    pub expires_in_seconds: i64,
}

#[derive(Debug, Serialize)]
struct StartTrialBody<'a> {
    verification_id: &'a str,
    email: &'a str,
    device_digest: &'a str,
    code: &'a str,
}

#[derive(Debug, Serialize)]
struct RefreshTrialBody<'a> {
    lease: &'a str,
    device_digest: &'a str,
}

#[derive(Debug, Deserialize)]
struct TrialLeaseApiResponse {
    status: String,
    trial_id: String,
    trial_expires_at: String,
    lease_expires_at: String,
    lease: String,
}

#[derive(Debug, Deserialize)]
struct ApiErrorEnvelope {
    detail: ApiErrorDetail,
}

#[derive(Debug, Deserialize)]
struct ApiErrorDetail {
    code: String,
    message: String,
}

fn api_url() -> String {
    std::env::var("KENJIBALANCE_LICENSE_API_URL")
        .ok()
        .filter(|value| !value.trim().is_empty())
        .or_else(|| option_env!("KENJIBALANCE_LICENSE_API_URL").map(str::to_owned))
        .unwrap_or_else(|| "http://127.0.0.1:8000".to_string())
        .trim_end_matches('/')
        .to_string()
}

fn public_key_b64() -> Option<String> {
    std::env::var("KENJIBALANCE_LICENSE_PUBLIC_KEY_B64")
        .ok()
        .filter(|value| !value.trim().is_empty())
        .or_else(|| option_env!("KENJIBALANCE_LICENSE_PUBLIC_KEY_B64").map(str::to_owned))
}

fn ensure_configuration() -> Result<(), String> {
    if public_key_b64().is_none() {
        return Err(
            "CONFIGURATION_ERROR|La clave pública del servicio de licencias no está configurada."
                .to_string(),
        );
    }
    Ok(())
}

fn now_unix() -> Result<i64, String> {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|duration| duration.as_secs() as i64)
        .map_err(|_| "El reloj del sistema no es válido.".to_string())
}

fn parse_unix(value: &str) -> Result<i64, String> {
    DateTime::parse_from_rfc3339(value)
        .map(|date| date.with_timezone(&Utc).timestamp())
        .map_err(|_| "El certificado de prueba contiene una fecha inválida.".to_string())
}

fn read_store(path: &Path) -> Result<AccessStore, String> {
    if !path.exists() {
        return Ok(AccessStore::default());
    }
    let content = fs::read_to_string(path)
        .map_err(|error| format!("No se pudo leer el estado de acceso: {error}"))?;
    serde_json::from_str(&content)
        .map_err(|error| format!("El estado de acceso local está dañado: {error}"))
}

fn write_store(path: &Path, store: &AccessStore) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)
            .map_err(|error| format!("No se pudo crear el directorio de acceso: {error}"))?;
    }
    let content = serde_json::to_vec(store)
        .map_err(|error| format!("No se pudo serializar el estado de acceso: {error}"))?;
    fs::write(path, content)
        .map_err(|error| format!("No se pudo guardar el estado de acceso: {error}"))
}

#[cfg(target_os = "linux")]
fn machine_identifier() -> Result<String, String> {
    for path in ["/etc/machine-id", "/var/lib/dbus/machine-id"] {
        if let Ok(value) = fs::read_to_string(path) {
            let value = value.trim();
            if !value.is_empty() {
                return Ok(value.to_string());
            }
        }
    }
    Err("No se pudo obtener la identidad estable de este equipo Linux.".to_string())
}

#[cfg(target_os = "windows")]
fn machine_identifier() -> Result<String, String> {
    use winreg::enums::{HKEY_LOCAL_MACHINE, KEY_READ, KEY_WOW64_64KEY};
    use winreg::RegKey;

    let hklm = RegKey::predef(HKEY_LOCAL_MACHINE);
    let key = hklm
        .open_subkey_with_flags(
            r"SOFTWARE\Microsoft\Cryptography",
            KEY_READ | KEY_WOW64_64KEY,
        )
        .map_err(|error| format!("No se pudo abrir MachineGuid: {error}"))?;
    key.get_value::<String, _>("MachineGuid")
        .map_err(|error| format!("No se pudo leer MachineGuid: {error}"))
}

#[cfg(not(any(target_os = "linux", target_os = "windows")))]
fn machine_identifier() -> Result<String, String> {
    Err("KenjiBalance licensing solo admite Windows y Linux en esta versión.".to_string())
}

pub fn device_digest() -> Result<String, String> {
    let source = machine_identifier()?;
    let mut hasher = Sha256::new();
    hasher.update(b"kenjibalance-device-v1:");
    hasher.update(source.trim().as_bytes());
    let digest = hasher.finalize();
    let mut encoded = String::with_capacity(64);
    for byte in digest {
        write!(&mut encoded, "{byte:02x}")
            .map_err(|error| format!("No se pudo codificar la identidad del equipo: {error}"))?;
    }
    Ok(encoded)
}

fn verify_trial_lease(token: &str) -> Result<TrialClaims, String> {
    let public_key = public_key_b64().ok_or_else(|| {
        "La clave pública del servicio de licencias no está configurada.".to_string()
    })?;
    let mut parts = token.split('.');
    if parts.next() != Some("kb1") {
        return Err("El certificado de prueba usa una versión desconocida.".to_string());
    }
    let payload_encoded = parts
        .next()
        .ok_or_else(|| "El certificado de prueba está incompleto.".to_string())?;
    let signature_encoded = parts
        .next()
        .ok_or_else(|| "El certificado de prueba está incompleto.".to_string())?;
    if parts.next().is_some() {
        return Err("El certificado de prueba está mal formado.".to_string());
    }

    let payload = URL_SAFE_NO_PAD
        .decode(payload_encoded)
        .map_err(|_| "El certificado de prueba está mal codificado.".to_string())?;
    let signature_bytes = URL_SAFE_NO_PAD
        .decode(signature_encoded)
        .map_err(|_| "La firma del certificado está mal codificada.".to_string())?;
    let public_bytes = STANDARD
        .decode(public_key.trim())
        .map_err(|_| "La clave pública configurada no es válida.".to_string())?;
    let public_array: [u8; 32] = public_bytes
        .try_into()
        .map_err(|_| "La clave pública debe ser Ed25519 de 32 bytes.".to_string())?;
    let verifying_key = VerifyingKey::from_bytes(&public_array)
        .map_err(|_| "La clave pública Ed25519 no es válida.".to_string())?;
    let signature = Signature::from_slice(&signature_bytes)
        .map_err(|_| "La firma Ed25519 no tiene el tamaño esperado.".to_string())?;
    verifying_key
        .verify(&payload, &signature)
        .map_err(|_| "La firma del certificado de prueba no es válida.".to_string())?;

    let claims: TrialClaims = serde_json::from_slice(&payload)
        .map_err(|_| "El contenido del certificado de prueba no es válido.".to_string())?;
    if claims.schema != 1 || claims.token_type != "trial" || claims.trial_id.is_empty() {
        return Err("El certificado no corresponde a una prueba de KenjiBalance.".to_string());
    }
    Ok(claims)
}

fn configuration_error(message: String) -> AccessStatus {
    AccessStatus {
        status: "CONFIGURATION_ERROR".to_string(),
        trial_expires_at: None,
        lease_expires_at: None,
        message: Some(message),
    }
}

pub fn access_status(state_path: &Path) -> AccessStatus {
    let mut store = match read_store(state_path) {
        Ok(store) => store,
        Err(error) => return configuration_error(error),
    };
    let Some(lease) = store.trial_lease.as_deref() else {
        return AccessStatus {
            status: "TRIAL_REQUIRED".to_string(),
            trial_expires_at: None,
            lease_expires_at: None,
            message: None,
        };
    };
    let claims = match verify_trial_lease(lease) {
        Ok(claims) => claims,
        Err(error) => {
            return AccessStatus {
                status: "ONLINE_REQUIRED".to_string(),
                trial_expires_at: None,
                lease_expires_at: None,
                message: Some(error),
            }
        }
    };
    let local_digest = match device_digest() {
        Ok(value) => value,
        Err(error) => return configuration_error(error),
    };
    if claims.device_digest != local_digest {
        return AccessStatus {
            status: "ONLINE_REQUIRED".to_string(),
            trial_expires_at: Some(claims.trial_expires_at),
            lease_expires_at: Some(claims.lease_expires_at),
            message: Some("Este certificado de prueba pertenece a otro dispositivo.".to_string()),
        };
    }

    let now = match now_unix() {
        Ok(value) => value,
        Err(error) => return configuration_error(error),
    };
    let issued_at = match parse_unix(&claims.issued_at) {
        Ok(value) => value,
        Err(error) => return configuration_error(error),
    };
    let trial_expires = match parse_unix(&claims.trial_expires_at) {
        Ok(value) => value,
        Err(error) => return configuration_error(error),
    };
    let lease_expires = match parse_unix(&claims.lease_expires_at) {
        Ok(value) => value,
        Err(error) => return configuration_error(error),
    };

    let minimum_reasonable_time = store.last_observed_unix.unwrap_or(issued_at).max(issued_at);
    if now + CLOCK_SKEW_TOLERANCE_SECONDS < minimum_reasonable_time {
        return AccessStatus {
            status: "ONLINE_REQUIRED".to_string(),
            trial_expires_at: Some(claims.trial_expires_at),
            lease_expires_at: Some(claims.lease_expires_at),
            message: Some("Se detectó un cambio hacia atrás en el reloj del sistema.".to_string()),
        };
    }
    if now >= trial_expires {
        return AccessStatus {
            status: "TRIAL_EXPIRED".to_string(),
            trial_expires_at: Some(claims.trial_expires_at),
            lease_expires_at: Some(claims.lease_expires_at),
            message: None,
        };
    }
    if now >= lease_expires {
        return AccessStatus {
            status: "ONLINE_REQUIRED".to_string(),
            trial_expires_at: Some(claims.trial_expires_at),
            lease_expires_at: Some(claims.lease_expires_at),
            message: Some("La prueba necesita verificarse por Internet para continuar.".to_string()),
        };
    }

    store.last_observed_unix = Some(store.last_observed_unix.unwrap_or(now).max(now));
    let _ = write_store(state_path, &store);
    AccessStatus {
        status: "TRIAL_ACTIVE".to_string(),
        trial_expires_at: Some(claims.trial_expires_at),
        lease_expires_at: Some(claims.lease_expires_at),
        message: None,
    }
}

async fn api_error(response: Response) -> String {
    let status = response.status();
    match response.json::<ApiErrorEnvelope>().await {
        Ok(error) => format!("{}|{}", error.detail.code, error.detail.message),
        Err(_) => format!("SERVER_ERROR|El servicio de licencias respondió con {status}."),
    }
}

pub async fn request_trial_code(email: &str) -> Result<RequestCodeResult, String> {
    ensure_configuration()?;
    let digest = device_digest()?;
    let response = Client::new()
        .post(format!("{}/v1/trials/request-code", api_url()))
        .json(&RequestCodeBody {
            email,
            device_digest: &digest,
        })
        .send()
        .await
        .map_err(|error| format!("SERVER_UNREACHABLE|No se pudo contactar el servicio: {error}"))?;
    if !response.status().is_success() {
        return Err(api_error(response).await);
    }
    response
        .json::<RequestCodeResult>()
        .await
        .map_err(|error| format!("SERVER_ERROR|Respuesta inválida del servicio: {error}"))
}

fn persist_api_lease(state_path: &Path, response: &TrialLeaseApiResponse) -> Result<AccessStatus, String> {
    if response.status != "TRIAL_ACTIVE" || response.trial_id.is_empty() {
        return Err("SERVER_ERROR|El servicio devolvió un estado de prueba inesperado.".to_string());
    }
    let claims = verify_trial_lease(&response.lease)
        .map_err(|error| format!("INVALID_CERTIFICATE|{error}"))?;
    if claims.trial_expires_at != response.trial_expires_at
        || claims.lease_expires_at != response.lease_expires_at
    {
        return Err("INVALID_CERTIFICATE|El certificado no coincide con la respuesta del servidor.".to_string());
    }
    let now = now_unix().map_err(|error| format!("CLOCK_ERROR|{error}"))?;
    write_store(
        state_path,
        &AccessStore {
            trial_lease: Some(response.lease.clone()),
            last_observed_unix: Some(now),
        },
    )
    .map_err(|error| format!("LOCAL_STATE_ERROR|{error}"))?;
    Ok(access_status(state_path))
}

pub async fn start_trial(
    state_path: &Path,
    verification_id: &str,
    email: &str,
    code: &str,
) -> Result<AccessStatus, String> {
    ensure_configuration()?;
    let digest = device_digest()?;
    let response = Client::new()
        .post(format!("{}/v1/trials/start", api_url()))
        .json(&StartTrialBody {
            verification_id,
            email,
            device_digest: &digest,
            code,
        })
        .send()
        .await
        .map_err(|error| format!("SERVER_UNREACHABLE|No se pudo contactar el servicio: {error}"))?;
    if !response.status().is_success() {
        return Err(api_error(response).await);
    }
    let lease = response
        .json::<TrialLeaseApiResponse>()
        .await
        .map_err(|error| format!("SERVER_ERROR|Respuesta inválida del servicio: {error}"))?;
    persist_api_lease(state_path, &lease)
}

pub async fn refresh_trial(state_path: &Path) -> Result<AccessStatus, String> {
    ensure_configuration()?;
    let store = read_store(state_path).map_err(|error| format!("LOCAL_STATE_ERROR|{error}"))?;
    let lease = store
        .trial_lease
        .ok_or_else(|| "TRIAL_NOT_STARTED|No existe una prueba local para verificar.".to_string())?;
    let digest = device_digest()?;
    let response = Client::new()
        .post(format!("{}/v1/trials/refresh", api_url()))
        .json(&RefreshTrialBody {
            lease: &lease,
            device_digest: &digest,
        })
        .send()
        .await
        .map_err(|error| format!("SERVER_UNREACHABLE|No se pudo contactar el servicio: {error}"))?;
    if !response.status().is_success() {
        return Err(api_error(response).await);
    }
    let refreshed = response
        .json::<TrialLeaseApiResponse>()
        .await
        .map_err(|error| format!("SERVER_ERROR|Respuesta inválida del servicio: {error}"))?;
    persist_api_lease(state_path, &refreshed)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn digest_is_stable_for_same_source() {
        let mut first = Sha256::new();
        first.update(b"kenjibalance-device-v1:");
        first.update(b"machine");
        let first = first.finalize();

        let mut second = Sha256::new();
        second.update(b"kenjibalance-device-v1:");
        second.update(b"machine");
        let second = second.finalize();

        assert_eq!(&first[..], &second[..]);
    }
}
