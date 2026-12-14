// Next çalışırken AsyncLocalStorage'ı genel alana kendisi koyar, testte bunu biz yaparız.
import { AsyncLocalStorage } from "node:async_hooks";

Object.assign(globalThis, { AsyncLocalStorage });
