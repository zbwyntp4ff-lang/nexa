import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Conversation } from "@/components/chat/conversation";
import type { ChatMessageView } from "@/lib/types";

const message = (overrides: Partial<ChatMessageView> = {}): ChatMessageView => ({
  id: "m1",
  role: "assistant",
  content: "Response",
  createdAt: new Date().toISOString(),
  mode: "chat",
  ...overrides,
});

const originalScrollIntoView = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollIntoView");

describe("Conversation scrolling", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    if (originalScrollIntoView) {
      Object.defineProperty(HTMLElement.prototype, "scrollIntoView", originalScrollIntoView);
    } else {
      Reflect.deleteProperty(HTMLElement.prototype, "scrollIntoView");
    }
  });

  it("keeps message rows memoized while forwarding the latest action callbacks", async () => {
    const user = userEvent.setup();
    const oldRetry = vi.fn();
    const latestRetry = vi.fn();
    const messages = [message({ error: "Request failed", content: "" })];
    const { rerender } = render(
      <Conversation messages={messages} onRetry={oldRetry} onEdit={vi.fn()} onStop={vi.fn()} />
    );
    rerender(
      <Conversation messages={messages} onRetry={latestRetry} onEdit={vi.fn()} onStop={vi.fn()} />
    );
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(latestRetry).toHaveBeenCalledWith("m1");
    expect(oldRetry).not.toHaveBeenCalled();
  });

  it("uses immediate scrolling while a response is streaming", () => {
    const scrollIntoView = vi.fn();
    Object.defineProperty(HTMLElement.prototype, "scrollIntoView", {
      configurable: true,
      value: scrollIntoView,
    });
    vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: false }));
    render(
      <Conversation
        messages={[message({ pending: true })]}
        onRetry={vi.fn()}
        onEdit={vi.fn()}
        onStop={vi.fn()}
      />
    );
    expect(scrollIntoView).toHaveBeenCalledWith({ behavior: "auto", block: "end" });
  });

  it("uses immediate scrolling when reduced motion is enabled", () => {
    const scrollIntoView = vi.fn();
    Object.defineProperty(HTMLElement.prototype, "scrollIntoView", {
      configurable: true,
      value: scrollIntoView,
    });
    vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true }));
    render(
      <Conversation
        messages={[message()]}
        onRetry={vi.fn()}
        onEdit={vi.fn()}
        onStop={vi.fn()}
      />
    );
    expect(scrollIntoView).toHaveBeenCalledWith({ behavior: "auto", block: "end" });
  });

  it("uses smooth scrolling after a response has finished", () => {
    const scrollIntoView = vi.fn();
    Object.defineProperty(HTMLElement.prototype, "scrollIntoView", {
      configurable: true,
      value: scrollIntoView,
    });
    vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: false }));
    render(
      <Conversation
        messages={[message()]}
        onRetry={vi.fn()}
        onEdit={vi.fn()}
        onStop={vi.fn()}
      />
    );
    expect(scrollIntoView).toHaveBeenCalledWith({ behavior: "smooth", block: "end" });
  });
});
