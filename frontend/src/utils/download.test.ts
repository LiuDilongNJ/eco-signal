import { describe, expect, it, vi } from "vitest"

import { downloadFileFromUrl } from "./download"

describe("downloadFileFromUrl", () => {
    it("creates a hidden anchor with noreferrer and triggers native browser download", () => {
        const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {})
        const appendSpy = vi.spyOn(document.body, "appendChild")

        downloadFileFromUrl(
            "/api/v1/collection-bundle-exports/export-1/file?ticket=abc",
            "bundle.zip"
        )

        expect(appendSpy).toHaveBeenCalledTimes(1)
        const anchor = appendSpy.mock.calls[0]?.[0] as HTMLAnchorElement
        expect(anchor.tagName).toBe("A")
        expect(anchor.getAttribute("href")).toBe(
            "/api/v1/collection-bundle-exports/export-1/file?ticket=abc"
        )
        expect(anchor.download).toBe("bundle.zip")
        expect(anchor.rel).toBe("noopener noreferrer")
        expect(clickSpy).toHaveBeenCalledTimes(1)
        expect(document.body.contains(anchor)).toBe(false)

        clickSpy.mockRestore()
        appendSpy.mockRestore()
    })
})
