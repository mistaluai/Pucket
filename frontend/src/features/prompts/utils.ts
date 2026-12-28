export const SLUG_MAX_LENGTH = 100
export const SLUG_PATTERN = /^[a-z0-9]+(?:-[a-z0-9]+)*$/
export const MAX_TEMPLATE_LENGTH = 100_000
export const MAX_CONFIG_BYTES = 32_768
export const MAX_CHANGE_SUMMARY_LENGTH = 500
export const RESERVED_LABEL_NAMES = new Set(['latest'])

export function formatActorType(actorType: 'user' | 'api_key' | 'agent' | 'worker' | null): string {
  switch (actorType) {
    case 'user':
      return 'User'
    case 'api_key':
      return 'API key'
    case 'agent':
      return 'Agent'
    case 'worker':
      return 'Worker'
    default:
      return '—'
  }
}

export function extractTemplateVariables(template: string): string[] {
  const matches = template.matchAll(/\{\{\s*([a-zA-Z0-9_.-]+)\s*\}\}/g)
  const unique = new Set<string>()
  for (const match of matches) {
    if (match[1]) unique.add(match[1])
  }
  return Array.from(unique)
}

export function promptPath(projectId: string, promptName: string): string {
  return `/projects/${projectId}/prompts/${encodeURIComponent(promptName)}`
}

export function toPromptSlug(value: string): string {
  return value
    .trim()
    .toLowerCase()
    .replace(/[\s_]+/g, '-')
    .replace(/[^a-z0-9-]/g, '')
    .replace(/-+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, SLUG_MAX_LENGTH)
}

export function validatePromptName(value: string): string | null {
  const trimmed = value.trim()
  if (!trimmed) return 'Enter a prompt name.'
  if (trimmed.length > SLUG_MAX_LENGTH) {
    return `Prompt name must be at most ${SLUG_MAX_LENGTH} characters.`
  }
  if (!SLUG_PATTERN.test(trimmed)) {
    return 'Use lowercase letters, numbers, and single hyphens between segments (e.g. code-reviewer).'
  }
  return null
}

export function validatePromptTemplate(value: string): string | null {
  if (value.includes('\0')) {
    return 'Prompt template cannot contain NUL characters.'
  }
  if (!value.trim()) {
    return 'Enter an initial prompt template.'
  }
  if (value.length > MAX_TEMPLATE_LENGTH) {
    return `Prompt template must be at most ${MAX_TEMPLATE_LENGTH.toLocaleString()} characters.`
  }
  return null
}

export function validateLabelName(value: string): string | null {
  const trimmed = value.trim()
  if (!trimmed) return 'Enter a label name.'
  if (trimmed.length > SLUG_MAX_LENGTH) {
    return `Label must be at most ${SLUG_MAX_LENGTH} characters.`
  }
  if (!SLUG_PATTERN.test(trimmed)) {
    return 'Labels must use lowercase letters, numbers, and hyphens (e.g. production).'
  }
  if (RESERVED_LABEL_NAMES.has(trimmed) || /^\d+$/.test(trimmed)) {
    return "Label name cannot be 'latest' or numeric-only."
  }
  return null
}

export function parseAndValidateLabels(raw: string): {
  labels: string[]
  error: string | null
} {
  const parts = raw
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean)

  const unique: string[] = []
  const seen = new Set<string>()
  for (const part of parts) {
    const err = validateLabelName(part)
    if (err) {
      return { labels: [], error: `Invalid label "${part}": ${err}` }
    }
    if (!seen.has(part)) {
      seen.add(part)
      unique.push(part)
    }
  }
  return { labels: unique, error: null }
}

export function parseAndValidateConfigJson(raw: string): {
  config: Record<string, unknown>
  error: string | null
} {
  const trimmed = raw.trim()
  if (!trimmed) {
    return { config: {}, error: null }
  }

  let parsed: unknown
  try {
    parsed = JSON.parse(trimmed)
  } catch {
    return { config: {}, error: 'Config must be valid JSON.' }
  }

  if (parsed === null || typeof parsed !== 'object' || Array.isArray(parsed)) {
    return { config: {}, error: 'Config must be a JSON object.' }
  }

  const bytes = new TextEncoder().encode(JSON.stringify(parsed)).length
  if (bytes > MAX_CONFIG_BYTES) {
    return {
      config: {},
      error: `Config must be at most ${MAX_CONFIG_BYTES.toLocaleString()} bytes.`,
    }
  }

  return { config: parsed as Record<string, unknown>, error: null }
}
