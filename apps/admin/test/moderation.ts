// Denetim sayfalarının testlerinin kullandığı konu.
import type { ModerationTopic } from "@codit/api-client";

export const topic = (changes: Partial<ModerationTopic> = {}): ModerationTopic => ({
  channel: "text",
  topic: "hate",
  is_enabled: true,
  level: "low",
  is_supported: true,
  levels: [
    { level: "low", threshold: 0.48, caught: 7, total: 10 },
    { level: "medium", threshold: 0.19, caught: 10, total: 10 },
    { level: "high", threshold: 0.19, caught: 10, total: 10 },
  ],
  measured_at: "2026-12-27T15:26:26Z",
  measured_with: "moderation-v1 / omni-moderation-latest",
  updated_at: "2026-12-27T17:00:00Z",
  ...changes,
});
