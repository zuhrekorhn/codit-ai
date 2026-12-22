"""İşlem geçmişinin konuları ve her konunun işlemleri (contracts/openapi/billing.yaml)."""

AUDIT_TOPICS = {
    "credits": ("credit.granted", "credit.revoked"),
    "limits": ("spending_limits.updated",),
}
