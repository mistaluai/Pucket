import type { MouseEvent as ReactMouseEvent } from 'react'
import { navigate } from '../projects/utils'

export const SCHEMA_NAME_MAX_LENGTH = 100
export const MAX_SCHEMA_FIELDS_BYTES = 65_536
export const MAX_JSON_DEPTH = 20

export function handleClientNavigation(
  event: ReactMouseEvent<HTMLAnchorElement>,
  href: string,
): void {
  if (
    event.defaultPrevented ||
    event.button !== 0 ||
    event.metaKey ||
    event.ctrlKey ||
    event.shiftKey ||
    event.altKey
  ) {
    return
  }
  event.preventDefault()
  navigate(href)
}

export function jsonValuesEqual(left: unknown, right: unknown): boolean {
  if (Object.is(left, right)) return true
  if (typeof left !== typeof right || left === null || right === null) return false
  if (Array.isArray(left) || Array.isArray(right)) {
    if (!Array.isArray(left) || !Array.isArray(right)) return false
    if (left.length !== right.length) return false
    return left.every((item, idx) => jsonValuesEqual(item, right[idx]))
  }
  if (typeof left === 'object' && typeof right === 'object') {
    const leftObj = left as Record<string, unknown>
    const rightObj = right as Record<string, unknown>
    const leftKeys = Object.keys(leftObj)
    const rightKeys = Object.keys(rightObj)
    if (leftKeys.length !== rightKeys.length) return false
    return leftKeys.every(
      (key) =>
        Object.prototype.hasOwnProperty.call(rightObj, key) &&
        jsonValuesEqual(leftObj[key], rightObj[key]),
    )
  }
  return false
}

export function evaluationsPath(projectId: string): string {
  return `/projects/${projectId}/evaluations`
}

export function evaluationDetailPath(projectId: string, schemaId: string): string {
  return `/projects/${projectId}/evaluations/${encodeURIComponent(schemaId)}`
}

export function validateSchemaName(value: string): string | null {
  const trimmed = value.trim()
  if (!trimmed) return 'Enter an evaluation schema name.'
  if (trimmed.includes('\0')) return 'Schema name contains invalid characters.'
  if (trimmed.length > SCHEMA_NAME_MAX_LENGTH) {
    return `Schema name must be at most ${SCHEMA_NAME_MAX_LENGTH} characters.`
  }
  return null
}

function getJsonDepth(value: unknown, current = 1): number {
  if (current > MAX_JSON_DEPTH) return current
  if (Array.isArray(value)) {
    let max = current
    for (const item of value) {
      max = Math.max(max, getJsonDepth(item, current + 1))
      if (max > MAX_JSON_DEPTH) return max
    }
    return max
  }
  if (value !== null && typeof value === 'object') {
    let max = current
    for (const child of Object.values(value)) {
      max = Math.max(max, getJsonDepth(child, current + 1))
      if (max > MAX_JSON_DEPTH) return max
    }
    return max
  }
  return current
}

export function parseAndValidateSchemaFields(
  rawJson: string,
): { fields?: Record<string, unknown>; error?: string } {
  const trimmed = rawJson.trim()
  if (!trimmed) {
    return { error: 'Enter schema fields as a JSON object.' }
  }
  let parsed: unknown
  try {
    parsed = JSON.parse(trimmed)
  } catch {
    return { error: 'Schema fields must be valid JSON.' }
  }
  if (parsed === null || typeof parsed !== 'object' || Array.isArray(parsed)) {
    return { error: 'Schema fields must be a JSON object.' }
  }
  if (getJsonDepth(parsed) > MAX_JSON_DEPTH) {
    return { error: `Schema fields cannot exceed ${MAX_JSON_DEPTH} levels of nesting.` }
  }
  const byteLength = new TextEncoder().encode(JSON.stringify(parsed)).length
  if (byteLength > MAX_SCHEMA_FIELDS_BYTES) {
    return { error: 'Schema fields exceed the 64 KiB size limit.' }
  }
  const obj = parsed as Record<string, unknown>
  if (obj.properties && typeof obj.properties === 'object' && !Array.isArray(obj.properties)) {
    for (const [propName, propDef] of Object.entries(
      obj.properties as Record<string, unknown>,
    )) {
      if (propDef && typeof propDef === 'object' && !Array.isArray(propDef)) {
        const spec = propDef as Record<string, unknown>
        if (
          typeof spec.minimum === 'number' &&
          typeof spec.maximum === 'number' &&
          spec.minimum > spec.maximum
        ) {
          return {
            error: `Minimum cannot exceed maximum for property "${propName}".`,
          }
        }
      }
    }
  }
  return { fields: obj }
}

export type SchemaFieldType = 'number' | 'integer' | 'boolean' | 'string'

export type StructuredSchemaField = {
  id: string
  name: string
  type: SchemaFieldType
  minimum?: string
  maximum?: string
  description?: string
}

export function extractStructuredFields(
  fields: Record<string, unknown>,
): StructuredSchemaField[] | null {
  const props = fields.properties
  if (!props || typeof props !== 'object' || Array.isArray(props)) {
    return null
  }
  const entries = Object.entries(props as Record<string, unknown>)
  if (entries.length === 0) return []
  const result: StructuredSchemaField[] = []
  for (let i = 0; i < entries.length; i += 1) {
    const [name, def] = entries[i]
    if (!def || typeof def !== 'object' || Array.isArray(def)) {
      return null
    }
    const spec = def as Record<string, unknown>
    const rawType = spec.type
    if (
      rawType !== 'number' &&
      rawType !== 'integer' &&
      rawType !== 'boolean' &&
      rawType !== 'string'
    ) {
      return null
    }
    result.push({
      id: `field-${i}-${name}`,
      name,
      type: rawType,
      minimum: typeof spec.minimum === 'number' ? String(spec.minimum) : undefined,
      maximum: typeof spec.maximum === 'number' ? String(spec.maximum) : undefined,
      description: typeof spec.description === 'string' ? spec.description : undefined,
    })
  }
  return result
}

export function summarizeSchemaFields(fields: Record<string, unknown>): string {
  const structured = extractStructuredFields(fields)
  if (structured !== null) {
    if (structured.length === 0) return 'No fields defined'
    const names = structured.slice(0, 3).map((f) => `${f.name} (${f.type})`)
    return structured.length > 3
      ? `${names.join(', ')} +${structured.length - 3} more`
      : names.join(', ')
  }
  const keys = Object.keys(fields)
  if (keys.length === 0) return 'Empty schema'
  return `${keys.length} top-level key${keys.length === 1 ? '' : 's'}`
}
