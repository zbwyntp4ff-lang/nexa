"use client";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import { SidebarContent } from "./sidebar-content";
import { useUiStore } from "@/store/ui-store";
/** Sidebar -> Drawer on mobile/tablet, opened via the hamburger button in the header. */
export function MobileSidebar() {
  const open = useUiStore((s) => s.mobileDrawerOpen);
  const setOpen = useUiStore((s) => s.setMobileDrawerOpen);
  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetContent side="left" className="w-[min(20rem,calc(100vw-2rem))] p-0 pb-[env(safe-area-inset-bottom)]">
        <SheetTitle className="sr-only">Sidebar</SheetTitle>
        <SidebarContent onNavigate={() => setOpen(false)} />
      </SheetContent>
    </Sheet>
  );
}
