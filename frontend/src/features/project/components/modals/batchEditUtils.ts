import { useCallback, useEffect, useRef, useState } from "react"

export const MIXED_VALUE_PLACEHOLDER = "Multiple values (keep unchanged)"

export const BOOLEAN_SELECT_OPTIONS = [
    { label: "True", value: "true" },
    { label: "False", value: "false" },
]

export type BatchFieldSummary<T> =
    | { kind: "same"; value: T | null }
    | { kind: "mixed" }

function normalizeComparable<T>(value: T | null | undefined): T | null {
    if (value === undefined || value === null || value === "") return null
    return value
}

/** Normalize raw booleans and table-formatted "True"/"False" strings into `boolean | null`. */
export function parseBatchBoolean(value: unknown): boolean | null {
    if (value === true || value === false) return value
    if (typeof value === "string") {
        const normalized = value.trim().toLowerCase()
        if (normalized === "true") return true
        if (normalized === "false") return false
    }
    return null
}

/** Map a nullable boolean field value to Select option string or undefined. */
export function boolToSelectValue(val: boolean | null | undefined): string | undefined {
    if (val === true) return "true"
    if (val === false) return "false"
    return undefined
}

/** Resolve valid numeric IDs and matching rows for multi-row batch editing. */
export function extractBatchTargets<R extends Record<string, unknown>>(
    selectedKeys: readonly unknown[],
    rows: readonly R[],
    idKey: string,
): { ids: number[]; records: R[] } {
    const ids = selectedKeys
        .map((key) => Number(key))
        .filter((id) => Number.isFinite(id) && id > 0)
    const idSet = new Set(ids)
    const records = rows.filter((row) => idSet.has(Number(row[idKey])))
    return { ids, records }
}

/**
 * Summarize a field value across selected records for 3-state batch editing.
 * Returns `{ kind: "same", value }` when every record shares the same normalized value,
 * or `{ kind: "mixed" }` when records differ.
 */
export function summarizeBatchField<R, T>(
    records: readonly R[],
    getter: (record: R) => T | null | undefined,
): BatchFieldSummary<T> {
    if (records.length === 0) {
        return { kind: "same", value: null }
    }
    const first = normalizeComparable(getter(records[0]!))
    for (let idx = 1; idx < records.length; idx += 1) {
        const current = normalizeComparable(getter(records[idx]!))
        if (!Object.is(first, current)) {
            return { kind: "mixed" }
        }
    }
    return { kind: "same", value: first }
}

/**
 * Build a minimal PATCH updates object containing only fields the user explicitly touched.
 * Untouched fields are omitted even when empty; explicitly cleared fields preserve `null`.
 */
export function buildDirtyPayload<T extends Record<string, unknown>>(
    values: T,
    dirtyFields: ReadonlySet<keyof T>,
): Partial<T> {
    const updates: Partial<T> = {}
    for (const key of dirtyFields) {
        const raw = values[key]
        updates[key] = (raw === undefined ? null : raw) as T[keyof T]
    }
    return updates
}

/** Shared 3-state form values and dirty-field tracking for batch-edit drawers. */
export function useBatchEditState<V extends Record<string, unknown>>(
    open: boolean,
    summaries: { [K in keyof V]: BatchFieldSummary<V[K]> },
) {
    const buildInitialValues = useCallback(() => {
        const next = {} as V
        for (const key of Object.keys(summaries) as Array<keyof V>) {
            const summary = summaries[key]
            next[key] = (summary.kind === "same" ? summary.value : null) as V[typeof key]
        }
        return next
    }, [summaries])

    const [values, setValues] = useState<V>(buildInitialValues)
    const [dirtyFields, setDirtyFields] = useState<Set<keyof V>>(() => new Set())
    const wasOpenRef = useRef(false)

    useEffect(() => {
        // Initialize only on open transition so parent re-renders never wipe dirty user edits.
        if (open && !wasOpenRef.current) {
            setDirtyFields(new Set())
            setValues(buildInitialValues())
        }
        wasOpenRef.current = open
    }, [open, buildInitialValues])

    const setField = useCallback(<K extends keyof V>(key: K, nextValue: V[K]) => {
        setValues((prev) => ({ ...prev, [key]: nextValue }))
        setDirtyFields((prev) => {
            const next = new Set(prev)
            next.add(key)
            return next
        })
    }, [])

    const setFields = useCallback((updates: Partial<V>, keys: Array<keyof V>) => {
        setValues((prev) => ({ ...prev, ...updates }))
        setDirtyFields((prev) => {
            const next = new Set(prev)
            keys.forEach((k) => next.add(k))
            return next
        })
    }, [])

    const resetField = useCallback(
        <K extends keyof V>(key: K) => {
            const summary = summaries[key]
            setValues((prev) => ({
                ...prev,
                [key]: (summary.kind === "same" ? summary.value : null) as V[K],
            }))
            setDirtyFields((prev) => {
                const next = new Set(prev)
                next.delete(key)
                return next
            })
        },
        [summaries],
    )

    return { values, dirtyFields, setField, setFields, resetField }
}
