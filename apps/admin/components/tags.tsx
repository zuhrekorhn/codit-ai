// Yan yana kısa adlar: kurallar, yetenekler.
export function Tags({ names }: { names: string[] }) {
  return (
    // role: Safari, işareti kaldırılmış listeyi ekran okuyucuya liste olarak söylemiyor.
    <ul role="list" className="flex flex-wrap gap-1">
      {names.map((name) => (
        <li key={name} className="rounded-sm bg-muted px-2 py-0.5 text-xs wrap-anywhere">
          {name}
        </li>
      ))}
    </ul>
  );
}
