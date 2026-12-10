import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { APP_OVERLAY_ROOT_ID } from "@/providers/StageOverlayContext"
import { reviewsApi } from "@/api/endpoints/reviews"
import { BatchEditReviewDrawer } from "../BatchEditReviewDrawer"

vi.mock("@/api/endpoints/reviews", () => ({
    reviewsApi: {
        batchUpdate: vi.fn(),
    },
}))

vi.mock("@/api/endpoints/taxons", () => ({
    taxonsApi: {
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

describe("BatchEditReviewDrawer", () => {
    beforeEach(() => {
        vi.clearAllMocks()
        addOverlayRoot()
    })

    it("clears taxon when switching status from Corrected to Accepted and submits composite items", async () => {
        const onClose = vi.fn()
        const onSuccess = vi.fn()
        vi.mocked(reviewsApi.batchUpdate).mockResolvedValue({ updated_count: 2 })

        render(
            <MemoryRouter>
                <BatchEditReviewDrawer
                    open
                    projectId={15}
                    records={[
                        { annotation_id: 1, reviewer_id: 8, annotation_review_status_id: 2, status_name: "Corrected", taxon_id: 42, taxon_name: "Turdus", note: "n" },
                        { annotation_id: 2, reviewer_id: 8, annotation_review_status_id: 2, status_name: "Corrected", taxon_id: 42, taxon_name: "Turdus", note: "n" },
                    ]}
                    onClose={onClose}
                    onSuccess={onSuccess}
                />
            </MemoryRouter>,
        )

        const statusCombobox = screen.getAllByRole("combobox")[0]!
        fireEvent.mouseDown(statusCombobox)
        const acceptedOption = await screen.findByText("Accepted")
        fireEvent.click(acceptedOption)

        fireEvent.click(screen.getByRole("button", { name: /Apply \(2\)/ }))

        await waitFor(() => {
            expect(reviewsApi.batchUpdate).toHaveBeenCalledWith(15, {
                items: [
                    { annotation_id: 1, reviewer_id: 8 },
                    { annotation_id: 2, reviewer_id: 8 },
                ],
                updates: {
                    annotation_review_status_id: 1,
                    taxon_id: null,
                },
            })
        })
        expect(onSuccess).toHaveBeenCalledTimes(1)
        expect(onClose).toHaveBeenCalledTimes(1)
    })
})
