// Milestone 16.0 step 5: generates public/og.png, the 1200x630 card other
// sites render when a DealLens link is shared.
//
// Run with:  node scripts/make-og-image.mjs
//
// It exists as a script, not a one-off export from a design tool, so the
// card can be regenerated when the wording or the mark changes -- and so the
// source of the image is readable text in the repository rather than a
// binary nobody can edit.
//
// Sharp is a devDependency: the PNG is committed, so neither the Vercel
// build nor the app ever needs it.

import { writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import sharp from "sharp";

const OUT = join(dirname(fileURLToPath(import.meta.url)), "..", "public", "og.png");

// The same tokens as the app: slate-900 ink, slate-600 secondary text, a
// slate-50 field. No gradient, no glow.
const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630">
  <rect width="1200" height="630" fill="#f8fafc"/>
  <rect width="1200" height="8" fill="#0f172a"/>

  <g transform="translate(80, 72)">
    <rect width="56" height="56" rx="13" fill="#0f172a"/>
    <path d="M14 38 L23 28 L32 32.5 L43 17.5" fill="none" stroke="#64748b"
          stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"/>
    <circle cx="32" cy="32.5" r="9.5" fill="none" stroke="#f8fafc" stroke-width="3.5"/>
  </g>
  <text x="168" y="110" font-family="Helvetica, Arial, sans-serif" font-size="34"
        font-weight="600" fill="#0f172a">DealLens</text>

  <text x="80" y="300" font-family="Helvetica, Arial, sans-serif" font-size="62"
        font-weight="600" fill="#0f172a">No te decimos qué comprar.</text>
  <text x="80" y="378" font-family="Helvetica, Arial, sans-serif" font-size="62"
        font-weight="600" fill="#0f172a">Te damos la evidencia.</text>

  <text x="80" y="446" font-family="Helvetica, Arial, sans-serif" font-size="27"
        fill="#475569">Balances de SEC EDGAR · análisis determinístico · los vacíos de evidencia a la vista</text>

  <line x1="80" y1="512" x2="1120" y2="512" stroke="#e2e8f0" stroke-width="1"/>
  <text x="80" y="556" font-family="Menlo, monospace" font-size="21" fill="#64748b">
    Negocio · Fase · Foso · Crecimiento · Gestión · Riesgo · Valuación
  </text>
</svg>`;

const png = await sharp(Buffer.from(svg)).png().toBuffer();
writeFileSync(OUT, png);
console.log(`wrote ${OUT} (${(png.length / 1024).toFixed(1)} kB)`);
