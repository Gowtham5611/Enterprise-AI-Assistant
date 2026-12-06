import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import {
  DocumentsTable,
  type DocumentItem,
} from "@/components/documents/documents-table";

describe("DocumentsTable", () => {
  it("renders uploaded documents with status badges and action buttons", () => {
    const docs: DocumentItem[] = [
      {
        id: "doc-1",
        owner_id: "u-1",
        filename: "HR_Policy.pdf",
        mime: "application/pdf",
        size: 2048,
        status: "indexed",
        visibility: "company",
        department: "HR",
        tags: ["policy", "leave"],
        folder: "/hr",
        page_count: 3,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      },
    ];

    render(
      <DocumentsTable
        docs={docs}
        onPreview={vi.fn()}
        onEditPerm={vi.fn()}
        onReprocess={vi.fn()}
        onDelete={vi.fn()}
        onDownload={vi.fn()}
      />
    );

    expect(screen.getByText("HR_Policy.pdf")).toBeInTheDocument();
    expect(screen.getByText("indexed")).toBeInTheDocument();
    expect(screen.getByText("company (HR)")).toBeInTheDocument();
    expect(screen.getByLabelText("Preview HR_Policy.pdf")).toBeInTheDocument();
  });
});
