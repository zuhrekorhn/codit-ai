// Arayüzün sunucusunun kendi verdiği hatalar. Servislerin hata biçimiyle aynı (contracts/openapi/README.md). trace_id yok,
// çünkü hata bir servisten gelmiyor.
export function problem(status: number, code: string) {
  const body = { type: `/problems/${code.replaceAll("_", "-")}`, title: code, status, code };
  return Response.json(body, { status, headers: { "content-type": "application/problem+json" } });
}

// Bir servisin döndüğü hata. Mesajı sözleşmedeki hata kodudur, ör. "profile_required".
export class ProblemError extends Error {
  constructor(readonly code: string) {
    super(code);
  }
}
