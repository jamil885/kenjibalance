use thiserror::Error;

#[derive(Debug, Error, PartialEq, Eq)]
pub enum OperationsError {
    #[error("el importe debe ser mayor que cero")]
    NonPositiveAmount,
    #[error("el impuesto no puede ser negativo")]
    NegativeTax,
    #[error("el valor residual debe ser menor que el costo del activo")]
    InvalidResidualValue,
    #[error("la vida útil debe ser mayor que cero")]
    InvalidUsefulLife,
    #[error("el texto obligatorio está vacío: {0}")]
    EmptyText(&'static str),
    #[error("la cuenta {account_id} no tiene el tipo requerido: {expected}")]
    AccountTypeMismatch {
        account_id: String,
        expected: &'static str,
    },
    #[error("la cuenta {0} no está disponible para contabilización")]
    AccountUnavailable(String),
    #[error("la cuenta de impuesto es obligatoria cuando existe impuesto")]
    MissingTaxAccount,
    #[error("no debe indicarse cuenta de impuesto cuando el impuesto es cero")]
    UnexpectedTaxAccount,
    #[error("el pago excede el saldo pendiente")]
    PaymentExceedsOpenBalance,
    #[error("el activo ya agotó su vida útil contable")]
    UsefulLifeExhausted,
    #[error("el activo ya está totalmente depreciado")]
    FullyDepreciated,
    #[error("la fecha de vencimiento no puede ser anterior a la fecha de emisión")]
    DueDateBeforeIssueDate,
    #[error("moneda inválida")]
    InvalidCurrency,
}
