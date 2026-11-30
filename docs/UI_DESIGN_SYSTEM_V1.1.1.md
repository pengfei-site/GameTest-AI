# GameTest AI UI Design System
## Version 1.1.1 · QA Workspace

> Status: Design baseline for the v1.1.1 global UI refresh  
> Scope: Streamlit application, all primary pages, detail pages, shared components, Light/Dark themes  
> Principle: Preserve existing business behavior and information architecture; standardize visual language before page-by-page implementation.

---

## 1. Product direction

GameTest AI is a professional QA workspace for managing projects, requirements, test points, and test cases.

The visual direction is **Modern QA Workspace**:
- Professional, calm, focused, and lightweight.
- Clear information hierarchy; content and workflows take priority over decoration.
- Consistent shared components across list, detail, and analysis pages.
- Light and Dark are first-class themes, not a light theme plus a collection of dark overrides.
- Avoid excessive gradients, glass effects, oversized cards, heavy shadows, and decorative borders.

## 2. Design principles

1. **One semantic source of truth** — colors and theme-dependent values come from design tokens.
2. **Structure before decoration** — use spacing, typography, and alignment to establish hierarchy.
3. **Consistent components** — the same card, table, badge, form, and button must look and behave consistently everywhere.
4. **Meaningful color** — blue indicates primary action or focus; green, amber, and red communicate status only.
5. **Readable density** — optimize for long work sessions and information-heavy QA workflows.
6. **Accessible contrast** — maintain readable text, visible focus, and distinguishable control states in both themes.
7. **No page-specific theme hacks** — page files should not redefine global colors or duplicate shared component styles.

## 3. Color system

### 3.1 Brand and semantic colors

| Token | Light | Dark | Usage |
|---|---|---|---|
| `--gt-primary` | `#356FE5` | `#78A5FF` | Primary actions, active navigation, links |
| `--gt-primary-hover` | `#285BC7` | `#94B7FF` | Hover state |
| `--gt-primary-soft` | `#EAF1FF` | `#243A5C` | Selected surfaces, subtle emphasis |
| `--gt-success` | `#16845B` | `#58C995` | Success state |
| `--gt-success-soft` | `#E8F7EF` | `#193B32` | Success background |
| `--gt-warning` | `#A9650B` | `#F0B95B` | Warning state |
| `--gt-warning-soft` | `#FFF4DF` | `#44351F` | Warning background |
| `--gt-danger` | `#C74747` | `#F18A8A` | Error and destructive actions |
| `--gt-danger-soft` | `#FCECEC` | `#482B31` | Error background |
| `--gt-info` | `#2875B9` | `#79B8F0` | Informational state |
| `--gt-info-soft` | `#EAF4FC` | `#203A52` | Informational background |

### 3.2 Light theme surfaces

| Token | Value | Usage |
|---|---|---|
| `--gt-bg` | `#F5F7FB` | Main application background |
| `--gt-surface` | `#FFFFFF` | Cards, panels, dialogs |
| `--gt-surface-soft` | `#F8FAFD` | Table headers, secondary areas |
| `--gt-surface-hover` | `#F0F4FA` | Hovered rows and controls |
| `--gt-text` | `#172033` | Primary text |
| `--gt-text-secondary` | `#5F6F85` | Secondary text |
| `--gt-text-muted` | `#8B98AA` | Hints, timestamps, disabled text |
| `--gt-border` | `#E4EAF2` | Default border |
| `--gt-border-strong` | `#CFD8E5` | Emphasized border |
| `--gt-shadow-sm` | `0 1px 2px rgba(20, 35, 60, .05)` | Subtle card elevation |
| `--gt-shadow-md` | `0 8px 24px rgba(20, 35, 60, .08)` | Popovers and elevated panels |

### 3.3 Dark theme surfaces

| Token | Value | Usage |
|---|---|---|
| `--gt-bg` | `#111824` | Main application background |
| `--gt-surface` | `#192333` | Cards, panels, dialogs |
| `--gt-surface-soft` | `#202C3D` | Table headers, secondary areas |
| `--gt-surface-hover` | `#26354A` | Hovered rows and controls |
| `--gt-text` | `#E8EEF7` | Primary text |
| `--gt-text-secondary` | `#B0BDCE` | Secondary text |
| `--gt-text-muted` | `#8493A8` | Hints, timestamps, disabled text |
| `--gt-border` | `#2B394D` | Default border |
| `--gt-border-strong` | `#40516A` | Emphasized border |
| `--gt-shadow-sm` | `0 1px 2px rgba(0, 0, 0, .18)` | Subtle card elevation |
| `--gt-shadow-md` | `0 10px 28px rgba(0, 0, 0, .28)` | Popovers and elevated panels |

