import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest"

import { UserPreferencesTab } from "./UserPreferencesTab"

const { getPreference, patchPreference } = vi.hoisted(() => ({
    getPreference: vi.fn(),
    patchPreference: vi.fn(),
}))

vi.mock("../../../../api/endpoints/users", () => ({
    userPreferenceApi: {
        get: getPreference,
        patch: patchPreference,
    },
}))

beforeAll(() => {
    const getComputedStyle = window.getComputedStyle.bind(window)
    vi.spyOn(window, "getComputedStyle").mockImplementation((element) => getComputedStyle(element))
    Object.defineProperty(window, "matchMedia", {
        writable: true,
        value: vi.fn().mockImplementation(() => ({
            matches: false,
            addEventListener: vi.fn(),
            removeEventListener: vi.fn(),
        })),
    })
})

beforeEach(() => {
    getPreference.mockReset()
    patchPreference.mockReset()
    patchPreference.mockResolvedValue({ data: null })
})

describe("UserPreferencesTab", () => {
    it("defaults timezone to Europe/Paris when backend preference omits timezone", async () => {
        getPreference.mockResolvedValue({})

        render(<UserPreferencesTab />)

        await waitFor(() => {
            expect(getPreference).toHaveBeenCalledTimes(1)
            expect(screen.getByText("Europe/Paris")).toBeInTheDocument()
        })

        fireEvent.click(screen.getByRole("button", { name: "Save" }))

        await waitFor(() => {
            expect(patchPreference).toHaveBeenCalledWith(
                expect.objectContaining({ timezone: "Europe/Paris" }),
            )
        })
    })

    it("displays and preserves Europe/Paris when loaded from backend preferences", async () => {
        getPreference.mockResolvedValue({
            fft: 1024,
            theme: "light",
            language: "en",
            timezone: "Europe/Paris",
        })

        render(<UserPreferencesTab />)

        await waitFor(() => {
            expect(screen.getByText("Europe/Paris")).toBeInTheDocument()
        })

        fireEvent.click(screen.getByRole("button", { name: "Save" }))

        await waitFor(() => {
            expect(patchPreference).toHaveBeenCalledWith(
                expect.objectContaining({
                    fft: 1024,
                    language: "en",
                    timezone: "Europe/Paris",
                }),
            )
        })
    })
})
