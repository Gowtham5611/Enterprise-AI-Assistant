export interface ConnectLink {
  id: "github" | "linkedin" | "portfolio" | "email";
  label: string;
  ariaLabel: string;
  href: string;
  external: boolean;
}

const rawVersion = process.env.NEXT_PUBLIC_APP_VERSION || "1.0.14";
const normalizedVersion = rawVersion.startsWith("v") ? rawVersion : `v${rawVersion}`;

export const siteConfig = {
  productName: "Enterprise AI Knowledge & Research Assistant",
  shortName: "Enterprise AI",
  author: process.env.NEXT_PUBLIC_AUTHOR_NAME || "Gowtham R",
  repoUrl:
    process.env.NEXT_PUBLIC_REPO_URL ||
    "https://github.com/Gowtham5611/Enterprise-AI-Assistant",
  version: normalizedVersion,
  contactEmail:
    process.env.NEXT_PUBLIC_CONTACT_EMAIL || "gowthammysonrgr@gmail.com",
  connectLinks: [
    {
      id: "github",
      label: "GitHub",
      ariaLabel: "GitHub profile",
      href:
        process.env.NEXT_PUBLIC_CONNECT_GITHUB || "https://github.com/Gowtham5611",
      external: true,
    },
    {
      id: "linkedin",
      label: "LinkedIn",
      ariaLabel: "LinkedIn profile",
      href:
        process.env.NEXT_PUBLIC_CONNECT_LINKEDIN ||
        "https://www.linkedin.com/in/gowtham-r-837a762a8/",
      external: true,
    },
    {
      id: "portfolio",
      label: "Portfolio",
      ariaLabel: "Portfolio website",
      href:
        process.env.NEXT_PUBLIC_CONNECT_PORTFOLIO ||
        "https://portfolio-beige-psi-e8yfm0scgi.vercel.app/",
      external: true,
    },
    {
      id: "email",
      label: "Email",
      ariaLabel: "Send email to Gowtham R",
      href: `mailto:${
        process.env.NEXT_PUBLIC_CONTACT_EMAIL || "gowthammysonrgr@gmail.com"
      }`,
      external: false,
    },
  ] satisfies ConnectLink[],
} as const;
