import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { reviewsApi } from "@/api/endpoints/reviews"
import { APP_OVERLAY_ROOT_ID } from "@/providers/StageOverlayContext"
import { ReviewsPage } from "../../data/pages/ReviewsPage"

vi.mock("@/api/endpoints/reviews", () => ({
    reviewsApi: { getReviewerOptions: vi.fn(), update: vi.fn(), batchUpdate: vi.fn() },
}))

vi.mock("@/hooks/usePermissions", () => ({ usePermissions: () => ({ can: () => true }) }))
vi.mock("../../../stores/useProjectStore", () => ({
    useProjectStore: (selector: (state: object) => unknown) => selector({ currentProjectId: "15" }),
}))

vi.mock("../../data/DataPageLayout", () => ({
    DataPageLayout: ({ onEditCustom }: { onEditCustom: (keys: string[], rows: object[]) => void }) => {
        const a = {
            id: "1-8", annotation_id: 1, reviewer_id: 8, reviewer_name: "Alice",
            annotation_review_status_id: 1, status_name: "Accepted", note: "OK",
            capabilities: { edit: true, reassign: true },
        }
        const b = { ...a, id: "2-9", annotation_id: 2, reviewer_id: 9, reviewer_name: "Ben" }
        const own = { ...a, capabilities: { edit: true, reassign: false } }
        return (
            <>
                <button onClick={() => onEditCustom([a.id], [a])}>Single</button>
                <button onClick={() => onEditCustom([a.id, b.id], [a, b])}>Batch</button>
                <button onClick={() => onEditCustom([a.id], [own])}>Own</button>
                <button onClick={() => onEditCustom([a.id, b.id], [own, b])}>Restricted</button>
            </>
        )
    },
}))

async function changeReviewer() {
    const select = screen.getByRole("combobox", { name: "Reviewer" })
    fireEvent.mouseDown(select)
    fireEvent.change(select, { target: { value: "Car" } })
    fireEvent.click(await screen.findByText("Carol"))
}

describe("Review reassignment", () => {
    beforeEach(() => {
        vi.clearAllMocks()
        if (!document.getElementById(APP_OVERLAY_ROOT_ID)) {
            const overlay = document.createElement("div")
            overlay.id = APP_OVERLAY_ROOT_ID
            document.body.append(overlay)
        }
        vi.mocked(reviewsApi.getReviewerOptions).mockResolvedValue([{ user_id: 10, name: "Carol" }])
        vi.mocked(reviewsApi.batchUpdate).mockResolvedValue({ updated_count: 2 })
        vi.mocked(reviewsApi.update).mockResolvedValue(null)
        render(<MemoryRouter><ReviewsPage /></MemoryRouter>)
    })

    it("shows the original name and uses the original key when changing only the reviewer", async () => {
        fireEvent.click(screen.getByText("Single"))
        expect(await screen.findByText("Alice")).toBeInTheDocument()
        await changeReviewer()
        fireEvent.click(screen.getByRole("button", { name: "Save" }))
        await waitFor(() => expect(reviewsApi.update).toHaveBeenCalledWith(1, 8, 15, { reviewer_id: 10 }))
        expect(reviewsApi.getReviewerOptions).toHaveBeenCalledWith(15, "1")
    })

    it("keeps mixed reviewer keys and submits only the selected replacement", async () => {
        fireEvent.click(screen.getByText("Batch"))
        expect(await screen.findByText("Multiple values (keep unchanged)")).toBeInTheDocument()
        await changeReviewer()
        fireEvent.click(screen.getByRole("button", { name: /Apply \(1\)/ }))
        await waitFor(() => expect(reviewsApi.batchUpdate).toHaveBeenCalledWith(15, {
            items: [{ annotation_id: 1, reviewer_id: 8 }, { annotation_id: 2, reviewer_id: 9 }],
            updates: { reviewer_id: 10 },
        }))
        expect(reviewsApi.getReviewerOptions).toHaveBeenCalledWith(15, "1,2")
    })

    it("omits the reviewer after resetting the selection", async () => {
        fireEvent.click(screen.getByText("Batch"))
        await changeReviewer()
        fireEvent.click(screen.getByTitle('Revert "Reviewer" to unchanged'))
        fireEvent.change(screen.getByDisplayValue("OK"), { target: { value: "Updated" } })
        fireEvent.click(screen.getByRole("button", { name: /Apply \(1\)/ }))
        await waitFor(() => expect(reviewsApi.batchUpdate).toHaveBeenCalledWith(
            15, expect.objectContaining({ updates: { note: "Updated" } }),
        ))
    })

    it.each([["Own", "Alice"], ["Restricted", "Multiple values (keep unchanged)"]])(
        "displays the reviewer read-only for %s without fetching options",
        async (button, value) => {
            fireEvent.click(screen.getByText(button))
            expect(await screen.findByDisplayValue(value)).toHaveAttribute("readonly")
            expect(screen.queryByRole("combobox", { name: "Reviewer" })).toBeNull()
            expect(reviewsApi.getReviewerOptions).not.toHaveBeenCalled()
        },
    )
})
