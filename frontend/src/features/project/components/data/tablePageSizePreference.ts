/** Shared across dashboard tables so switching pages keeps the last rows-per-page choice. */
export const TABLE_PAGE_SIZE_STORAGE_KEY = "eco-signal.table.page-size"

const TABLE_PAGE_SIZE_OPTIONS = [10, 20, 50, 100] as const

function isTablePageSize(value: number): value is (typeof TABLE_PAGE_SIZE_OPTIONS)[number] {
    return (TABLE_PAGE_SIZE_OPTIONS as readonly number[]).includes(value)
}

export function readTablePageSize(fallback: number): number {
    try {
        const parsed = Number(sessionStorage.getItem(TABLE_PAGE_SIZE_STORAGE_KEY))
        if (isTablePageSize(parsed)) return parsed
    } catch {
        // Private browsing or blocked storage falls back to the table default.
    }
    return fallback
}

export function writeTablePageSize(pageSize: number) {
    if (!isTablePageSize(pageSize)) return
    try {
        sessionStorage.setItem(TABLE_PAGE_SIZE_STORAGE_KEY, String(pageSize))
    } catch {
        // Private browsing or blocked storage must not break the table.
    }
}
