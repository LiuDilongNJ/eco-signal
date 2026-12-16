import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { collectionsApi } from "@/api/endpoints/collections"
import { message } from "@/components/ui"
import { APP_OVERLAY_ROOT_ID } from "@/providers/StageOverlayContext"
import { LinkCollectionToProjectsDrawer } from "../LinkCollectionToProjectsDrawer"

vi.mock("@/api/endpoints/collections", () => ({
    collectionsApi: {
        getProjectLinkOptions: vi.fn(),
        patchCollectionProjects: vi.fn(),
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

describe("LinkCollectionToProjectsDrawer", () => {
    beforeEach(() => {
        vi.clearAllMocks()
        addOverlayRoot()
        vi.mocked(collectionsApi.patchCollectionProjects).mockResolvedValue({
            code: 0,
            message: "ok",
            data: { updated_count: 2 },
        })
    })

    it("renders Current/Private badges, pre-selects shared projects, and only patches changed projects", async () => {
        vi.mocked(collectionsApi.getProjectLinkOptions).mockResolvedValue({
            code: 0,
            message: "ok",
            data: {
                total_count: 2,
                selected_project_ids: [1],
                partial_project_ids: [2],
                projects: [
                    {
                        project_id: 1,
                        name: "Wetlands",
                        public: true,
                        is_current: true,
                        selected: true,
                        partial: false,
                    },
                    {
                        project_id: 2,
                        name: "Forest",
                        public: false,
                        is_current: false,
                        selected: false,
                        partial: true,
                    },
                    {
                        project_id: 3,
                        name: "Desert",
                        public: true,
                        is_current: false,
                        selected: false,
                        partial: false,
                    },
                ],
            },
        })

        render(
            <MemoryRouter>
                <LinkCollectionToProjectsDrawer
                    open
                    collectionIds={[10, 11]}
                    projectId={1}
                    onClose={vi.fn()}
                    onSuccess={vi.fn()}
                />
            </MemoryRouter>,
        )

        expect(
            await screen.findByRole("checkbox", { name: "Forest. Some selected collections are linked" }),
        ).toHaveTextContent("(✓)")
        expect(screen.getByText("Current")).toBeInTheDocument()
        expect(screen.getByText("Private")).toBeInTheDocument()
        expect(screen.getByRole("checkbox", { name: "Wetlands" })).toBeChecked()
        expect(screen.getByRole("checkbox", { name: "Desert" })).not.toBeChecked()

        fireEvent.click(screen.getByRole("checkbox", { name: "Desert" }))
        fireEvent.click(screen.getByRole("button", { name: "Save" }))

        await waitFor(() => {
            expect(collectionsApi.patchCollectionProjects).toHaveBeenCalledWith([10, 11], {
                add_project_ids: [3],
                remove_project_ids: [],
            })
        })
    })

    it("cycles partial links through assign all and remove all across selected collections", async () => {
        vi.mocked(collectionsApi.getProjectLinkOptions).mockResolvedValue({
            code: 0,
            message: "ok",
            data: {
                total_count: 2,
                selected_project_ids: [1],
                partial_project_ids: [2],
                projects: [
                    {
                        project_id: 1,
                        name: "Wetlands",
                        public: true,
                        is_current: true,
                        selected: true,
                        partial: false,
                    },
                    {
                        project_id: 2,
                        name: "Forest",
                        public: true,
                        is_current: false,
                        selected: false,
                        partial: true,
                    },
                ],
            },
        })

        render(
            <MemoryRouter>
                <LinkCollectionToProjectsDrawer
                    open
                    collectionIds={[10, 11]}
                    projectId={1}
                    onClose={vi.fn()}
                    onSuccess={vi.fn()}
                />
            </MemoryRouter>,
        )

        const partialControl = await screen.findByRole("checkbox", {
            name: "Forest. Some selected collections are linked",
        })
        fireEvent.click(partialControl)
        const forestCheckbox = screen.getByRole("checkbox", { name: "Forest" })
        expect(forestCheckbox).toBeChecked()
        fireEvent.click(forestCheckbox)
        expect(forestCheckbox).not.toBeChecked()

        fireEvent.click(screen.getByRole("button", { name: "Save" }))

        await waitFor(() => {
            expect(collectionsApi.patchCollectionProjects).toHaveBeenCalledWith([10, 11], {
                add_project_ids: [],
                remove_project_ids: [2],
            })
        })
    })

    it("closes without calling PATCH API when saved with no modifications", async () => {
        const onClose = vi.fn()
        vi.mocked(collectionsApi.getProjectLinkOptions).mockResolvedValue({
            code: 0,
            message: "ok",
            data: {
                total_count: 1,
                selected_project_ids: [1],
                partial_project_ids: [],
                projects: [
                    {
                        project_id: 1,
                        name: "Wetlands",
                        public: true,
                        is_current: false,
                        selected: true,
                        partial: false,
                    },
                ],
            },
        })

        render(
            <MemoryRouter>
                <LinkCollectionToProjectsDrawer
                    open
                    collectionIds={[10]}
                    projectId={null}
                    onClose={onClose}
                    onSuccess={vi.fn()}
                />
            </MemoryRouter>,
        )

        await screen.findByRole("checkbox", { name: "Wetlands" })
        expect(collectionsApi.getProjectLinkOptions).toHaveBeenCalledWith([10], undefined)
        fireEvent.click(screen.getByRole("button", { name: "Save" }))

        await waitFor(() => {
            expect(onClose).toHaveBeenCalledTimes(1)
        })
        expect(collectionsApi.patchCollectionProjects).not.toHaveBeenCalled()
    })

    it("shows an error message and keeps the drawer open when PATCH fails", async () => {
        const onClose = vi.fn()
        const errorSpy = vi.spyOn(message, "error")
        vi.mocked(collectionsApi.getProjectLinkOptions).mockResolvedValue({
            code: 0,
            message: "ok",
            data: {
                total_count: 1,
                selected_project_ids: [],
                partial_project_ids: [],
                projects: [
                    {
                        project_id: 2,
                        name: "Private Project",
                        public: false,
                        is_current: false,
                        selected: false,
                        partial: false,
                    },
                ],
            },
        })
        vi.mocked(collectionsApi.patchCollectionProjects).mockRejectedValue(
            new Error("Cannot add public collection(s) to a private project: [10]"),
        )

        render(
            <MemoryRouter>
                <LinkCollectionToProjectsDrawer
                    open
                    collectionIds={[10]}
                    projectId={1}
                    onClose={onClose}
                    onSuccess={vi.fn()}
                />
            </MemoryRouter>,
        )

        fireEvent.click(await screen.findByRole("checkbox", { name: "Private Project" }))
        fireEvent.click(screen.getByRole("button", { name: "Save" }))

        await waitFor(() => {
            expect(errorSpy).toHaveBeenCalledWith(
                "Cannot add public collection(s) to a private project: [10]",
            )
        })
        expect(onClose).not.toHaveBeenCalled()
    })

    it("toggles once when clicking project name or checkbox directly", async () => {
        vi.mocked(collectionsApi.getProjectLinkOptions).mockResolvedValue({
            code: 0,
            message: "ok",
            data: {
                total_count: 1,
                selected_project_ids: [],
                partial_project_ids: [],
                projects: [
                    {
                        project_id: 2,
                        name: "Clickable Project",
                        public: true,
                        is_current: false,
                        selected: false,
                        partial: false,
                    },
                ],
            },
        })

        render(
            <MemoryRouter>
                <LinkCollectionToProjectsDrawer
                    open
                    collectionIds={[10]}
                    projectId={1}
                    onClose={vi.fn()}
                    onSuccess={vi.fn()}
                />
            </MemoryRouter>,
        )

        const projectLabel = await screen.findByText("Clickable Project")
        const checkbox = screen.getByRole("checkbox", { name: "Clickable Project" })
        expect(checkbox).not.toBeChecked()

        // Clicking row text toggles once
        fireEvent.click(projectLabel)
        expect(checkbox).toBeChecked()

        // Clicking checkbox directly toggles once without double-firing via row handler
        fireEvent.click(checkbox)
        expect(checkbox).not.toBeChecked()
    })

    it("resets stale project rows on close and disables Cancel while saving", async () => {
        let resolvePatch!: (value: { code: number; message: string; data: { updated_count: number } }) => void
        vi.mocked(collectionsApi.patchCollectionProjects).mockImplementation(
            () => new Promise((resolve) => {
                resolvePatch = resolve
            }),
        )
        vi.mocked(collectionsApi.getProjectLinkOptions).mockResolvedValue({
            code: 0,
            message: "ok",
            data: {
                total_count: 1,
                selected_project_ids: [],
                partial_project_ids: [],
                projects: [
                    {
                        project_id: 2,
                        name: "Target Project",
                        public: true,
                        is_current: false,
                        selected: false,
                        partial: false,
                    },
                ],
            },
        })

        const onClose = vi.fn()
        const { rerender } = render(
            <MemoryRouter>
                <LinkCollectionToProjectsDrawer
                    open
                    collectionIds={[10]}
                    projectId={1}
                    onClose={onClose}
                    onSuccess={vi.fn()}
                />
            </MemoryRouter>,
        )

        fireEvent.click(await screen.findByRole("checkbox", { name: "Target Project" }))
        fireEvent.click(screen.getByRole("button", { name: "Save" }))

        expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled()
        fireEvent.click(screen.getByRole("button", { name: "Cancel" }))
        expect(onClose).not.toHaveBeenCalled()

        resolvePatch({ code: 0, message: "ok", data: { updated_count: 1 } })
        await waitFor(() => {
            expect(onClose).toHaveBeenCalledTimes(1)
        })

        // Re-render closed then open with an empty response: old project name must not remain
        rerender(
            <MemoryRouter>
                <LinkCollectionToProjectsDrawer
                    open={false}
                    collectionIds={[10]}
                    projectId={1}
                    onClose={onClose}
                    onSuccess={vi.fn()}
                />
            </MemoryRouter>,
        )
        vi.mocked(collectionsApi.getProjectLinkOptions).mockResolvedValue({
            code: 0,
            message: "ok",
            data: {
                total_count: 1,
                selected_project_ids: [],
                partial_project_ids: [],
                projects: [],
            },
        })
        rerender(
            <MemoryRouter>
                <LinkCollectionToProjectsDrawer
                    open
                    collectionIds={[11]}
                    projectId={1}
                    onClose={onClose}
                    onSuccess={vi.fn()}
                />
            </MemoryRouter>,
        )

        expect(await screen.findByText("No manageable projects available")).toBeInTheDocument()
        expect(screen.queryByText("Target Project")).not.toBeInTheDocument()
    })
})
