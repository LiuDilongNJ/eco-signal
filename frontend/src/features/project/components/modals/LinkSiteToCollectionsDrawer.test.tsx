import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { sitesApi } from "@/api/endpoints/sites"
import { APP_OVERLAY_ROOT_ID } from "@/providers/StageOverlayContext"
import { LinkSiteToCollectionsDrawer } from "./LinkSiteToCollectionsDrawer"

vi.mock("@/api/endpoints/sites", () => ({
    sitesApi: {
        getBatchLinkOptions: vi.fn(),
        patchSiteCollections: vi.fn(),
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

function batchLinkOptions() {
    return {
        code: 0,
        message: "ok",
        data: {
            total_count: 2,
            selected_collection_ids: [10],
            partial_collection_ids: [11],
            selected_project_ids: [7],
            partial_project_ids: [],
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
    }
}

describe("LinkSiteToCollectionsDrawer", () => {
    beforeEach(() => {
        vi.clearAllMocks()
        addOverlayRoot()
        vi.mocked(sitesApi.getBatchLinkOptions).mockResolvedValue(batchLinkOptions())
        vi.mocked(sitesApi.patchSiteCollections).mockResolvedValue({
            code: 0,
            message: "ok",
            data: { updated_count: 2 },
        })
    })

    it("shows a bracketed check for a partially linked collection and sends no PATCH when saved unchanged", async () => {
        const onClose = vi.fn()
        render(
            <MemoryRouter>
                <LinkSiteToCollectionsDrawer
                    open
                    siteIds={[1, 2]}
                    projectId={7}
                    onClose={onClose}
                    onSuccess={vi.fn()}
                />
            </MemoryRouter>,
        )

        expect(await screen.findByRole("checkbox", { name: "Forest. Some selected sites are linked" })).toHaveTextContent("(✓)")
        expect(screen.getByRole("checkbox", { name: "Wetland" })).toBeChecked()
        expect(screen.getByRole("checkbox", { name: "Desert" })).not.toBeChecked()

        fireEvent.click(screen.getByRole("button", { name: "Save" }))

        await waitFor(() => {
            expect(onClose).toHaveBeenCalledTimes(1)
        })
        expect(sitesApi.patchSiteCollections).not.toHaveBeenCalled()
    })

    it("sends only added/removed IDs when adding a new collection without touching partial links", async () => {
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

        const desert = await screen.findByRole("checkbox", { name: "Desert" })
        fireEvent.click(desert)
        fireEvent.click(screen.getByRole("button", { name: "Save" }))

        await waitFor(() => {
            expect(sitesApi.patchSiteCollections).toHaveBeenCalledWith([1, 2], 7, {
                add_collection_ids: [12],
                remove_collection_ids: [],
                add_project_ids: [],
                remove_project_ids: [],
            })
        })
    })

    it("assigns or unassigns a partial collection across all selected sites on click", async () => {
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

        const partialControl = await screen.findByRole("checkbox", { name: "Forest. Some selected sites are linked" })
        fireEvent.click(partialControl)
        fireEvent.click(screen.getByRole("button", { name: "Save" }))

        await waitFor(() => {
            expect(sitesApi.patchSiteCollections).toHaveBeenCalledWith([1, 2], 7, {
                add_collection_ids: [11],
                remove_collection_ids: [],
                add_project_ids: [],
                remove_project_ids: [],
            })
        })
    })

    it("restores both child and partial parent project when cycling a single partial collection 3 times", async () => {
        vi.mocked(sitesApi.getBatchLinkOptions).mockResolvedValueOnce({
            code: 0,
            message: "ok",
            data: {
                total_count: 2,
                selected_collection_ids: [],
                partial_collection_ids: [21],
                selected_project_ids: [],
                partial_project_ids: [8],
                current_project: {
                    project_id: 8,
                    project_name: "Bio-O-Ton",
                    collections: [{ collection_id: 21, name: "Dawn Chorus Wiesen", selected: false, partial: true }],
                },
            },
        })
        const onClose = vi.fn()
        render(
            <MemoryRouter>
                <LinkSiteToCollectionsDrawer
                    open
                    siteIds={[47, 48]}
                    projectId={8}
                    onClose={onClose}
                    onSuccess={vi.fn()}
                />
            </MemoryRouter>,
        )

        const childPartial = await screen.findByRole("checkbox", {
            name: "Dawn Chorus Wiesen. Some selected sites are linked",
        })
        expect(screen.getByText("Current")).toBeInTheDocument()
        fireEvent.click(childPartial)
        expect(screen.getByRole("checkbox", { name: "Bio-O-Ton" })).toBeChecked()

        fireEvent.click(screen.getByRole("checkbox", { name: "Dawn Chorus Wiesen" }))
        expect(screen.getByRole("checkbox", { name: "Bio-O-Ton" })).not.toBeChecked()

        fireEvent.click(screen.getByRole("checkbox", { name: "Dawn Chorus Wiesen" }))
        expect(
            screen.getByRole("checkbox", { name: "Dawn Chorus Wiesen. Some selected sites are linked" }),
        ).toHaveTextContent("(✓)")
        expect(
            screen.getByRole("checkbox", { name: "Bio-O-Ton. Some selected sites are linked" }),
        ).toHaveTextContent("(✓)")

        fireEvent.click(screen.getByRole("button", { name: "Save" }))
        await waitFor(() => {
            expect(onClose).toHaveBeenCalledTimes(1)
        })
        expect(sitesApi.patchSiteCollections).not.toHaveBeenCalled()
    })

    it("toggles once when clicking collection name or checkbox and resets state on close while disabling Cancel during save", async () => {
        let resolvePatch!: (value: { code: number; message: string; data: { updated_count: number } }) => void
        vi.mocked(sitesApi.patchSiteCollections).mockImplementation(
            () => new Promise((resolve) => {
                resolvePatch = resolve
            }),
        )

        const onClose = vi.fn()
        const { rerender } = render(
            <MemoryRouter>
                <LinkSiteToCollectionsDrawer
                    open
                    siteIds={[1, 2]}
                    projectId={7}
                    onClose={onClose}
                    onSuccess={vi.fn()}
                />
            </MemoryRouter>,
        )

        const desertLabel = await screen.findByText("Desert")
        const desertCheckbox = screen.getByRole("checkbox", { name: "Desert" })
        expect(desertCheckbox).not.toBeChecked()

        fireEvent.click(desertLabel)
        expect(desertCheckbox).toBeChecked()

        fireEvent.click(desertCheckbox)
        expect(desertCheckbox).not.toBeChecked()

        fireEvent.click(desertLabel)
        fireEvent.click(screen.getByRole("button", { name: "Save" }))

        expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled()
        fireEvent.click(screen.getByRole("button", { name: "Cancel" }))
        expect(onClose).not.toHaveBeenCalled()

        resolvePatch({ code: 0, message: "ok", data: { updated_count: 2 } })
        await waitFor(() => {
            expect(onClose).toHaveBeenCalledTimes(1)
        })

        rerender(
            <MemoryRouter>
                <LinkSiteToCollectionsDrawer
                    open={false}
                    siteIds={[1, 2]}
                    projectId={7}
                    onClose={onClose}
                    onSuccess={vi.fn()}
                />
            </MemoryRouter>,
        )
        vi.mocked(sitesApi.getBatchLinkOptions).mockResolvedValueOnce({
            code: 0,
            message: "ok",
            data: { total_count: 1, selected_collection_ids: [], partial_collection_ids: [] },
        })
        rerender(
            <MemoryRouter>
                <LinkSiteToCollectionsDrawer
                    open
                    siteIds={[3]}
                    projectId={7}
                    onClose={onClose}
                    onSuccess={vi.fn()}
                />
            </MemoryRouter>,
        )

        expect(await screen.findByText("No manageable collections available")).toBeInTheDocument()
        expect(screen.queryByText("Desert")).not.toBeInTheDocument()
    })
})
