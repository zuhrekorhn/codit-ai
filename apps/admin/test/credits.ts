// Testlerin kullandığı örnek kredi bilgileri.
import type { CreditBalance, CreditEntry } from "@codit/api-client";

export const balance = (changes: Partial<CreditBalance> = {}): CreditBalance => ({
  available_millicredits: 95_300,
  reserved_millicredits: 4_700,
  credits_per_usd: 1000,
  next_expiry: { expires_at: "2027-01-18T12:00:00Z", amount_millicredits: 95_300 },
  ...changes,
});

export const entry = (changes: Partial<CreditEntry> = {}): CreditEntry => ({
  id: "c1000000-0000-4000-8000-000000000001",
  type: "grant",
  amount_millicredits: 100_000,
  grant_id: "c1000000-0000-4000-8000-000000000001",
  source: "trial",
  remaining_millicredits: 95_300,
  spent_on: null,
  note: null,
  expires_at: "2027-01-18T12:00:00Z",
  created_at: "2026-12-19T12:00:00Z",
  ...changes,
});
