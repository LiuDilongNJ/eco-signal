import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { APP_OVERLAY_ROOT_ID } from "@/providers/StageOverlayContext"
import { mediaApi } from "@/api/endpoints/media"
import { BatchEditMediaDrawer } from "../BatchEditMediaDrawer"

vi.mock("@/api/endpoints/media", () => ({
    mediaApi: {
        batchUpdate: vi.fn(),
    },
}))

function addOverlayRoot() {
    let overlay = document.getElementById(APP_OVERLAY_ROOT_ID)
    if (!overlay) {
        overlay = document.createElement("div")
        overlay.id = APP_OVERLAY_ROOT_ID
        document.body.append(overlay)
    }
    return overlay
}

describe("BatchEditMediaDrawer", () => {
    beforeEach(() => {
        vi.clearAllMocks()
        addOverlayRoot()
    })

    it("hides audio-only fields for photos and sends only modified fields", async () => {
        const onClose = vi.fn()
        const onSuccess = vi.fn()
        vi.mocked(mediaApi.batchUpdate).mockResolvedValue({ updated_count: 2 })

        render(
            <MemoryRouter>
                <BatchEditMediaDrawer
                    open
                    mediaType="photo"
                    projectId={10}
                    mediaIds={[1, 2]}
                    records={[
                        { media_id: 1, media_type: "photo", is_metadata: false, note: "n1" },
                        { media_id: 2, media_type: "photo", is_metadata: false, note: "n2" },
                    ]}
                    onClose={onClose}
                    onSuccess={onSuccess}
                />
            </MemoryRouter>,
        )

        expect(screen.getByText("Batch Edit Photos (2)")).toBeInTheDocument()
        expect(screen.queryByText("Gain (dB)")).not.toBeInTheDocument()
        expect(screen.queryByText("Sample Rate (Hz)")).not.toBeInTheDocument()

        const applyBtn = screen.getByRole("button", { name: /Apply \(0\)/ })
        expect(applyBtn).toBeDisabled()

        const noteBox = screen.getByPlaceholderText("Multiple values (keep unchanged)")
        fireEvent.change(noteBox, { target: { value: "Updated photo note" } })

        const dirtyApplyBtn = screen.getByRole("button", { name: /Apply \(1\)/ })
        expect(dirtyApplyBtn).toBeEnabled()
        fireEvent.click(dirtyApplyBtn)

        await waitFor(() => {
            expect(mediaApi.batchUpdate).toHaveBeenCalledWith(10, {
                media_ids: [1, 2],
                updates: { note: "Updated photo note" },
            })
        })
        expect(onSuccess).toHaveBeenCalledTimes(1)
        expect(onClose).toHaveBeenCalledTimes(1)
    })

    it("shows technical audio fields only when all selected audio records are metadata", () => {
        const { rerender } = render(
            <MemoryRouter>
                <BatchEditMediaDrawer
                    open
                    mediaType="audio"
                    projectId={10}
                    mediaIds={[1, 2]}
                    records={[
                        { media_id: 1, media_type: "audio", is_metadata: true },
                        { media_id: 2, media_type: "audio", is_metadata: false },
                    ]}
                    onClose={vi.fn()}
                />
            </MemoryRouter>,
        )

        expect(screen.getByText("Gain (dB)")).toBeInTheDocument()
        expect(screen.queryByText("Metadata Audio Parameters")).not.toBeInTheDocument()

        rerender(
            <MemoryRouter>
                <BatchEditMediaDrawer
                    open
                    mediaType="audio"
                    projectId={10}
                    mediaIds={[1, 3]}
                    records={[
                        { media_id: 1, media_type: "audio", is_metadata: true },
                        { media_id: 3, media_type: "audio", is_metadata: true },
                    ]}
                    onClose={vi.fn()}
                />
            </MemoryRouter>,
        )
        expect(screen.getByText("Metadata Audio Parameters")).toBeInTheDocument()
    })

    it("shows required asterisks, flags cleared required gain inline, and recovers on Reset", () => {
        render(
            <MemoryRouter>
                <BatchEditMediaDrawer
                    open
                    mediaType="audio"
                    projectId={10}
                    mediaIds={[1, 2]}
                    records={[
                        { media_id: 1, media_type: "audio", is_metadata: false, recording_gain_db: 12 },
                        { media_id: 2, media_type: "audio", is_metadata: false, recording_gain_db: 12 },
                    ]}
                    onClose={vi.fn()}
                />
            </MemoryRouter>,
        )

        const requiredStars = document.querySelectorAll(".form-drawer-required-suffix")
        expect(requiredStars.length).toBeGreaterThanOrEqual(2)

        const gainInput = screen.getByDisplayValue("12")
        fireEvent.change(gainInput, { target: { value: "" } })

        expect(screen.getByText("Gain (dB) is required; click Reset to keep unchanged")).toBeInTheDocument()
        expect(screen.getByRole("button", { name: /Apply \(1\)/ })).toBeDisabled()

        fireEvent.click(screen.getByRole("button", { name: /Reset/ }))
        expect(screen.queryByText("Gain (dB) is required; click Reset to keep unchanged")).not.toBeInTheDocument()
    })
})
