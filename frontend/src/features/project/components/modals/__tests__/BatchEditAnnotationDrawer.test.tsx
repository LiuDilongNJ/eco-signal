import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { APP_OVERLAY_ROOT_ID } from "@/providers/StageOverlayContext"
import { annotationsApi } from "@/api/endpoints/annotations"
import { BatchEditAnnotationDrawer } from "../BatchEditAnnotationDrawer"

vi.mock("@/api/endpoints/annotations", () => ({
    annotationsApi: {
        batchUpdate: vi.fn(),
    },
}))

vi.mock("@/api/endpoints/taxons", () => ({
    taxonsApi: {
        getSoundClassifications: vi.fn().mockResolvedValue([]),
        getAnimalSoundTypes: vi.fn().mockResolvedValue([]),
        search: vi.fn().mockResolvedValue({ data: [], page_info: { total: 0, page: 1, page_size: 20, total_pages: 1 } }),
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

describe("BatchEditAnnotationDrawer", () => {
    beforeEach(() => {
        vi.clearAllMocks()
        addOverlayRoot()
    })

    it("hides audio-only and photo-only fields on mixed selection and submits dirty fields only", async () => {
        const onClose = vi.fn()
        const onSuccess = vi.fn()
        vi.mocked(annotationsApi.batchUpdate).mockResolvedValue({ updated_count: 2 })

        render(
            <MemoryRouter>
                <BatchEditAnnotationDrawer
                    open
                    projectId={12}
                    annotationIds={[101, 102]}
                    records={[
                        { annotation_id: 101, media_type: "audio", comments: "c1", uncertain: false },
                        { annotation_id: 102, media_type: "photo", comments: "c2", uncertain: "True" },
                    ]}
                    onClose={onClose}
                    onSuccess={onSuccess}
                />
            </MemoryRouter>,
        )

        expect(screen.getByText(/Selection includes both audio and photo annotations/)).toBeInTheDocument()
        expect(screen.queryByText("Sound Type")).not.toBeInTheDocument()
        expect(screen.queryByText("Object Type")).not.toBeInTheDocument()

        const commentsBox = screen.getByPlaceholderText("Multiple values (keep unchanged)")
        fireEvent.change(commentsBox, { target: { value: "Shared comment" } })

        fireEvent.click(screen.getByRole("button", { name: /Apply \(1\)/ }))

        await waitFor(() => {
            expect(annotationsApi.batchUpdate).toHaveBeenCalledWith(12, {
                annotation_ids: [101, 102],
                updates: { comments: "Shared comment" },
            })
        })
        expect(onSuccess).toHaveBeenCalledTimes(1)
        expect(onClose).toHaveBeenCalledTimes(1)
    })
})
