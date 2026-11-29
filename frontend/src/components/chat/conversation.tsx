"use client";
import * as React from "react";
import { Message } from "./message";
import type { ChatMessageView } from "@/lib/types";

type MessageHandlers = {
  onRetry: () => void;
  onEdit: (newContent: string) => void;
  onStop: () => void;
};

export function Conversation({
  messages,
  onRetry,
  onEdit,
  onStop,
}: {
  messages: ChatMessageView[];
  onRetry: (assistantMessageId: string) => void;
  onEdit: (userMessageId: string, newContent: string) => void;
  onStop: () => void;
}) {
  const bottomRef = React.useRef<HTMLDivElement | null>(null);
  const handlersRef = React.useRef(new Map<string, MessageHandlers>());
  const retryRef = React.useRef(onRetry);
  const editRef = React.useRef(onEdit);
  const stopRef = React.useRef(onStop);
  React.useLayoutEffect(() => {
    retryRef.current = onRetry;
    editRef.current = onEdit;
    stopRef.current = onStop;
  }, [onRetry, onEdit, onStop]);

  const lastMessage = messages[messages.length - 1];
  const lastMessageContent = lastMessage?.content;
  const lastMessagePending = lastMessage?.pending;
  React.useEffect(() => {
    const prefersReducedMotion =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    bottomRef.current?.scrollIntoView({
      behavior: lastMessagePending || prefersReducedMotion ? "auto" : "smooth",
      block: "end",
    });
  }, [messages.length, lastMessageContent, lastMessagePending]);

  const messageEntries = messages.map((message, index) => {
    let userRequest: string | undefined;
    if (message.role === "assistant") {
      for (let i = index - 1; i >= 0; i -= 1) {
        if (messages[i]?.role === "user") {
          userRequest = messages[i].content;
          break;
        }
      }
    }
    let handlers = handlersRef.current.get(message.id);
    if (!handlers) {
      const messageId = message.id;
      handlers = {
        onRetry: () => retryRef.current(messageId),
        onEdit: (newContent) => editRef.current(messageId, newContent),
        onStop: () => stopRef.current(),
      };
      handlersRef.current.set(message.id, handlers);
    }
    return { message, userRequest, handlers };
  });

  const visibleIds = new Set(messages.map((message) => message.id));
  for (const id of handlersRef.current.keys()) {
    if (!visibleIds.has(id)) handlersRef.current.delete(id);
  }

  return (
    <div
      className="mx-auto w-full max-w-3xl px-3 pb-6 sm:px-6 sm:pb-4"
      role="log"
      aria-live="polite"
      aria-label="Conversation"
    >
      {messageEntries.map(({ message, userRequest, handlers }) => (
        <Message
          key={message.id}
          message={message}
          userRequest={userRequest}
          onRetry={handlers.onRetry}
          onEdit={handlers.onEdit}
          onStop={handlers.onStop}
        />
      ))}
      <div ref={bottomRef} />
    </div>
  );
}
