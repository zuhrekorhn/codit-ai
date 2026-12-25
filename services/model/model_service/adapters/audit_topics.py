"""İşlem geçmişinin konuları ve her konunun işlemleri (contracts/openapi/model.yaml)."""

AUDIT_TOPICS = {
    "models": (
        "model.created",
        "model.updated",
        "model.activated",
        "model.deactivated",
        "model.image_options_changed",
    ),
    "providers": (
        "provider.key_saved",
        "provider.key_renamed",
        "provider.key_opened",
        "provider.key_closed",
        "provider.key_removed",
        "provider.key_model_opened",
        "provider.key_model_closed",
        "provider.key_change_failed",
    ),
    "prices": ("model.price_created", "model.price_deleted", "model.price_rejected"),
    "rules": ("routing_rule.created", "routing_rule.updated", "routing_rule.deleted"),
    "prompts": ("system_prompt.created", "system_prompt.eval_noted", "system_prompt.published"),
    "evals": (
        "eval_run.started",
        "eval_run.cancelled",
        "eval_reading.started",
        "eval_reading.finished",
    ),
}
