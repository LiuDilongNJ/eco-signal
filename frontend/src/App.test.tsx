import { act, render, screen } from "@testing-library/react"
import type { ReactNode } from "react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import App from "./App"

vi.mock("@/providers/AppProviders", () => ({
    AppProviders: ({ children }: { children: ReactNode }) => <>{children}</>,
}))
vi.mock("@/router", () => ({
    AppRouter: () => <div data-testid="app-router" />,
}))
vi.mock("@/components/storage/StorageMonitor", () => ({
    StorageWarningBanner: () => <div role="alert" className="storage-warning">Storage space is running low</div>,
}))
vi.mock("@/components/auth/AuthLoginHost", () => ({ AuthLoginHost: () => null }))
vi.mock("@/components/auth/AuthSessionWatcher", () => ({ AuthSessionWatcher: () => null }))
vi.mock("@/components/auth/PermissionDeniedWatcher", () => ({ PermissionDeniedWatcher: () => null }))
vi.mock("@/components/cookie/CookieConsentBanner", () => ({ CookieConsentBanner: () => null }))

describe("App storage banner layout", () => {
    const originalResizeObserver = globalThis.ResizeObserver
    const originalInnerWidth = window.innerWidth
    const originalInnerHeight = window.innerHeight
    let observerCallback: ResizeObserverCallback | null = null

    beforeEach(() => {
        observerCallback = null
        class MockResizeObserver implements ResizeObserver {
            constructor(callback: ResizeObserverCallback) {
                observerCallback = callback
            }
            observe() {}
            unobserve() {}
            disconnect() {}
        }
        vi.stubGlobal("ResizeObserver", MockResizeObserver)
    })

    afterEach(() => {
        vi.stubGlobal("ResizeObserver", originalResizeObserver)
        Object.defineProperty(window, "innerWidth", { configurable: true, value: originalInnerWidth })
        Object.defineProperty(window, "innerHeight", { configurable: true, value: originalInnerHeight })
        vi.restoreAllMocks()
    })

    function setViewport(width: number, height: number) {
        Object.defineProperty(window, "innerWidth", { configurable: true, value: width })
        Object.defineProperty(window, "innerHeight", { configurable: true, value: height })
    }

    it("renders StorageWarningBanner outside the zoomed viewport container", () => {
        setViewport(1440, 900)
        const { container } = render(<App />)

        const banner = screen.getByRole("alert")
        const bannerHost = container.querySelector(".app-storage-banner-host")
        const zoomedViewport = container.querySelector(".app-fixed-viewport")
        const router = screen.getByTestId("app-router")

        expect(bannerHost).toContainElement(banner)
        expect(zoomedViewport).not.toContainElement(banner)
        expect(zoomedViewport).toContainElement(router)
    })

    it("subtracts unzoomed banner height from scaled stage height and design height", () => {
        setViewport(1440, 900)
        const { container } = render(<App />)

        const bannerHost = container.querySelector(".app-storage-banner-host") as HTMLDivElement
        let mockHeight = 36
        vi.spyOn(bannerHost, "getBoundingClientRect").mockImplementation(() => ({
            x: 0,
            y: 0,
            top: 0,
            left: 0,
            right: 1440,
            bottom: mockHeight,
            width: 1440,
            height: mockHeight,
            toJSON: () => ({}),
        }))

        act(() => {
            observerCallback?.([], {} as ResizeObserver)
        })

        const root = document.documentElement
        const stageSlot = container.querySelector(".app-fixed-stage-slot") as HTMLDivElement
        expect(root.style.getPropertyValue("--app-viewport-height")).toBe("900px")
        expect(root.style.getPropertyValue("--app-stage-height")).toBe("864px")
        expect(root.style.getPropertyValue("--app-design-height")).toBe("1140px")
        expect(stageSlot.style.height).toBe("864px")

        // When banner hides, stage height restores to full viewport height
        mockHeight = 0
        act(() => {
            observerCallback?.([], {} as ResizeObserver)
        })

        expect(root.style.getPropertyValue("--app-stage-height")).toBe("900px")
        expect(root.style.getPropertyValue("--app-design-height")).toBe("1187.5px")
        expect(stageSlot.style.height).toBe("900px")
    })

    it("keeps unscaled stage height equal to viewport height minus banner height", () => {
        setViewport(1920, 1080)
        const { container } = render(<App />)

        const bannerHost = container.querySelector(".app-storage-banner-host") as HTMLDivElement
        vi.spyOn(bannerHost, "getBoundingClientRect").mockReturnValue({
            x: 0,
            y: 0,
            top: 0,
            left: 0,
            right: 1920,
            bottom: 36,
            width: 1920,
            height: 36,
            toJSON: () => ({}),
        })

        act(() => {
            observerCallback?.([], {} as ResizeObserver)
        })

        const root = document.documentElement
        expect(root.style.getPropertyValue("--app-stage-scale")).toBe("1")
        expect(root.style.getPropertyValue("--app-stage-height")).toBe("1044px")
        expect(root.style.getPropertyValue("--app-design-height")).toBe("1044px")
        expect(root.style.getPropertyValue("--app-viewport-height")).toBe("1080px")
    })
})
