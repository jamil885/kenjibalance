//! Tipos y constantes transversales de bajo acoplamiento.
//!
//! Este crate no contiene reglas contables. Su objetivo es compartir contratos
//! de infraestructura sin introducir dependencias desde el dominio hacia la UI.

pub const APP_NAME: &str = "KenjiBalance";
pub const DEFAULT_COUNTRY_CODE: &str = "PA";
pub const DEFAULT_BASE_CURRENCY: &str = "USD";
pub const DEFAULT_TIMEZONE: &str = "America/Panama";

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RuntimeEnvironment {
    Development,
    Test,
    Production,
}

impl RuntimeEnvironment {
    pub fn from_env(value: Option<&str>) -> Self {
        match value {
            Some("production") => Self::Production,
            Some("test") => Self::Test,
            _ => Self::Development,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::RuntimeEnvironment;

    #[test]
    fn unknown_environment_defaults_to_development() {
        assert_eq!(
            RuntimeEnvironment::from_env(Some("other")),
            RuntimeEnvironment::Development
        );
        assert_eq!(
            RuntimeEnvironment::from_env(None),
            RuntimeEnvironment::Development
        );
    }
}
