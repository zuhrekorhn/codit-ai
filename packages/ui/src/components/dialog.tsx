// Sayfanın ortasında açılan küçük pencere. Açıkken klavye pencerenin içinde kalır, Esc onu kapatır.
import * as React from "react";
import { cn } from "cn";
import { Dialog as Primitive } from "radix-ui";

const Dialog = Primitive.Root;
const DialogClose = Primitive.Close;
const DialogTrigger = Primitive.Trigger;

function DialogContent({
  title,
  description,
  className,
  children,
  ...props
}: React.ComponentProps<typeof Primitive.Content> & { title: string; description?: string }) {
  return (
    <Primitive.Portal>
      <Primitive.Overlay className="fixed inset-0 z-50 bg-black/50" />
      <Primitive.Content
        className={cn(
          "fixed top-1/2 left-1/2 z-50 flex w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 flex-col gap-4 rounded-xl border bg-card p-6 text-card-foreground shadow-lg outline-none",
          className,
        )}
        // Açıklaması olmayan pencerede Radix uyarı vermesin.
        {...(!description && { "aria-describedby": undefined })}
        {...props}
      >
        <Primitive.Title className="text-lg font-semibold">{title}</Primitive.Title>
        {description && (
          <Primitive.Description className="text-sm wrap-anywhere text-muted-foreground">
            {description}
          </Primitive.Description>
        )}
        {children}
      </Primitive.Content>
    </Primitive.Portal>
  );
}

export { Dialog, DialogClose, DialogContent, DialogTrigger };
