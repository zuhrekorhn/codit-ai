// Süzülmüş listede kayıt yoksa görünür. Liste gerçekten boş değildir, süzgeç kaldırılabilir.
import Link from "next/link";

export function NothingFound({ clearHref }: { clearHref: string }) {
  return (
    <p className="text-sm">
      Seçtiğin süzgeçlere uyan kayıt yok.{" "}
      <Link href={clearHref} className="underline underline-offset-2">
        Süzgeçleri temizle
      </Link>
    </p>
  );
}
