import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { APP_OVERLAY_ROOT_ID } from "@/providers/StageOverlayContext"
import { BatchEditSettingsDrawer } from "../BatchEditSettingsDrawer"

function ensureOverlayRoot() {
    let overlay = document.getElementById(APP_OVERLAY_ROOT_ID)
    if (!overlay) {
        overlay = document.createElement("div")
        overlay.id = APP_OVERLAY_ROOT_ID
        document.body.append(overlay)
    }
    return overlay
}

describe("BatchEditSettingsDrawer", () => {
    beforeEach(() => {
        vi.clearAllMocks()
        ensureOverlayRoot()
    })

    it("submits only modified fields and validates required text fields inline", async () => {
        const onSubmit = vi.fn().mockResolvedValue(2)
        const onSuccess = vi.fn()
        const onClose = vi.fn()

        render(
            <MemoryRouter>
                <BatchEditSettingsDrawer
                    open
                    title="Batch Edit Sounds (2)"
                    banner="Only modified fields are sent."
                    successLabel="sound classification(s)"
                    fields={[
                        {
                            key: "soundscape_component",
                            label: "Soundscape Component",
                            kind: "text",
                            required: true,
                            maxLength: 200,
                        },
                        {
                            key: "brand",
                            label: "Brand",
                            kind: "text",
                            maxLength: 100,
                        },
                    ]}
                    records={[
                        { id: 1, soundscape_component: "biophony", brand: "Sony" },
                        { id: 2, soundscape_component: "biophony", brand: "Nikon" },
                    ]}
                    onSubmit={onSubmit}
                    onSuccess={onSuccess}
                    onClose={onClose}
                />
            </MemoryRouter>,
        )

        expect(document.querySelectorAll(".form-drawer-required-suffix")).toHaveLength(1)
        const compInput = screen.getByDisplayValue("biophony")
        fireEvent.change(compInput, { target: { value: "" } })

        expect(
            screen.getByText("Soundscape Component is required; click Reset to keep unchanged"),
        ).toBeInTheDocument()
        expect(screen.getByRole("button", { name: /Apply \(1\)/ })).toBeDisabled()

        fireEvent.change(compInput, { target: { value: "  geophony  " } })
        const applyBtn = screen.getByRole("button", { name: /Apply \(1\)/ })
        expect(applyBtn).toBeEnabled()
        fireEvent.click(applyBtn)

        await waitFor(() => {
            expect(onSubmit).toHaveBeenCalledWith({ soundscape_component: "geophony" })
        })
        expect(onSuccess).toHaveBeenCalledTimes(1)
        expect(onClose).toHaveBeenCalledTimes(1)
    })

    it("preserves user-edited dirty values when parent re-renders with fresh fields or records references", () => {
        const onSubmit = vi.fn().mockResolvedValue(2)
        const { rerender } = render(
            <MemoryRouter>
                <BatchEditSettingsDrawer
                    open
                    title="Batch Edit Lenses (2)"
                    banner="Only modified fields are sent."
                    successLabel="lens(es)"
                    fields={[{ key: "brand", label: "Brand", kind: "text", maxLength: 100 }]}
                    records={[
                        { id: 1, brand: "Nikon" },
                        { id: 2, brand: "Nikon" },
                    ]}
                    onSubmit={onSubmit}
                    onClose={vi.fn()}
                />
            </MemoryRouter>,
        )

        const brandInput = screen.getByDisplayValue("Nikon")
        fireEvent.change(brandInput, { target: { value: "Canon" } })
        expect(screen.getByRole("button", { name: /Apply \(1\)/ })).toBeEnabled()

        rerender(
            <MemoryRouter>
                <BatchEditSettingsDrawer
                    open
                    title="Batch Edit Lenses (2)"
                    banner="Only modified fields are sent."
                    successLabel="lens(es)"
                    fields={[{ key: "brand", label: "Brand", kind: "text", maxLength: 100 }]}
                    records={[
                        { id: 1, brand: "Nikon" },
                        { id: 2, brand: "Nikon" },
                    ]}
                    onSubmit={onSubmit}
                    onClose={vi.fn()}
                />
            </MemoryRouter>,
        )

        expect(screen.getByDisplayValue("Canon")).toBeInTheDocument()
        expect(screen.getByRole("button", { name: /Apply \(1\)/ })).toBeEnabled()
    })
})
