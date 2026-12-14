// Log'a kişisel veri ve token yazılmadığını dener.
import { expect, test, vi } from "vitest";

import { logError } from "./log";

test("hatanın metni log'a yazılmaz, içinde token ya da kişisel veri olabilir", () => {
  const log = vi.spyOn(console, "error").mockImplementation(() => {});

  logError("login_failed", new TypeError("token=cok-gizli"));

  expect(log).toHaveBeenCalledExactlyOnceWith(
    '{"level":"error","event":"login_failed","error":"TypeError"}',
  );
});
