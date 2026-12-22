// Bir düğmeden açılan küçük menü. Ok tuşlarıyla gezilir, Esc ile kapanır.
import * as React from "react";
import { cn } from "cn";
import { Check } from "lucide-react";
import { DropdownMenu as Menu } from "radix-ui";

const DropdownMenu = Menu.Root;
const DropdownMenuTrigger = Menu.Trigger;
const DropdownMenuRadioGroup = Menu.RadioGroup;

const ITEM =
  "flex cursor-default items-center gap-2 rounded-sm px-2 py-2 text-sm outline-none select-none data-[highlighted]:bg-accent data-[highlighted]:text-accent-foreground [&_svg]:size-4 [&_svg]:shrink-0";

function DropdownMenuContent({ className, ...props }: React.ComponentProps<typeof Menu.Content>) {
  return (
    <Menu.Portal>
      <Menu.Content
        sideOffset={4}
        className={cn(
          "z-50 min-w-40 rounded-md border bg-card p-1 text-card-foreground shadow-md",
          className,
        )}
        {...props}
      />
    </Menu.Portal>
  );
}

function DropdownMenuItem({ className, ...props }: React.ComponentProps<typeof Menu.Item>) {
  return <Menu.Item className={cn(ITEM, className)} {...props} />;
}

// Bir seçeneği işaretli olan menü. İşaret satırın sonunda görünür.
function DropdownMenuRadioItem({
  className,
  children,
  ...props
}: React.ComponentProps<typeof Menu.RadioItem>) {
  return (
    <Menu.RadioItem className={cn(ITEM, "justify-between", className)} {...props}>
      {children}
      <Menu.ItemIndicator>
        <Check />
      </Menu.ItemIndicator>
    </Menu.RadioItem>
  );
}

// Açılıp kapanan seçenek. Açıkken satırın sonunda işaret görünür.
function DropdownMenuCheckboxItem({
  className,
  children,
  ...props
}: React.ComponentProps<typeof Menu.CheckboxItem>) {
  return (
    <Menu.CheckboxItem
      className={cn(ITEM, "justify-between data-[disabled]:opacity-60", className)}
      {...props}
    >
      {children}
      <Menu.ItemIndicator>
        <Check />
      </Menu.ItemIndicator>
    </Menu.CheckboxItem>
  );
}

// Menüdeki bir grubun başlığı. Seçilemez, ekran okuyucu grubu bu adla okur.
function DropdownMenuLabel({ className, ...props }: React.ComponentProps<typeof Menu.Label>) {
  return (
    <Menu.Label
      className={cn("px-2 pt-2 pb-1 text-xs font-medium text-muted-foreground", className)}
      {...props}
    />
  );
}

export {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
};
