import { cookies } from "next/headers";

import { loadVisitor } from "@/lib/profile";
import { getSession } from "@/lib/session";

import { Home } from "./home";

export default async function Page({ searchParams }: PageProps<"/">) {
  const session = await getSession(await cookies());
  const { giris } = await searchParams;

  return <Home visitor={await loadVisitor(session.accessToken)} loginFailed={giris === "hata"} />;
}
