import { cookies } from "next/headers";

import { Chat } from "@/components/chat";
import { loadVisitor } from "@/lib/profile";
import { getSession } from "@/lib/session";

import { Home } from "./home";

export default async function Page({ searchParams }: PageProps<"/">) {
  const session = await getSession(await cookies());
  const { giris } = await searchParams;

  const visitor = await loadVisitor(session.accessToken);

  if (visitor.status !== "ready") {
    return <Home visitor={visitor} loginFailed={giris === "hata"} />;
  }
  return <Chat name={visitor.name} workspaceId={visitor.workspaceId} />;
}
