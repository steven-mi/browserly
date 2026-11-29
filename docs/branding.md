# Branding

Browserly's identity is deliberately small: one mark, two colors, one typeface.

## Logo

A cursor on an amber tile. The cursor is the product: it acts inside a browser you already use.

| File | Use |
|---|---|
| `docs/assets/logo.svg` | Master mark. README, docs, social images. |
| `extension/icons/icon.svg` | Same mark, kept next to the extension icons. |
| `extension/icons/icon-{16,32,48,128}.png` | Extension icons referenced by `manifest.json`. |

The PNGs are rendered from the SVG. To regenerate them, render `docs/assets/logo.svg` at each size with a transparent
background (for example headless Chrome with `--default-background-color=00000000 --screenshot`).

The wordmark is `browserly` in lowercase, Manrope Bold, letter-spacing -0.03em. Set it to the right of the mark with a
gap of about a quarter of the mark's height. Keep clear space of at least a quarter of the mark's width on all sides.
Do not recolor the tile, rotate the cursor, or add gradients or shadows.

## Color

| Token | Light | Dark | Use |
|---|---|---|---|
| `bg` (stone) | `#F6F6F4` | `#111112` | Page background |
| `surface` | `#FFFFFF` | `#19191B` | Cards, panels |
| `ink` | `#15161A` | `#F3F3F1` | Text, cursor |
| `mute` | `#74767D` | `#8F9097` | Secondary text |
| `line` | `#E3E3E0` | `#2A2A2D` | Borders |
| `accent` (amber) | `#FFC21A` | `#FFC21A` | Primary buttons, switches, the logo tile |

Amber is the only accent. Text on amber is always `ink` (`#15161A`), never white. Use amber sparingly: one primary action
per view.

## Type

- **Manrope** for headings and UI text. A variable Latin subset is bundled at `extension/fonts/Manrope-latin.woff2`
  (SIL Open Font License 1.1), so the options page makes no network requests.
- **System monospace** for origins, code and status messages. On the web, IBM Plex Mono is the preferred match.
