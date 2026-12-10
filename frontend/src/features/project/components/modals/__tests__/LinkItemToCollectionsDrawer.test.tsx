import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { mediaApi } from "@/api/endpoints/media"
import { APP_OVERLAY_ROOT_ID } from "@/providers/StageOverlayContext"
import { LinkItemToCollectionsDrawer } from "../LinkItemToCollectionsDrawer"

vi.mock("@/api/endpoints/media", () => ({
    mediaApi: {
        getBatchCollectionLinkOptions: vi.fn(),
        patchMediaCollectionLinks: vi.fn(),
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

describe("LinkItemToCollectionsDrawer", () => {
    beforeEach(() => {
        vi.clearAllMocks()
        addOverlayRoot()
        vi.mocked(mediaApi.patchMediaCollectionLinks).mockResolvedValue({
            code: 0,
            message: "ok",
            data: { updated_count: 2 },
        })
    })

    it("pre-selects shared collections, shows partial links in brackets, and only patches added collections", async () => {
        vi.mocked(mediaApi.getBatchCollectionLinkOptions).mockResolvedValue({
            code: 0,
            message: "ok",
            data: {
                total_count: 2,
                selected_collection_ids: [10],
                partial_collection_ids: [11],
                current_project: {
                    project_id: 7,
                    project_name: "Wetlands",
                    collections: [
                        { collection_id: 10, name: "Wetland", selected: true, partial: false },
                        { collection_id: 11, name: "Forest", selected: false, partial: true },
                        { collection_id: 12, name: "Desert", selected: false, partial: false },
                    ],
                },
            },
        })

        render(
            <MemoryRouter>
                <LinkItemToCollectionsDrawer
                    open
                    mediaId={101}
                    mediaIds={[101, 102]}
                    projectId={7}
                    onClose={vi.fn()}
                    onSuccess={vi.fn()}
                />
            </MemoryRouter>,
        )

        expect(
            await screen.findByRole("checkbox", { name: "Forest. Some selected items are linked" }),
        ).toHaveTextContent("(✓)")
        expect(screen.getByRole("checkbox", { name: "Wetland" })).toBeChecked()
        expect(screen.getByRole("checkbox", { name: "Desert" })).not.toBeChecked()

        fireEvent.click(screen.getByRole("checkbox", { name: "Desert" }))
        fireEvent.click(screen.getByRole("button", { name: "Save" }))

        await waitFor(() => {
            expect(mediaApi.patchMediaCollectionLinks).toHaveBeenCalledWith([101, 102], 7, {
                add_collection_ids: [12],
                remove_collection_ids: [],
            })
        })
    })

    it("cycles partial links through assign all and remove all across all selected media", async () => {
        vi.mocked(mediaApi.getBatchCollectionLinkOptions).mockResolvedValue({
            code: 0,
            message: "ok",
            data: {
                total_count: 2,
                selected_collection_ids: [10],
                partial_collection_ids: [11],
                current_project: {
                    project_id: 7,
                    project_name: "Wetlands",
                    collections: [
                        { collection_id: 10, name: "Wetland", selected: true, partial: false },
                        { collection_id: 11, name: "Forest", selected: false, partial: true },
                    ],
                },
            },
        })

        render(
            <MemoryRouter>
                <LinkItemToCollectionsDrawer
                    open
                    mediaId={101}
                    mediaIds={[101, 102]}
                    projectId={7}
                    onClose={vi.fn()}
                    onSuccess={vi.fn()}
                />
            </MemoryRouter>,
        )

        const partialControl = await screen.findByRole("checkbox", {
            name: "Forest. Some selected items are linked",
        })
        // First click: partial -> all; second click: all -> none
        fireEvent.click(partialControl)
        const forestCheckbox = screen.getByRole("checkbox", { name: "Forest" })
        expect(forestCheckbox).toBeChecked()
        fireEvent.click(forestCheckbox)
        expect(forestCheckbox).not.toBeChecked()

        fireEvent.click(screen.getByRole("button", { name: "Save" }))

        await waitFor(() => {
            expect(mediaApi.patchMediaCollectionLinks).toHaveBeenCalledWith([101, 102], 7, {
                add_collection_ids: [],
                remove_collection_ids: [11],
            })
        })
    })

    it("closes without calling API when saved with no modifications", async () => {
        const onClose = vi.fn()
        vi.mocked(mediaApi.getBatchCollectionLinkOptions).mockResolvedValue({
            code: 0,
            message: "ok",
            data: {
                total_count: 1,
                selected_collection_ids: [10],
                partial_collection_ids: [],
                current_project: {
                    project_id: 7,
                    project_name: "Wetlands",
                    collections: [{ collection_id: 10, name: "Wetland", selected: true, partial: false }],
                },
            },
        })

        render(
            <MemoryRouter>
                <LinkItemToCollectionsDrawer
                    open
                    mediaId={101}
                    mediaIds={[101]}
                    projectId={7}
                    onClose={onClose}
                    onSuccess={vi.fn()}
                />
            </MemoryRouter>,
        )

        await screen.findByRole("checkbox", { name: "Wetland" })
        fireEvent.click(screen.getByRole("button", { name: "Save" }))

        await waitFor(() => {
            expect(onClose).toHaveBeenCalledTimes(1)
        })
        expect(mediaApi.patchMediaCollectionLinks).not.toHaveBeenCalled()
    })
})
