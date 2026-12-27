# Pucket UI Agent Guide

> This file is the single source of truth for Pucket’s user-interface design, UX behavior, and frontend implementation conventions.
>
> Use the installed skills named below as review and implementation methods, but use this document as the product-specific design authority. Do not invent a competing visual system or consult another UI guide when this file answers the question.

## Product context

Pucket is a workspace for safely evolving prompts: teams create and version prompts, promote versions with labels, evaluate real runs, compare outcomes, and use experiments to determine which prompt performs best.

Primary users are prompt engineers, evaluators or quality leads, product or engineering leads, collaborators or reviewers, and workspace owners.

The interface must make these questions easy to answer:

1. What prompt version is active?
2. What changed from the previous version?
3. Who changed it and why?
4. How is it performing in real runs?
5. Is it safe to promote, pause, or roll back?

The common path is:

```text
Create prompt → create version → test/inspect runs → compare → promote → monitor
```

## Authority and required skills

### Authority order

1. The user’s explicit request for the current task.
2. This `AGENTS.md` for Pucket-specific UI decisions.
3. The installed skills below for their specialized checks and techniques.
4. Existing implementation patterns, only when they do not conflict with this guide.

`UI_UX_AGENT_CONTEXT.md` is legacy context. It may help explain product workflows, but it is not a second design authority. If it conflicts with this file, follow `AGENTS.md`.

### Skill routing

- `frontend-design`: use when creating or substantially reshaping UI. Make deliberate, product-specific choices and self-critique against the Pucket direction. Do not apply its generic defaults when this guide has a more specific decision.
- `web-design-guidelines`: use when reviewing UI, accessibility, interaction quality, or responsive behavior. Read its bundled reference before each review and report actionable findings with file and line locations.
- `vercel-react-best-practices`: use when writing, reviewing, or refactoring React or Next.js code. Apply the relevant performance rules, especially avoiding waterfalls, unnecessary client work, large bundles, and avoidable rerenders.

For a new screen: read this guide, plan the information hierarchy, apply `frontend-design`, implement with the project’s existing stack, then review with `web-design-guidelines`. For React/Next.js changes, also apply `vercel-react-best-practices`.

## Design direction

### Brand

Pucket is a minimal, monochromatic, engineering-first workspace inspired by Vercel’s precision and restraint, but it must remain recognizably Pucket rather than a copy.

- Personality: professional, not corporate; technical, not intimidating; minimal, not empty; data-rich, not overwhelming; modern, not futuristic for its own sake.
- Positioning: **Precision. Clarity. Control.**
- Defining rule: **neutral by default; blue only when something deserves attention.**
- Brand mark: prefer a simple monochrome geometric symbol that works as an application icon and favicon.
- Iconography: Lucide icons, used consistently and paired with accessible names where needed.

### Product principles

- Make current state obvious. Show active versions, labels, experiment state, and recent performance without requiring inference from IDs.
- Keep history visible but lightweight. Make immutable versions easy to inspect without turning the workflow into heavyweight version control.
- Separate drafting from promotion. Editing or saving a version never silently makes it live.
- Show impact next to change. Keep diffs and relevant run or evaluation metrics in the same review flow.
- Optimize for the common path. Related actions should feel continuous across prompt, version, run, experiment, and promotion workflows.
- Use progressive disclosure. Show the decision needed now; place raw payloads, advanced filters, technical IDs, and metadata behind secondary panels or expansion.
- Make consequential actions deliberate. Promotion, archive, restore, member removal, and experiment status changes need clear confirmation, useful before/after context, and immediate result feedback.
- Content is the interface. Do not add decoration that competes with prompt templates, diffs, run data, or analytics.

## Visual system

### Color tokens

Use semantic CSS variables and theme tokens. Do not scatter hex values through feature components.

#### Brand and interaction

| Token | Light / shared value | Use |
| --- | --- | --- |
| `--brand` | `#2563EB` | Primary action and active interaction |
| `--brand-hover` | `#1D4ED8` | Hover or pressed primary interaction |
| `--brand-strong` | `#3B82F6` | Dark-theme primary accent / high-emphasis blue |
| `--brand-soft` | `#EFF6FF` | Selected or informational blue tint |

Blue is reserved for primary actions, selection, focus, links, and meaningful interactive state. It must not become the page background or a decorative wash.

#### Light theme

