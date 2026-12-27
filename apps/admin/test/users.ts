// Testlerin kullandığı örnek üye.
import type { AdminUser } from "@codit/api-client";

export function user(changes: Partial<AdminUser> = {}): AdminUser {
  return {
    user_id: "a1000000-0000-4000-8000-000000000001",
    display_name: "Ayşe Yılmaz",
    email: "ayse@ornek.com",
    personal_workspace_id: "b1000000-0000-4000-8000-000000000001",
    created_at: "2026-12-18T22:30:00Z",
    deleted_at: null,
    blocked_at: null,
    is_block_pending: false,
    ...changes,
  };
}

export const userPage = (items: AdminUser[], changes: object = {}) => ({
  items,
  next_cursor: null,
  emails_available: true,
  is_partial: false,
  ...changes,
});
