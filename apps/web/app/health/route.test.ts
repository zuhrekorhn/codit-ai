// @vitest-environment node
// Sitenin /health ucu ayarlara bakmadan cevap verir. Docker konteynerin ayakta olduğunu buradan anlar.
import { expect, test } from "vitest";

import { GET } from "./route";

test("/health ayarlara bakmadan cevap verir", async () => {
  const response = GET();

  expect(response.status).toBe(200);
  expect(await response.json()).toEqual({ status: "ok" });
});
