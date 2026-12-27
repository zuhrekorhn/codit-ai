"""İşlem geçmişinin konuları ve her konunun işlemleri (contracts/openapi/billing.yaml)."""

AUDIT_TOPICS = {
    "credits": (
        "credit.granted",
        "credit.revoked",
        "welcome_credit.updated",
        "credit_rate.updated",
    ),
    "plans": (
        "plan.created",
        "plan.updated",
        "credit_pack.created",
        "credit_pack.updated",
    ),
    "limits": ("spending_limits.updated",),
}
