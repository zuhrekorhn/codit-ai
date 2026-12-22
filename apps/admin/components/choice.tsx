// Süzgeç formlarının açılır kutusu.
export const optionsOf = (choices: readonly { key: string; name: string }[]) =>
  choices.map(({ key, name }) => ({ value: key, name }));

type ChoiceProps = {
  name: string;
  label: string;
  all: string;
  value?: string;
  options: { value: string; name: string }[];
};

export function Choice({ name, label, all, value = "", options }: ChoiceProps) {
  return (
    <label className="flex min-w-0 flex-col gap-1">
      {label}
      {/* key: süzgeç adresten değişince kutu da yenilenir. */}
      <select
        key={value}
        name={name}
        defaultValue={value}
        className="h-9 max-w-64 rounded-md border border-input bg-card px-3 outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50"
      >
        <option value="">{all}</option>
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.name}
          </option>
        ))}
      </select>
    </label>
  );
}