| Token | Value |
| --- | --- |
| `--background` | `#FAFAFA` |
| `--surface` | `#FFFFFF` |
| `--surface-secondary` | `#F4F4F5` |
| `--surface-tertiary` | `#E4E4E7` |
| `--border` | `#E4E4E7` |
| `--muted` | `#A1A1AA` |
| `--muted-foreground` | `#71717A` |
| `--foreground` | `#18181B` |
| `--strong-foreground` | `#09090B` |

#### Dark theme

| Token | Value |
| --- | --- |
| `--background` | `#09090B` |
| `--surface` | `#111113` |
| `--surface-secondary` | `#18181B` |
| `--surface-elevated` | `#202024` |
| `--border` | `#27272A` |
| `--muted` | `#71717A` |
| `--muted-foreground` | `#A1A1AA` |
| `--foreground` | `#FAFAFA` |

#### Semantic status colors

| Meaning | Light | Dark |
| --- | --- | --- |
| Success | `#16A34A` | `#4ADE80` |
| Warning | `#D97706` | `#FBBF24` |
| Error | `#DC2626` | `#F87171` |
| Information | `#2563EB` | `#60A5FA` |
| Neutral | `#71717A` | `#A1A1AA` |

Use status color with text, icons, or labels; never use color alone. Production, candidate, draft, archived, paused, completed, and failed are distinct states and must remain distinct in copy and interaction, not just color.

### Typography

- UI: Geist Sans.
- Technical content: Geist Mono for prompt templates, variables, JSON, version diffs, IDs, and technical values.
- Use sentence case by default. Avoid all-caps labels and decorative eyebrow text.
- Keep normal interface text readable in dense layouts; compact does not mean tiny.

| Element | Size | Weight |
| --- | --- | --- |
| Page title | 24px | 600 |
| Section title | 16px | 600 |
| Card title | 14px | 600 |
| Body | 13px | 400 |
| Secondary text | 12px | 400 |
| Table header | 11px | 500 |
| Caption | 11px | 400 |
| Code editor | 13px | 400 |

Prefer line lengths below 80 characters for explanatory text. Typography should establish hierarchy; do not rely on color or decoration to do all the work.

### Spacing, shape, and dimensions

Use a 4px base spacing scale:

| Token | Value | Typical use |
| --- | --- | --- |
| `space-1` | 4px | Icon/text gap |
| `space-2` | 8px | Compact component spacing |
| `space-3` | 12px | Input padding |
| `space-4` | 16px | Standard component spacing |
| `space-5` | 20px | Section spacing |
| `space-6` | 24px | Card padding |
| `space-8` | 32px | Major section separation |
| `space-12` | 48px | Page-level separation |

| Component | Size |
| --- | --- |
| Small badge radius | 4px |
| Input/button radius | 6px |
| Card radius | 8px |
| Dialog/drawer/large container radius | 12px |
| Standard input/button height desktop | 36px |
| Standard input/button height touch | 40–44px |
| Table row height | 44–48px |

Use subtle 1px borders. Shadows are minimal and not the default elevation treatment. Avoid excessive rounded corners, giant cards, and pill-shaped buttons.

### Application shell

- Persistent desktop sidebar: 240px.
- Collapsed sidebar: 64px.
- Top header: 56px desktop, 52–56px mobile.
- Desktop page padding: 32px; mobile: 16px.
- Main content max width: 1440px, while tables and editors may use available width.
- Sidebar and cards use theme surfaces, not brand color fills.

Recommended navigation:

```text
Workspace switcher
└── Project
    ├── Overview
    ├── Prompts
    │   └── Prompt detail
    │       ├── Active version
    │       ├── Versions
    │       ├── Compare
    │       ├── Labels / promotion
    │       └── Runs
    ├── Experiments
    ├── Runs
    ├── Evaluations
    ├── Team
    └── Project settings
```

Daily work areas—Overview, Prompts, Experiments, Runs, and Evaluations—belong in primary navigation. Team and settings are secondary administration areas.

## Component rules

### Buttons and actions

- Use one primary action per major section.
- Primary actions use blue; secondary actions remain neutral; destructive actions use red only when truly destructive.
- Use explicit labels for important actions: `Create prompt`, `Save version`, `Compare`, `Promote to production`, `Archive prompt`.
- Keep action names stable across the flow. A button labeled `Publish` should produce feedback labeled `Published`.
- Icon-only actions require an accessible name and tooltip.
- Implement loading, disabled, hover, focus, and error states.
- Do not place multiple visually dominant actions side by side without a clear hierarchy.

