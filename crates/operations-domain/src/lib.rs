//! Dominio de operaciones comerciales de Ledgeria.
//!
//! Describe hechos de negocio, pero no sustituye al ledger. Cada registro
//! financiero confirmado debe apuntar a un asiento contabilizado.

mod error;
mod models;

pub use error::OperationsError;
pub use models::*;
