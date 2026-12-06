import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ChatMessageBubble, type ChatMessageItem } from "@/components/chat/chat-workspace";

describe("ChatMessageBubble", () => {
  it("renders assistant answer with citation chips that open the source callback", () => {
    const onSelectCitation = vi.fn();
    const msg: ChatMessageItem = {
      id: "m-1",
      role: "assistant",
      content: "Employees get **24 paid leaves** per year [HR_Policy.pdf, 2].",
      citations: [
        {
          document_id: "d-1",
          filename: "HR_Policy.pdf",
          page: 2,
          snippet: "Employees are entitled to 24 paid leaves per calendar year.",
          score: 0.92,
        },
      ],
    };

    render(
      <ChatMessageBubble
        message={msg}
        onSelectCitation={onSelectCitation}
        onFeedback={vi.fn()}
      />
    );

    expect(screen.getByText(/24 paid leaves/)).toBeInTheDocument();
    const chip = screen.getByRole("button", { name: /HR_Policy\.pdf, p\.2/i });
    fireEvent.click(chip);
    expect(onSelectCitation).toHaveBeenCalledWith(msg.citations[0]);
  });
});
