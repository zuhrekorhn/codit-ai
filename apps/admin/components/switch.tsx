// Aç/kapa düğmesi. Basınca kendisi değişmez, onay penceresini açar; yeni hali sayfadan gelir.
import type { ComponentProps } from "react";

type Props = Omit<ComponentProps<"button">, "type" | "role"> & {
  isOn: boolean;
  isLocked?: boolean;
};

export function Switch({ isOn, isLocked = false, onClick, ...props }: Props) {
  return (
    // Kilitli düğme disabled değil: klavyeyle üstüne gelen de neden kilitli olduğunu duyar.
    <button
      type="button"
      role="switch"
      aria-checked={isOn}
      aria-disabled={isLocked || undefined}
      onClick={isLocked ? undefined : onClick}
      className="group inline-flex items-center gap-2 rounded-full outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-disabled:cursor-not-allowed aria-disabled:opacity-60"
      {...props}
    >
      <span aria-hidden className="text-muted-foreground">
        {isOn ? "Açık" : "Kapalı"}
      </span>
      <span
        aria-hidden
        className="flex h-6 w-10 items-center rounded-full border border-input bg-muted p-0.5 group-aria-checked:justify-end group-aria-checked:border-primary group-aria-checked:bg-primary"
      >
        <span className="size-4.5 rounded-full bg-muted-foreground group-aria-checked:bg-primary-foreground" />
      </span>
    </button>
  );
}
