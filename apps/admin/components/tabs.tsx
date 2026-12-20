// Aynı sayfanın bölümleri arasında geçiş. Her bölümün kendi adresi vardır.
import Link from "next/link";

type Props = { name: string; current: string; items: { href: string; name: string }[] };

export function Tabs({ name, current, items }: Props) {
  return (
    <nav aria-label={name} className="flex flex-wrap gap-x-6 border-b text-sm font-medium">
      {items.map((item) => (
        <Link
          key={item.href}
          href={item.href}
          aria-current={item.href === current ? "page" : undefined}
          className="-mb-px rounded-t-sm border-b-2 border-transparent py-2.5 text-muted-foreground outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-[current=page]:border-primary aria-[current=page]:text-foreground"
        >
          {item.name}
        </Link>
      ))}
    </nav>
  );
}
