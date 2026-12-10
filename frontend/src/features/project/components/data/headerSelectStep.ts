export type HeaderSelectStep = "page" | "all" | "clear"

/**
 * Header checkbox cycle:
 * none/partial → select the current page
 * current page, with more filtered rows available → select every matching row
 * everything (or no way to load the rest) → clear
 */
export function nextHeaderSelectStep(input: {
    visibleKeys: readonly string[]
    selectedKeys: ReadonlySet<string>
    totalCount: number
    canLoadAll: boolean
}): HeaderSelectStep {
    const { visibleKeys, selectedKeys, totalCount, canLoadAll } = input
    const pageSelected = visibleKeys.length > 0 && visibleKeys.every((key) => selectedKeys.has(key))
    if (!pageSelected) return "page"
    if (canLoadAll && totalCount > visibleKeys.length && selectedKeys.size < totalCount) return "all"
    return "clear"
}

export async function collectAllPages<T>(
    pageSize: number,
    fetchPage: (page: number, pageSize: number) => Promise<{ rows: T[]; total: number }>,
): Promise<T[]> {
    const size = Math.max(1, Math.floor(pageSize) || 1)
    const collected: T[] = []
    let page = 1
    let total = Number.POSITIVE_INFINITY
    while (collected.length < total && page <= 1000) {
        const result = await fetchPage(page, size)
        const reported = Number(result.total)
        total = Number.isFinite(reported) && reported >= 0 ? reported : collected.length + result.rows.length
        if (result.rows.length === 0) break
        collected.push(...result.rows)
        if (result.rows.length < size) break
        page += 1
    }
    return collected.slice(0, Number.isFinite(total) ? total : collected.length)
}
