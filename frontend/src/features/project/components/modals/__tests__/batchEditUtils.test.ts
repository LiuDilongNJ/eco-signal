import { describe, expect, it } from "vitest"
import {
    boolToSelectValue,
    buildDirtyPayload,
    extractBatchTargets,
    parseBatchBoolean,
    summarizeBatchField,
} from "../batchEditUtils"

describe("batchEditUtils", () => {
    it("summarizes identical values and detects mixed values", () => {
        const rows = [
            { id: 1, medium: "Air", note: "same" },
            { id: 2, medium: "Water", note: "same" },
        ]
        expect(summarizeBatchField(rows, (r) => r.medium)).toEqual({ kind: "mixed" })
        expect(summarizeBatchField(rows, (r) => r.note)).toEqual({ kind: "same", value: "same" })
    })

    it("treats empty strings, undefined, and null uniformly", () => {
        const rows = [
            { doi: "" },
            { doi: null },
            { doi: undefined },
        ]
        expect(summarizeBatchField(rows, (r) => r.doi)).toEqual({ kind: "same", value: null })
    })

    it("normalizes both native booleans and True/False strings", () => {
        expect(parseBatchBoolean(true)).toBe(true)
        expect(parseBatchBoolean("True")).toBe(true)
        expect(parseBatchBoolean("false")).toBe(false)
        expect(parseBatchBoolean("")).toBeNull()
        expect(parseBatchBoolean(undefined)).toBeNull()
    })

    it("builds minimal payload containing only dirty fields and explicit nulls", () => {
        const values = {
            site_id: 5,
            doi: null,
            note: "untouched",
        }
        const dirty = new Set<"site_id" | "doi">(["site_id", "doi"])
        expect(buildDirtyPayload(values, dirty)).toEqual({
            site_id: 5,
            doi: null,
        })
    })

    it("maps nullable booleans to select option strings", () => {
        expect(boolToSelectValue(true)).toBe("true")
        expect(boolToSelectValue(false)).toBe("false")
        expect(boolToSelectValue(null)).toBeUndefined()
        expect(boolToSelectValue(undefined)).toBeUndefined()
    })

    it("extracts valid numeric IDs and matching records", () => {
        const rows = [
            { media_id: 1, name: "a" },
            { media_id: 2, name: "b" },
            { media_id: 3, name: "c" },
        ]
        expect(extractBatchTargets(["1", 3, "invalid", -1], rows, "media_id")).toEqual({
            ids: [1, 3],
            records: [
                { media_id: 1, name: "a" },
                { media_id: 3, name: "c" },
            ],
        })
    })
})
