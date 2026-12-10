import { useCallback, useEffect, useRef, type Key } from "react"

export interface ComputeRowSelectionParams<K extends Key> {
    orderedKeys: readonly K[]
    currentSelected: ReadonlySet<K>
    anchorKey: K | null
    clickedKey: K
    shiftKey: boolean
    /** Explicit target selection state (used by checkbox clicks). */
    targetSelected?: boolean
}

export interface ComputeRowSelectionResult<K extends Key> {
    nextSelected: Set<K>
    nextAnchorKey: K | null
}

/**
 * Compute next multi-row selection set and anchor key.
 *
 * - Normal / Ctrl+Click toggles the clicked row and updates the range anchor.
 * - Shift+Click applies the target selection state across the contiguous visible slice
 *   between `anchorKey` and `clickedKey`, keeping `anchorKey` stable for chained Shift+Clicks.
 */
export function computeNextRowSelection<K extends Key>({
    orderedKeys,
    currentSelected,
    anchorKey,
    clickedKey,
    shiftKey,
    targetSelected,
}: ComputeRowSelectionParams<K>): ComputeRowSelectionResult<K> {
    const next = new Set(currentSelected)
    const shouldSelect = targetSelected ?? !currentSelected.has(clickedKey)

    if (shiftKey && anchorKey !== null) {
        const anchorIndex = orderedKeys.indexOf(anchorKey)
        const clickedIndex = orderedKeys.indexOf(clickedKey)
        if (anchorIndex !== -1 && clickedIndex !== -1) {
            const start = Math.min(anchorIndex, clickedIndex)
            const end = Math.max(anchorIndex, clickedIndex)
            for (let idx = start; idx <= end; idx += 1) {
                const key = orderedKeys[idx]
                if (key === undefined) continue
                if (shouldSelect) {
                    next.add(key)
                } else {
                    next.delete(key)
                }
            }
            return { nextSelected: next, nextAnchorKey: anchorKey }
        }
    }

    if (shouldSelect) {
        next.add(clickedKey)
    } else {
        next.delete(clickedKey)
    }
    return { nextSelected: next, nextAnchorKey: clickedKey }
}

/** Clear accidental browser text selection created during Shift+Click range selection. */
export function clearBrowserTextSelection(): void {
    if (typeof window === "undefined") return
    window.getSelection?.()?.removeAllRanges?.()
}

export interface UseMultiRowSelectionReturn<K extends Key> {
    handleRowClick: (key: K, shiftKey: boolean) => void
    handleCheckboxChange: (key: K, checked: boolean, shiftKey: boolean) => void
}

/** Manage anchor tracking and Shift/Ctrl/ordinary click selection for table rows. */
export function useMultiRowSelection<K extends Key>(
    orderedKeys: readonly K[],
    setSelectedKeys: (updater: (prev: Set<K>) => Set<K>) => void,
    selectedSize: number,
): UseMultiRowSelectionReturn<K> {
    const anchorKeyRef = useRef<K | null>(null)

    useEffect(() => {
        if (selectedSize === 0) {
            anchorKeyRef.current = null
        }
    }, [selectedSize])

    const applySelection = useCallback(
        (key: K, shiftKey: boolean, targetSelected?: boolean) => {
            if (shiftKey) {
                clearBrowserTextSelection()
            }
            setSelectedKeys((prev) => {
                const { nextSelected, nextAnchorKey } = computeNextRowSelection({
                    orderedKeys,
                    currentSelected: prev,
                    anchorKey: anchorKeyRef.current,
                    clickedKey: key,
                    shiftKey,
                    targetSelected,
                })
                anchorKeyRef.current = nextAnchorKey
                return nextSelected
            })
        },
        [orderedKeys, setSelectedKeys],
    )

    const handleRowClick = useCallback(
        (key: K, shiftKey: boolean) => {
            applySelection(key, shiftKey)
        },
        [applySelection],
    )

    const handleCheckboxChange = useCallback(
        (key: K, checked: boolean, shiftKey: boolean) => {
            applySelection(key, shiftKey, checked)
        },
        [applySelection],
    )

    return { handleRowClick, handleCheckboxChange }
}
