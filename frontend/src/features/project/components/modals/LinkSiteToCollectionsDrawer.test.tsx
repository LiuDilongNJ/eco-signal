import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { sitesApi } from "@/api/endpoints/sites"
import { APP_OVERLAY_ROOT_ID } from "@/providers/StageOverlayContext"
import { LinkSiteToCollectionsDrawer } from "./LinkSiteToCollectionsDrawer"

vi.mock("@/api/endpoints/sites", () => ({
    sitesApi: {
        getLinkOptions: vi.fn(),
        updateSiteCollections: vi.fn(),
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

function linkOptions(siteId: number) {
    return {
        code: 0,
        message: "ok",
        data: {
            selected_collection_ids: siteId === 1 ? [10, 11] : [10],
            selected_project_ids: [7],
            current_project: {
                project_id: 7,
                project_name: "Wetlands",
                collections: [
                    { collection_id: 10, name: "Wetland" },
                    { collection_id: 11, name: "Forest" },
                    { collection_id: 12, name: "Desert" },
                ],
            },
        },
    }
}

describe("LinkSiteToCollectionsDrawer", () => {
    beforeEach(() => {
        vi.clearAllMocks()
        addOverlayRoot()
        vi.mocked(sitesApi.getLinkOptions).mockImplementation(async (siteId: number) => linkOptions(siteId))
        vi.mocked(sitesApi.updateSiteCollections).mockResolvedValue({ code: 0, message: "ok", data: null })
    })

    it("shows a bracketed check for a partially linked collection and ignores it on save", async () => {
        render(
            <MemoryRouter>
                <LinkSiteToCollectionsDrawer
                    open
                    siteIds={[1, 2]}
                    projectId={7}
                    onClose={vi.fn()}
                    onSuccess={vi.fn()}
                />
            </MemoryRouter>,
        )

        expect(await screen.findByRole("checkbox", { name: "Forest. Some selected sites are linked" })).toHaveTextContent("(✓)")
        expect(screen.getByRole("checkbox", { name: "Wetland" })).toBeChecked()
        expect(screen.getByRole("checkbox", { name: "Desert" })).not.toBeChecked()

        fireEvent.click(screen.getByRole("button", { name: "Save" }))

        await waitFor(() => {
            expect(sitesApi.updateSiteCollections).toHaveBeenCalledTimes(2)
        })
        expect(sitesApi.updateSiteCollections).toHaveBeenCalledWith([1], 7, {
            collection_ids: [10, 11],
            project_ids: [7],
        })
        expect(sitesApi.updateSiteCollections).toHaveBeenCalledWith([2], 7, {
            collection_ids: [10],
            project_ids: [7],
        })
    })

    it("links every selected site after the partial mark is clicked", async () => {
        render(
            <MemoryRouter>
                <LinkSiteToCollectionsDrawer
                    open
                    siteIds={[1, 2]}
                    projectId={7}
                    onClose={vi.fn()}
                    onSuccess={vi.fn()}
                />
            </MemoryRouter>,
        )

        fireEvent.click(await screen.findByRole("checkbox", { name: "Forest. Some selected sites are linked" }))
        fireEvent.click(screen.getByRole("button", { name: "Save" }))

        await waitFor(() => {
            expect(sitesApi.updateSiteCollections).toHaveBeenCalledWith([1, 2], 7, {
                collection_ids: [10, 11],
                project_ids: [7],
            })
        })
    })
})