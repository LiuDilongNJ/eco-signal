import { describe, expect, it } from "vitest"
import { computeNextRowSelection } from "../useMultiRowSelection"

describe("computeNextRowSelection", () => {
    const orderedKeys = [10, 20, 30, 40, 50]

    it("toggles single row and sets anchor on ordinary click", () => {
        const res = computeNextRowSelection({
            orderedKeys,
            currentSelected: new Set<number>(),
            anchorKey: null,
            clickedKey: 20,
            shiftKey: false,
        })
        expect(Array.from(res.nextSelected)).toEqual([20])
        expect(res.nextAnchorKey).toBe(20)
    })

    it("selects contiguous range forward and keeps anchor on Shift+Click", () => {
        const res = computeNextRowSelection({
            orderedKeys,
            currentSelected: new Set([20]),
            anchorKey: 20,
            clickedKey: 40,
            shiftKey: true,
            targetSelected: true,
        })
        expect(Array.from(res.nextSelected).sort()).toEqual([20, 30, 40])
        expect(res.nextAnchorKey).toBe(20)
    })

    it("selects contiguous range backward when clicked index precedes anchor", () => {
        const res = computeNextRowSelection({
            orderedKeys,
            currentSelected: new Set([40]),
            anchorKey: 40,
            clickedKey: 10,
            shiftKey: true,
        })
        expect(Array.from(res.nextSelected).sort()).toEqual([10, 20, 30, 40])
        expect(res.nextAnchorKey).toBe(40)
    })

    it("deselects contiguous range when targetSelected is false", () => {
        const res = computeNextRowSelection({
            orderedKeys,
            currentSelected: new Set([10, 20, 30, 40, 50]),
            anchorKey: 20,
            clickedKey: 40,
            shiftKey: true,
            targetSelected: false,
        })
        expect(Array.from(res.nextSelected).sort()).toEqual([10, 50])
        expect(res.nextAnchorKey).toBe(20)
    })

    it("falls back to single toggle when anchorKey is no longer visible", () => {
        const res = computeNextRowSelection({
            orderedKeys,
            currentSelected: new Set([99]),
            anchorKey: 99,
            clickedKey: 30,
            shiftKey: true,
        })
        expect(Array.from(res.nextSelected).sort((a, b) => a - b)).toEqual([30, 99])
        expect(res.nextAnchorKey).toBe(30)
    })
})
