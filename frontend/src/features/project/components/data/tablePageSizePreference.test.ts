import { beforeEach, describe, expect, it } from "vitest"
import {
    TABLE_PAGE_SIZE_STORAGE_KEY,
    readTablePageSize,
    writeTablePageSize,
} from "./tablePageSizePreference"

describe("tablePageSizePreference", () => {
    beforeEach(() => {
        window.sessionStorage.clear()
    })

    it("uses the fallback when nothing has been chosen", () => {
        expect(readTablePageSize(10)).toBe(10)
    })

    it("remembers a chosen page size for the next table", () => {
        writeTablePageSize(50)
        expect(readTablePageSize(10)).toBe(50)
    })

    it("ignores a stored value that is not a page-size option", () => {
        window.sessionStorage.setItem(TABLE_PAGE_SIZE_STORAGE_KEY, "7")
        expect(readTablePageSize(10)).toBe(10)
    })
})