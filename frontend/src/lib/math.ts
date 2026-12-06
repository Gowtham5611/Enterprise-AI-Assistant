/** Render common inline/display LaTeX math ($...$ / $$...$$) cleanly into readable Unicode. */

const LATEX_SYMBOLS: Record<string, string> = {
  "\\alpha": "α",
  "\\beta": "β",
  "\\gamma": "γ",
  "\\delta": "δ",
  "\\epsilon": "ε",
  "\\theta": "θ",
  "\\lambda": "λ",
  "\\mu": "μ",
  "\\sigma": "σ",
  "\\tau": "τ",
  "\\phi": "φ",
  "\\omega": "ω",
  "\\Sigma": "Σ",
  "\\Delta": "Δ",
  "\\sum": "∑",
  "\\prod": "∏",
  "\\cdot": "·",
  "\\times": "×",
  "\\leq": "≤",
  "\\geq": "≥",
  "\\neq": "≠",
  "\\approx": "≈",
  "\\infty": "∞",
  "\\rightarrow": "→",
  "\\leftarrow": "←",
};

function cleanMathExpr(expr: string): string {
  let out = expr.trim();
  out = out.replace(/\\frac\{([^}]+)\}\{([^}]+)\}/g, "($1)/($2)");
  out = out.replace(/\\text\{([^}]+)\}/g, "$1");
  for (const [cmd, sym] of Object.entries(LATEX_SYMBOLS)) {
    out = out.split(cmd).join(sym);
  }
  out = out.replace(/_\{([^}]+)\}/g, "_$1").replace(/\^\{([^}]+)\}/g, "^$1");
  return `\`${out}\``;
}

export function formatLatexMath(markdown: string): string {
  if (!markdown || !markdown.includes("$")) return markdown;
  return markdown
    .replace(/\$\$([^$]+)\$\$/g, (_m, inner: string) => `\n${cleanMathExpr(inner)}\n`)
    .replace(/\$([^$\n]+)\$/g, (_m, inner: string) => cleanMathExpr(inner));
}
