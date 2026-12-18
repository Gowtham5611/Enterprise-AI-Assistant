import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ChatMessageBubble, type ChatMessageItem } from "@/components/chat/chat-workspace";
import {
  DocumentScopeChips,
  DocumentScopeSelector,
  type ScopableDocument,
} from "@/components/chat/document-scope-selector";

describe("ChatMessageBubble", () => {
  it("renders assistant answer with citation chips and searched document count", () => {
    const onSelectCitation = vi.fn();
    const msg: ChatMessageItem = {
      id: "m-1",
      role: "assistant",
      content: "Employees get **24 paid leaves** per year [HR_Policy.pdf, 2].",
      searched_docs_count: 2,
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
    expect(screen.getByTestId("searched-docs-indicator")).toHaveTextContent(
      "Searched 2 documents"
    );
    const chip = screen.getByRole("button", { name: /HR_Policy\.pdf, p\.2/i });
    fireEvent.click(chip);
    expect(onSelectCitation).toHaveBeenCalledWith(msg.citations[0]);
  });
});

describe("DocumentScopeSelector", () => {
  const sampleDocs: ScopableDocument[] = [
    { id: "doc-1", filename: "alpha_policy.pdf", status: "indexed", page_count: 4 },
    {
      id: "doc-2",
      filename: "beta_onboarding.docx",
      status: "embedding",
      progress_percent: 45,
      page_count: 2,
    },
  ];

  it("opens searchable multi-select dialog and updates selected document IDs", () => {
    const onChange = vi.fn();
    render(
      <DocumentScopeSelector
        documents={sampleDocs}
        selectedIds={[]}
        onChange={onChange}
      />
    );

    const trigger = screen.getByTestId("chat-scope-trigger");
    expect(trigger).toHaveTextContent("Ask in: All documents");
    fireEvent.click(trigger);

    const searchInput = screen.getByLabelText("Filter selectable documents");
    fireEvent.change(searchInput, { target: { value: "alpha" } });
    expect(screen.getByText("alpha_policy.pdf")).toBeInTheDocument();
    expect(screen.queryByText("beta_onboarding.docx")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("checkbox", { name: /alpha_policy\.pdf/i }));
    expect(onChange).toHaveBeenCalledWith(["doc-1"]);
  });

  it("renders removable chips and indexing warnings", () => {
    const onRemove = vi.fn();
    const onClearAll = vi.fn();
    render(
      <DocumentScopeChips
        documents={sampleDocs}
        selectedIds={["doc-2"]}
        onRemove={onRemove}
        onClearAll={onClearAll}
      />
    );

    expect(screen.getByTestId("chat-scope-chips")).toBeInTheDocument();
    expect(screen.getByText(/beta_onboarding\.docx is still indexing \(45%\)/i)).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText("Remove beta_onboarding.docx from scope"));
    expect(onRemove).toHaveBeenCalledWith("doc-2");
  });
});