### Forms and inputs

- Put labels above fields; never make a placeholder the only label.
- Use neutral surfaces and thin borders by default.
- Use a clearly visible blue focus ring.
- Invalid fields need an explanatory message and not only a red border.
- Put helpful descriptions below complex fields.
- Preserve user input on validation failure and explain how to recover.

### Cards and panels

Use cards only for meaningful groups of information. Default to a 1px border, no shadow, 16px padding, and an 8px radius. Separate header and content with spacing or a subtle divider. Avoid nested card stacks; use layout, headings, and dividers instead.

### Tables

- Use sentence-case headers where possible; do not make every header uppercase for decoration.
- Keep rows 44–48px high with about 12px horizontal padding.
- Use subtle horizontal separators and a restrained hover background.
- Use a subtle blue tint for selected rows.
- Right-align numeric values; make dates and IDs visually secondary.
- Provide proper table headers and keyboard-accessible row actions.
- On mobile, use stacked rows or controlled horizontal scrolling only when column relationships must remain intact.

### Status badges

Use consistent, restrained badges with text and color. Standard states include `Production`, `Candidate`, `Draft`, `Paused`, `Failed`, and `Archived`. The label must communicate the state without requiring color perception.

## Domain-specific patterns

### Prompt editor

The editor should feel like a lightweight IDE, not a generic textarea.

- Header: prompt name, version context, and save action.
- Main region: large monospace template editor that preserves whitespace exactly.
- Side panel: variables and configuration.
- Footer: validation feedback and template statistics.
- Optional preview panel.
- Keep editing space generous even when surrounding screens use compact density.
- Make editor controls accessible even when specialized keyboard navigation is used.

Creating or editing a version must not promote it automatically. After saving, offer `Compare`, `Run test`, and `Assign label` as explicit next actions.

### Version comparison

Use recognizable code-review conventions:

- Green additions, red removals, neutral unchanged content, blue selected comparison context.
- Show base and target versions clearly.
- Group configuration changes into added, removed, and changed fields.
- Include creator, timestamp, labels, and change summary.
- Link to relevant run performance when available.
- Explain behavioral meaning; do not make raw JSON the only view.

### Experiment analytics

- Use neutral gridlines and clear legends.
- Use blue for the selected variant and restrained supporting colors for others.
- Include sample sizes with performance metrics.
- Provide accessible tooltips and a text/data alternative.
- Do not declare a winner or imply statistical confidence unless the underlying evaluation supports it.
- Avoid gradients and unnecessarily colorful charts.

### Run inspection

Order run details by user value:

1. Execution summary.
2. Metrics.
3. Evaluation results.
4. Input variables.
5. Raw input/output.
6. Related prompt and experiment.

Raw payloads must be collapsible, copyable, and syntax-highlighted. Keep them out of the initial run table. Make retention or unavailable-payload state explicit.

## Responsive behavior

Do not simply shrink the desktop interface. Reorganize information around the immediate task.

### Desktop: 1024px and above

- Persistent sidebar.
- Multi-column layouts where useful.
- Side-by-side editors and diffs.
- Full tables.
- Right-side inspection drawers.

### Tablet: 768px–1023px

- Collapsible sidebar.
- Fewer columns and more progressive disclosure.
- Collapsible editor configuration panels.
- Drawers may use more of the viewport.

### Mobile: below 768px

- Sidebar becomes a navigation drawer.
- Use a single-column layout.
- Use full-screen editors and run details when needed.
- Keep important actions easy to reach.
- Convert tables to cards or use deliberate horizontal scrolling where relationships matter.

## Light and dark themes

Both themes are first-class experiences. Support system preference on first visit, a manual light/dark/system setting, persistence of the user’s choice, and no flash of the wrong theme on load.

Charts, editors, tooltips, dialogs, code blocks, borders, and semantic status colors must all work in both themes. Use semantic variables so feature components do not need theme-specific hardcoded colors.

## Accessibility and interaction standards

- Target WCAG AA: 4.5:1 for normal text and 3:1 for large text.
- All interactive elements must be keyboard reachable.
- Focus indicators must remain clearly visible.
- Prefer 44×44px touch targets.
- Icon buttons require accessible names.
- Form validation needs text explanations, not color alone.
- Tables need real headers and keyboard-accessible controls.
- Charts need text summaries or accessible data alternatives.
- Experiment status and promotion state must never be communicated through color alone.
- Respect `prefers-reduced-motion`.

