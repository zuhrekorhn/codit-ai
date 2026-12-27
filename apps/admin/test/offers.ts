// Testlerin kullandığı örnek plan.
import type { Plan } from "@codit/api-client";

export const plan = (changes: Partial<Plan> = {}): Plan => ({
  id: "p1",
  name: "Temel",
  price_usd_cents: 1000,
  millicredits: 6_000_000,
  features: [],
  is_active: false,
  updated_at: "2026-12-27T10:00:00.123456Z",
  ...changes,
});
