import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { mediaApi } from "@/api/endpoints/media"
import { message } from "@/components/ui"
import { ConfirmDialog } from "../../modals/ConfirmDialog"
import { useMediaDeletionConfirmation } from "./useMediaDeletionConfirmation"

vi.mock("@/api/endpoints/media", () => ({
    mediaApi: { getDeletionPreview: vi.fn(), deleteMedia: vi.fn() },
}))

const refresh = vi.fn()
const preview = {
    media_count: 3, annotation_count: 4, review_count: 2, task_count: 3, shared_media_count: 1,
}

function Example({ projectId = 101, collectionId = 5, type = "audio" }: {
    projectId?: number
    collectionId?: number
    type?: "audio" | "photo"
}) {
    const deletion = useMediaDeletionConfirmation(projectId, collectionId, type, refresh)
    const keys = type === "photo" ? [1] : [1, 2, 2, 3]
    return <>
        <div id="app-overlay-root" />
        <button disabled={deletion.pending} onClick={() => deletion.requestDeletion(keys)}>Preview deletion</button>
        <ConfirmDialog {...deletion.dialog} />
    </>
}

describe("media deletion confirmation", () => {
    beforeEach(() => {
        vi.resetAllMocks()
    })

    it("warns about associated and shared records before deleting, then reports partial completion", async () => {
        vi.mocked(mediaApi.getDeletionPreview).mockResolvedValue(preview)
        vi.mocked(mediaApi.deleteMedia).mockResolvedValueOnce().mockRejectedValueOnce(new Error("Access denied"))
        const reportError = vi.spyOn(message, "error").mockImplementation(() => (() => undefined) as never)
        try {
            render(<Example />)
            fireEvent.click(screen.getByRole("button", { name: "Preview deletion" }))
            const dialog = await screen.findByRole("dialog", { name: "Delete Recordings" })
            expect(within(dialog).getByText(/4 associated annotations, 2 associated reviews and 3 associated tasks/)).toBeInTheDocument()
            expect(within(dialog).getByText(/1 shared recording will be removed from all linked projects/)).toBeInTheDocument()
            expect(mediaApi.getDeletionPreview).toHaveBeenCalledWith([1, 2, 3], 101, expect.any(AbortSignal))
            expect(mediaApi.deleteMedia).not.toHaveBeenCalled()

            fireEvent.click(within(dialog).getByRole("button", { name: "Delete" }))
            await waitFor(() => expect(refresh).toHaveBeenCalledOnce())
            expect(vi.mocked(mediaApi.deleteMedia).mock.calls).toEqual([[1, 101], [2, 101]])
            expect(reportError).toHaveBeenCalledWith("Deleted 1 of 3. Access denied")
        } finally {
            reportError.mockRestore()
        }
    })

    it("discards an in-flight preview when changing collections and allows another preview", async () => {
        let resolve!: (result: typeof preview) => void
        vi.mocked(mediaApi.getDeletionPreview)
            .mockReturnValueOnce(new Promise((done) => { resolve = done }))
            .mockResolvedValueOnce({
                media_count: 1, annotation_count: 0, review_count: 0, task_count: 0, shared_media_count: 0,
            })
        const page = render(<Example />)
        const button = screen.getByRole("button", { name: "Preview deletion" })
        fireEvent.click(button)
        const signal = vi.mocked(mediaApi.getDeletionPreview).mock.calls[0]?.[2]
        page.rerender(<Example collectionId={6} type="photo" />)
        expect(signal?.aborted).toBe(true)
        await act(async () => resolve(preview))
        expect(screen.queryByRole("dialog")).not.toBeInTheDocument()

        fireEvent.click(button)
        const dialog = await screen.findByRole("dialog", { name: "Delete Photo" })
        expect(within(dialog).getByText(/Are you sure you want to delete 1 photo/)).toBeInTheDocument()
        fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }))
        expect(mediaApi.deleteMedia).not.toHaveBeenCalled()
    })
})