Motion should make the product feel fast and explain a state change, not entertain:

| Interaction | Duration |
| --- | --- |
| Button hover | 100–150ms |
| Dropdown | 120–160ms |
| Tooltip | 150ms |
| Drawer | 180–220ms |
| Modal | 150–180ms |
| Tab transition | 100–150ms |

Avoid parallax, bouncing, decorative animation, and blanket entrance animations. Prefer loading skeletons for content placeholders and immediate updates after successful mutations.

## Screen density

Compact information density is not a universal layout mode.

| Screen | Emphasis | Density |
| --- | --- | --- |
| Overview | Important metrics and activity | Medium |
| Prompts | Searchable data table | Compact |
| Prompt detail | Version and active state | Medium |
| Prompt editor | Template readability | Spacious editor |
| Version comparison | Diff and impact | Compact |
| Experiments | Metrics and allocation | Medium |
| Experiment detail | Analytics | Medium |
| Runs | Search and data table | Compact |
| Run details | Structured technical data | Compact |
| Evaluations | Rubric and schema fields | Medium |
| Team | Member table | Compact |
| Settings | Forms and descriptions | Medium |

## Implementation conventions

The intended foundation is React, Tailwind CSS v4, and shadcn with the Base UI Nova preset. Reuse the project’s existing conventions rather than introducing another component framework.

Recommended ownership layers:

1. Primitive components: buttons, inputs, badges, dialogs, drawers, tabs, tables.
2. Shared application components: app shell, page headers, filters, data tables, empty states, status badges, command menu.
3. Feature components: prompt editor, version diff, run metrics, experiment allocation, evaluation rubric.

Suggested organization:

```text
src/
├── styles/
│   ├── globals.css
│   ├── theme.css
│   └── tokens.css
├── components/
│   ├── ui/
│   └── shared/
└── features/
    ├── prompts/
    ├── experiments/
    ├── runs/
    ├── evaluations/
    └── team/
```

Implementation requirements:

- Define theme-dependent values as semantic CSS variables and map them to Tailwind v4 and shadcn variables.
- Keep all UI colors, radii, spacing, layout dimensions, and density values tokenized.
- Use the shared theme provider and keep dark mode consistent in third-party components.
- Prefer shared primitives and shared interaction patterns over feature-local variations.
- Keep feature-specific domain components out of generic primitives.
- Preserve server/client boundaries and avoid unnecessary client components.
- For independent async work, parallelize requests; do not introduce avoidable waterfalls.
- Keep heavy editors, charts, and other large features out of the initial bundle when they are not immediately needed.
- Do not use raw JSON as the default interface for nontechnical workflows.

## Explicitly avoid

- Excessive gradients, glows, or purple washes.
- Huge rounded cards, pill-shaped buttons, and decorative shadows.
- Different button styles on different screens.
- Too many chart colors or unsupported “winner” claims.
- Giant dashboard cards with little useful information.
- Unnecessary animation.
- Tiny text used to force density.
- Excessive nested cards.
- Raw JSON as the primary workflow for ordinary users.
- Generic SaaS-card kits, default hero treatments, or decoration without information value.

Prefer neutral surfaces, thin borders, strong typography, clear hierarchy, contextual actions, compact tables, readable editors, restrained blue accents, and consistent behavior.

## Delivery checklist

Before considering a UI change complete, verify:

- The screen follows this guide’s tokens, hierarchy, and density rules.
- Neutral surfaces carry most of the visual weight; blue has a specific interaction purpose.
- Primary, secondary, destructive, loading, disabled, focus, empty, error, and success states exist as appropriate.
- Light and dark themes both work without hardcoded feature colors.
- Mobile behavior reorganizes content instead of merely shrinking it.
- Keyboard navigation, focus visibility, labels, contrast, touch targets, and reduced motion are handled.
- Status is communicated with text or structure as well as color.
- Copy uses plain, stable, active language and names the user’s action.
- The implementation reuses shared primitives and avoids unnecessary nested containers.
- React/Next.js performance considerations from `vercel-react-best-practices` were applied where relevant.
- A UI review with `web-design-guidelines` has been completed for meaningful screen changes.
