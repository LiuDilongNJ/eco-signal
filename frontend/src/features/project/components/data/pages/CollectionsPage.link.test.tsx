import { cleanup, render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { apiClient } from "@/api/client"
import { APP_OVERLAY_ROOT_ID } from "@/providers/StageOverlayContext"
import { useProjectStore } from "../../../stores/useProjectStore"
import { CollectionsPage } from "./CollectionsPage"
import { ProjectsPage } from "./ProjectsPage"

vi.mock("@/hooks/usePermissions", () => ({
    usePermissions: () => ({ can: () => true, isAdmin: true }),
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

describe("CollectionsPage and ProjectsPage project-link entry", () => {
    beforeEach(() => {
        addOverlayRoot()
        useProjectStore.setState({
            projects: [{ id: 1, name: "Origin Project" }],
            currentProjectId: 1,
            currentCollectionId: 10,
            collectionOptions: [{ id: 10, name: "Col A" }],
            fetchCollectionOptions: vi.fn().mockResolvedValue(undefined),
            fetchProjectOptions: vi.fn().mockResolvedValue(undefined),
            requestDataMenuRefresh: vi.fn(),
        })
    })

    afterEach(() => {
        cleanup()
        vi.restoreAllMocks()
        vi.clearAllMocks()
        document.getElementById(APP_OVERLAY_ROOT_ID)?.remove()
    })

    it("enables Link in CollectionsPage for single and multi-selection and updates links via drawer", async () => {
        const getSpy = vi.spyOn(apiClient, "get").mockImplementation(async (url: string) => {
            if (url === "/v1/collections") {
                return {
                    code: 0,
                    data: [
                        {
                            collection_id: 10,
                            uuid: "00000000-0000-0000-0000-000000000010",
                            name: "Col A",
                            public_access: false,
                            public_tags: false,
                            creator_id: 1,
                            creation_date: "2026-01-01 00:00:00",
                            capabilities: { edit: true, delete: true, link: true, set_taxons: true, export_bundle: true },
                        },
                        {
                            collection_id: 11,
                            uuid: "00000000-0000-0000-0000-000000000011",
                            name: "Col B",
                            public_access: false,
                            public_tags: false,
                            creator_id: 1,
                            creation_date: "2026-01-01 00:00:00",
                            capabilities: { edit: true, delete: true, link: true, set_taxons: true, export_bundle: true },
                        },
                    ],
                    page_info: { total: 2, page: 1, page_size: 10, total_pages: 1 },
                }
            }
            if (url === "/v1/collections/project-options") {
                return {
                    code: 0,
                    data: {
                        total_count: 2,
                        selected_project_ids: [1],
                        partial_project_ids: [],
                        projects: [
                            { project_id: 1, name: "Origin Project", public: true, is_current: true, selected: true, partial: false },
                            { project_id: 2, name: "Target Project", public: true, is_current: false, selected: false, partial: false },
                        ],
                    },
                }
            }
            return { code: 0, data: [] }
        })
        const patchSpy = vi.spyOn(apiClient, "patch").mockResolvedValue({
            code: 0,
            message: "ok",
            data: { updated_count: 2 },
        })

        const user = userEvent.setup()
        render(
            <MemoryRouter>
                <CollectionsPage />
            </MemoryRouter>,
        )

        const linkBtn = await screen.findByRole("button", { name: "Link" })
        expect(linkBtn).toBeDisabled()

        await screen.findByText("Col A")
        const checkboxes = screen.getAllByRole("checkbox")
        await user.click(checkboxes[1]!)
        await user.click(checkboxes[2]!)
        const enabledLinkBtn = screen.getByRole("button", { name: "Link" })
        expect(enabledLinkBtn).toBeEnabled()

        await user.click(enabledLinkBtn)
        await waitFor(() => {
            expect(getSpy).toHaveBeenCalledWith("/v1/collections/project-options", {
                params: { collection_ids: "10,11", project_id: 1 },
            })
        })

        const targetCheckbox = await screen.findByRole("checkbox", { name: "Target Project" })
        await user.click(targetCheckbox)
        await user.click(screen.getByRole("button", { name: "Save" }))

        await waitFor(() => {
            expect(patchSpy).toHaveBeenCalledWith("/v1/collections/projects", {
                collection_ids: [10, 11],
                add_project_ids: [2],
                remove_project_ids: [],
            })
        })
        await waitFor(() => {
            const state = useProjectStore.getState()
            expect(state.fetchCollectionOptions).toHaveBeenCalledWith(1)
            expect(state.fetchProjectOptions).toHaveBeenCalledWith(true)
            expect(state.requestDataMenuRefresh).toHaveBeenCalled()
        })
    })

    it("disables Link in CollectionsPage when selected collection lacks link capability", async () => {
        vi.spyOn(apiClient, "get").mockImplementation(async (url: string) => {
            if (url === "/v1/collections") {
                return {
                    code: 0,
                    data: [
                        {
                            collection_id: 10,
                            uuid: "00000000-0000-0000-0000-000000000010",
                            name: "ReadOnly Link Col",
                            public_access: false,
                            public_tags: false,
                            creator_id: 1,
                            creation_date: "2026-01-01 00:00:00",
                            capabilities: { edit: true, delete: false, link: false, set_taxons: true, export_bundle: false },
                        },
                    ],
                    page_info: { total: 1, page: 1, page_size: 10, total_pages: 1 },
                }
            }
            return { code: 0, data: [] }
        })

        const user = userEvent.setup()
        render(
            <MemoryRouter>
                <CollectionsPage />
            </MemoryRouter>,
        )

        await screen.findByText("ReadOnly Link Col")
        const checkboxes = screen.getAllByRole("checkbox")
        await user.click(checkboxes[1]!)
        expect(screen.getByRole("button", { name: "Link" })).toBeDisabled()
    })

    it("does not render a Link button on ProjectsPage", async () => {
        vi.spyOn(apiClient, "get").mockResolvedValue({
            code: 0,
            data: [
                {
                    project_id: 1,
                    uuid: "00000000-0000-0000-0000-000000000001",
                    name: "Origin Project",
                    public: true,
                    active: true,
                    creation_date: "2026-01-01 00:00:00",
                    capabilities: { edit: true, delete: true },
                },
            ],
            page_info: { total: 1, page: 1, page_size: 10, total_pages: 1 },
        })

        render(
            <MemoryRouter>
                <ProjectsPage />
            </MemoryRouter>,
        )

        await screen.findByText("Origin Project")
        expect(screen.queryByRole("button", { name: "Link" })).not.toBeInTheDocument()
    })
})
