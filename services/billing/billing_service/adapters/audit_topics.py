"""İşlem geçmişinin konuları ve her konunun işlemleri (contracts/openapi/billing.yaml)."""

AUDIT_TOPICS = {
    "credits": ("credit.granted", "credit.revoked", "welcome_credit.updated"),
    "limits": ("spending_limits.updated",),
}
