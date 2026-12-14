// Onay ekranındaki ve izinler ekranındaki formları kaydeder. Kararların geçerli olup olmadığını account denetler.
import type { ConsentType } from "@codit/api-client";
import { logError } from "@codit/bff/log";
import { isExpiring } from "@codit/bff/session";
import { webCookies } from "iron-session";

import { config, getSession } from "@/lib/bff";
import { gatewayClient } from "@/lib/gateway";
import { refreshLogin } from "@/lib/keycloak";
import { ProblemError } from "@/lib/profile";

export async function POST(request: Request) {
  // Başka bir site kullanıcının adına onay veremesin.
  if (request.headers.get("origin") !== config.appUrl()) {
    return new Response(null, { status: 403 });
  }
  const headers = new Headers();
  const session = await getSession(webCookies(request, headers));
  if (!session.accessToken || !session.refreshToken) return backTo("/", headers);

  const isPermissions = new URL(request.url).searchParams.get("ekran") === "izinler";
  let decisions;
  try {
    // proxy.ts /auth/ adreslerinde çalışmaz. Metinleri okuyan kullanıcının token'ı bitmiş olabilir.
    if (isExpiring(session)) {
      Object.assign(session, await refreshLogin(session.refreshToken));
      await session.save();
    }
    decisions = decisionsOf(await request.formData());
    const { error } = await gatewayClient(session.accessToken).POST("/v1/me/consents", {
      body: { consents: decisions },
    });
    if (error) throw new ProblemError(error.code);
  } catch (error) {
    logError("consent_save_failed", error);
    return backTo(isPermissions ? "/hesap/izinler?izin=hata" : "/?onay=hata", headers);
  }

  try {
    // Onaylar token'da taşınır (ADR 0013). Yenilenmezse kayıt yine durur, ilk soruda
    // /auth/renew yeniden dener.
    Object.assign(session, await refreshLogin(session.refreshToken));
    await session.save();
  } catch (error) {
    logError("token_refresh_failed", error);
  }
  if (!isPermissions) return backTo("/", headers);
  // Bu ekranda her form tek bir izni değiştirir. Sayfa o iznin yanında açılır.
  const type = decisions[0]?.consent_type;
  return backTo(`/hesap/izinler?kaydedildi=${type}#${type}`, headers);
}

// "document" sorulan metinleri, "granted" işaretlenen kutuları taşır.
function decisionsOf(form: FormData) {
  const granted = form.getAll("granted");
  return form.getAll("document").map((value) => {
    const [type = "", version = ""] = String(value).split(":");
    return {
      consent_type: type as ConsentType,
      document_version: version,
      granted: granted.includes(type),
    };
  });
}

function backTo(path: string, headers: Headers) {
  headers.set("location", config.appUrl() + path);
  // 303: tarayıcı sayfayı POST ile değil GET ile açar.
  return new Response(null, { status: 303, headers });
}
