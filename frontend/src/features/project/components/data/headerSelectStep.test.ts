import { describe, expect, it, vi } from "vitest"
import { collectAllPages, nextHeaderSelectStep } from "./headerSelectStep"

describe("nextHeaderSelectStep", () => {
    it("selects the current page before loading the rest", () => {
        expect(nextHeaderSelectStep({
            visibleKeys: ["1", "2"],
            selectedKeys: new Set(["1"]),
            totalCount: 5,
            canLoadAll: true,
        })).toBe("page")
    })

    it("loads every matching row once the page is selected and more rows exist", () => {
        expect(nextHeaderSelectStep({
            visibleKeys: ["1", "2"],
            selectedKeys: new Set(["1", "2"]),
            totalCount: 5,
            canLoadAll: true,
        })).toBe("all")
    })

    it("clears once every matching row is selected", () => {
        expect(nextHeaderSelectStep({
            visibleKeys: ["1", "2"],
            selectedKeys: new Set(["1", "2", "3", "4", "5"]),
            totalCount: 5,
            canLoadAll: true,
        })).toBe("clear")
    })

    it("clears after the page when the table cannot load the remaining rows", () => {
        expect(nextHeaderSelectStep({
            visibleKeys: ["1"],
            selectedKeys: new Set(["1"]),
            totalCount: 4,
            canLoadAll: false,
        })).toBe("clear")
    })
})

describe("collectAllPages", () => {
    it("walks pages with the table page size and stops at the reported total", async () => {
        const fetchPage = vi.fn(async (page: number, pageSize: number) => {
            expect(pageSize).toBe(2)
            const all = [{ id: 1 }, { id: 2 }, { id: 3 }]
            const start = (page - 1) * pageSize
            return { rows: all.slice(start, start + pageSize), total: all.length }
        })

        await expect(collectAllPages(2, fetchPage)).resolves.toEqual([{ id: 1 }, { id: 2 }, { id: 3 }])
        expect(fetchPage).toHaveBeenCalledTimes(2)
    })
})