**Rules**
- Components must use semantic tokens, not literal theme colors.
- Do not use pure black for large dark surfaces or pure white for large text blocks.
- Status colors must retain their semantic meaning in both themes.
- Disabled, hover, selected, focus, and error states must be specified explicitly.
- Native Streamlit theme variables may be mapped into the token layer, but must not compete with it as a second independent design system.

## 4. Typography

Font stack:
`Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif`

| Role | Size | Weight | Line height |
|---|---:|---:|---:|
| Page title | 26 px | 650 | 1.3 |
| Section title | 18 px | 600 | 1.4 |
| Card title | 15 px | 600 | 1.45 |
| Body | 14 px | 400 | 1.6 |
| Secondary | 13 px | 400 | 1.5 |
| Caption / metadata | 12 px | 400 | 1.45 |
| KPI value | 26–30 px | 650 | 1.2 |
| Button | 13–14 px | 550 | 1.2 |

Rules:
- Use a consistent hierarchy; do not make every section heading look like a page title.
- Use tabular numerals for counts, IDs, and metrics where possible.
- Avoid tiny navigation labels and low-contrast metadata.
- Chinese and English text must share a consistent baseline and line-height rhythm.

## 5. Spacing and layout

Use a 4 px base spacing scale.

| Token | Value |
|---|---:|
| `--gt-space-1` | 4 px |
| `--gt-space-2` | 8 px |
| `--gt-space-3` | 12 px |
| `--gt-space-4` | 16 px |
| `--gt-space-5` | 20 px |
| `--gt-space-6` | 24 px |
| `--gt-space-8` | 32 px |
| `--gt-space-10` | 40 px |
| `--gt-space-12` | 48 px |

Layout targets:
- Sidebar expanded width: 248 px; collapsed behavior follows the existing Streamlit capability.
- Main content horizontal padding: 28–36 px on desktop, 16–20 px on narrow screens.
- Page header to first content block: 24 px.
- Section spacing: 24–32 px.
- Card internal padding: 18–22 px.
- Dense table cell vertical padding: 10–12 px.
- Content should use available width without allowing long detail content to become excessively wide.

## 6. Shape, border, and elevation

| Element | Radius |
|---|---:|
| Small controls / badges | 6 px |
| Buttons / inputs | 8 px |
| Cards / panels | 12 px |
| Dialogs / large overlays | 16 px |
| Pills | 999 px |

- Default borders are 1 px and low contrast.
- Use shadows sparingly; hierarchy should primarily come from surface and spacing.
- Avoid nested cards unless the inner region represents a distinct workflow or data grouping.
- Focus rings must be visible in both themes and must not rely on color alone for error indication.

## 7. Component standards

### Navigation and sidebar
- Clear product identity at the top.
- Navigation labels must be comfortably readable.
- Active item uses a subtle primary-tinted surface and a clear text/icon state.
- Group related navigation items; keep separators understated.
- User/project context and utility actions must not compete with primary navigation.

### Page header
- One page title per page.
- Optional short description beneath the title.
- Breadcrumbs or back navigation appear only when they clarify hierarchy.
- Primary action is placed consistently at the header's right edge when the page has one.
- Avoid repeated page title blocks within the same viewport.

### Cards and metric cards
- Cards use the same surface, border, radius, and padding tokens.
- KPI cards emphasize the value first, label second, supporting context third.
- Icons are secondary and use restrained tinted backgrounds.
- Hover elevation is subtle and only used for interactive cards.

### Tables and lists
- Header row has a distinct but quiet surface.
- Row hover is visible without becoming a large color block.
- Text, metadata, status, and actions have consistent alignment.
- Keep action columns compact; use clear icon buttons with tooltips where appropriate.
- Empty, loading, and error states must be designed, not left as blank space.

### Buttons
- Primary: filled brand color; one dominant primary action per region.
- Secondary: neutral surface with a visible border.
- Tertiary: text or low-emphasis action for noncritical operations.
- Destructive: semantic danger style and confirmation for irreversible operations.
- All buttons require hover, focus, active, disabled, and loading states.

### Forms and filters
- Labels remain visible; placeholders are not substitutes for labels.
- Inputs, selects, date controls, and text areas share height, radius, border, and focus treatment.
- Filters should be grouped and visually subordinate to results.
- Clear/reset actions must be distinguishable from apply/search actions.

### Status badges
- Use semantic success, warning, danger, info, and neutral variants.
- Prefer soft backgrounds with readable text.
- Do not use status colors for decoration or ordinary metadata.

### Dialogs, popovers, and feedback
- Dialogs use the same surface and typography system.
- Confirm destructive actions with clear consequences.
- Toasts and inline alerts use semantic status tokens.
- Popovers must remain readable and layered correctly in both themes.

### CSS ownership and component reuse

The stylesheet responsibilities are intentionally separated:

| File | Responsibility | Must not contain |
|---|---|---|
| `tokens.css` | Shared semantic variables, spacing, typography, radius and elevation scales | Page-specific selectors |
| `themes.css` | Light/Dark token values and Streamlit native-surface adapters | Page-specific component redesign |
| `reset.css` | Minimal application reset | Component appearance |
| `typography.css` | Global type scale and page-header typography | Card or table styling |
| `layout.css` | Main content width, page padding and responsive layout | Business component styling |
| `navigation.css` | Sidebar and navigation appearance | Page content components |
| `components.css` | The single source of truth for cards, metrics, badges, tables, controls, dialogs and reusable feedback | Page-specific positioning or workflow logic |
| `pages/*.css` | Page-only layout, unique content structures, table column widths and one-off visual elements | Re-declaration of shared card, button, input, table, badge or dialog appearance |
| `main.css` | Compatibility entrypoint for legacy imports | New styles; migrate new rules to the owning stylesheet |

**CSS loading order:** base files and tokens first, then typography/layout/navigation, then page-specific structure, with `components.css` loaded last. The final shared layer intentionally wins for common component appearance.

#### Canonical reusable classes

| Purpose | Canonical class |
|---|---|
| General content surface | `.gt-card` |
| Information card | `.gt-info-card` |
| Content panel | `.gt-panel` |
| Metric / KPI card | `.gt-stat-card` |
| Section heading group | `.gt-section`, `.gt-section-title`, `.gt-section-desc` |
| Status badge | `.gt-status` plus a semantic variant |
| Alert / feedback | `.gt-alert` plus a semantic variant |
| Compact HTML table | `.gt-tapd-wrap`, `.gt-tapd-table` |
| Standard button/input | Native Streamlit controls styled globally |
| Dialog | Native Streamlit dialog styled globally |

Legacy page classes such as `.tp-panel`, `.metric-card`, `.detail-metric-card`, and `.workflow-card` may remain as structural hooks during migration, but their shared surface, typography, spacing, border, and shadow must be inherited from `components.css`. New page code should prefer canonical classes.

#### Rules for adding or changing styles

1. Before creating a class, search `components.css` for an existing component with the same role.
2. A page stylesheet may control grid/flex layout, ordering, column widths, unique data visualization geometry, and component-specific content alignment.
3. A page stylesheet must not redefine a shared component's background, text color, border, radius, shadow, button state, input state, or dialog surface.
4. Do not add `[data-gt-theme="dark"]` overrides for ordinary components. Define the component once with semantic tokens; the tokens already change with the active theme.
5. Do not use inline styles for reusable visual treatment.
6. Keep business behavior and Streamlit widget keys untouched during CSS-only refactors.

## 8. Page-level application

| Page | Visual priority |
|---|---|
| Home | Clear overview, key metrics, recent activity, quick entry points |
| Project list | Project identity, status, ownership, and entry actions |
| Requirement center | Document context, version/status, search and filtering, requirement list |
| Test point center | Project context, coverage summary, test point hierarchy and status |
| Test case center | Test case discovery, filters, execution/status indicators, bulk actions |
| Project detail | Project identity, key metrics, related requirements and test assets |
| Requirement detail | Requirement content first, version context and analysis grouped clearly |
| Test point detail | Test point information, relationships, scope and traceability |
| Test case detail | Case identity, steps, expected results, execution details and linked assets |

Do not remove or alter existing business functions as part of visual standardization.

## 9. Light/Dark acceptance checklist

- [ ] All page backgrounds, cards, panels, and nested containers use semantic surfaces.
- [ ] All primary, secondary, muted, and disabled text remains readable.
- [ ] Navigation active, hover, focus, and selected states work in both themes.
- [ ] Buttons, inputs, selects, date pickers, text areas, checkboxes, and radio controls are theme-aware.
- [ ] Tables, expanders, tabs, popovers, dialogs, and toasts are theme-aware.
- [ ] Status badges retain semantic meaning and sufficient contrast.
- [ ] Charts and embedded visualizations use theme-aware backgrounds and labels.
- [ ] No page relies on hard-coded white/black backgrounds or text colors.
- [ ] No duplicated global component styles or uncontrolled late-file overrides remain.
- [ ] Switching themes does not require a page reload unless imposed by the Streamlit runtime.
- [ ] Desktop and narrow viewport layouts remain usable.
- [ ] Existing navigation, state, filtering, editing, and data workflows remain unchanged.

## 10. Implementation sequence

1. Introduce semantic tokens and theme definitions.
2. Refactor the global stylesheet into focused files with one import entry.
3. Standardize shared navigation, header, card, button, form, table, and badge styles.
4. Migrate page-specific styles to shared tokens and components.
5. Verify all nine pages in Light and Dark themes.
6. Remove obsolete overrides only after confirming no remaining references.

**Non-goal:** This design system does not authorize changes to business logic, data models, routes, permissions, or workflow behavior.
