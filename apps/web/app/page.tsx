import { cookies } from "next/headers";

import { getSession } from "@/lib/session";

import { Home } from "./home";

export default async function Page({ searchParams }: PageProps<"/">) {
  const session = await getSession(await cookies());
  const { giris } = await searchParams;

  return <Home signedIn={Boolean(session.accessToken)} loginFailed={giris === "hata"} />;
}
