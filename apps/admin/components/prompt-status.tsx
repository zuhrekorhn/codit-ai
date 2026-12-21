// Sürümün yayın durumu: yayında, daha önce yayındaydı ya da hiç yayına girmedi.
import type { SystemPrompt } from "@codit/api-client";

import { Badge } from "./status-badge";

export function PromptStatus({ prompt }: { prompt: SystemPrompt }) {
  if (prompt.is_live) return <Badge tone="success">Yayında</Badge>;
  if (prompt.was_live) return <Badge tone="muted">Önceden yayındaydı</Badge>;
  return <Badge tone="warning">Taslak</Badge>;
}
