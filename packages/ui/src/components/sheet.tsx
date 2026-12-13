// Telefonda ekranın solundan açılan panel. Açıkken klavye ve ekran okuyucu panelin içinde kalır,
// Esc ya da dışına dokunmak onu kapatır.
import * as React from "react";
import { cn } from "cn";
import { Dialog } from "radix-ui";

const Sheet = Dialog.Root;
const SheetTrigger = Dialog.Trigger;
const SheetClose = Dialog.Close;

// title görünmez, ekran okuyucu panelin adı olarak okur.
function SheetContent({
  title,
  className,
  children,
  ...props
}: React.ComponentProps<typeof Dialog.Content> & { title: string }) {
  return (
    <Dialog.Portal>
      <Dialog.Overlay className="fixed inset-0 z-50 bg-black/50" />
      <Dialog.Content
        aria-describedby={undefined}
        className={cn(
          "fixed inset-y-0 left-0 z-50 w-72 max-w-[85vw] border-r shadow-lg outline-none",
          className,
        )}
        {...props}
      >
        <Dialog.Title className="sr-only">{title}</Dialog.Title>
        {children}
      </Dialog.Content>
    </Dialog.Portal>
  );
}

export { Sheet, SheetClose, SheetContent, SheetTrigger };
