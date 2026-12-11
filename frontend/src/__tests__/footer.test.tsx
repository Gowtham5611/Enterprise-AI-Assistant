import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Footer } from "@/components/footer";

describe("Footer", () => {
  it("renders author attribution, Connect links, release badge, and operational status pill", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({ ready: true }),
      })
    );

    render(<Footer variant="full" />);

    expect(screen.getByText(/Built by Gowtham R/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /GitHub profile/i })).toHaveAttribute(
      "href",
      "https://github.com/Gowtham5611"
    );
    expect(screen.getByRole("link", { name: /LinkedIn profile/i })).toHaveAttribute(
      "href",
      "https://www.linkedin.com/in/gowtham-r-837a762a8/"
    );
    expect(screen.getByRole("link", { name: /Portfolio website/i })).toHaveAttribute(
      "href",
      "https://portfolio-beige-psi-e8yfm0scgi.vercel.app/"
    );
    expect(screen.getByRole("link", { name: /Send email to Gowtham R/i })).toHaveAttribute(
      "href",
      "mailto:gowthammysonrgr@gmail.com"
    );

    await waitFor(() => {
      expect(screen.getByText(/All systems operational/i)).toBeInTheDocument();
    });
  });
});
