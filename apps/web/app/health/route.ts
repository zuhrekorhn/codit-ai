// Docker konteynerin ayakta olup olmadığına buradan bakar. Servislerdeki /health ile aynı cevap.
// Ayarlara ve Keycloak'a bakmaz, yoksa onlardaki bir sorun konteyneri durup dururken kapattırırdı.
export const dynamic = "force-dynamic";

export function GET() {
  return Response.json({ status: "ok" });
}
