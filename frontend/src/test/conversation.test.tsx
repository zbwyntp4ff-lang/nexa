import { afterEach, describe, expect, it, vi } from "vitest";
import { render } from "@testing-library/react";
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

describe("Conversation scrolling", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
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
