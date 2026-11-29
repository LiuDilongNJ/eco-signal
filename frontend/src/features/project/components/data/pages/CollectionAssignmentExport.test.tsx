import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { apiClient } from "@/api/client"
import { message } from "@/components/ui"
import { APP_OVERLAY_ROOT_ID } from "@/providers/StageOverlayContext"
import { downloadFile } from "@/utils/download"
import { useProjectStore } from "../../../stores/useProjectStore"
import { AudiosPage } from "./AudiosPage"
import { PhotosPage } from "./PhotosPage"
import { SitesPage } from "./SitesPage"

vi.mock("@/utils/download", () => ({ downloadFile: vi.fn() }))
vi.mock("@/hooks/usePermissions", () => ({ usePermissions: () => ({ can: () => true }) }))

const download = { blob: new Blob(["id,collection_id\n1,10\n"]), filename: "assignments.csv" }

const pages = [
    { name: "Sites", Page: SitesPage, resource: "sites", assignments: "collections", order: "site_id" },
    { name: "Audios", Page: AudiosPage, resource: "audios", assignments: "collection-links", order: "media_id" },
    { name: "Photos", Page: PhotosPage, resource: "photos", assignments: "collection-links", order: "media_id" },
]

function renderPage(Page: typeof SitesPage) {
    const overlay = document.createElement("div")
    overlay.id = APP_OVERLAY_ROOT_ID
    document.body.append(overlay)
    render(<MemoryRouter><Page /></MemoryRouter>)
    return userEvent.setup()
}

async function chooseExport(user: ReturnType<typeof userEvent.setup>, option: string) {
    await user.click(screen.getByRole("button", { name: "Export CSV" }))
    await user.click(await screen.findByRole("menuitem", { name: option }))
    return screen.findByRole("dialog")
}

describe("collection assignment export", () => {
    beforeEach(() => {
        useProjectStore.setState({
            projects: [{ id: 1, name: "Field project" }],
            currentProjectId: 1,
            currentCollectionId: 10,
            collectionOptions: [{ id: 10, name: "Wetland" }, { id: 12, name: "Forest" }],
        })
        vi.spyOn(apiClient, "get").mockResolvedValue({ code: 0, data: [] })
    })

    afterEach(() => {
        cleanup()
        vi.restoreAllMocks()
        vi.clearAllMocks()
        document.getElementById(APP_OVERLAY_ROOT_ID)?.remove()
        useProjectStore.setState({
            projects: [],
            currentProjectId: null,
            currentCollectionId: null,
            collectionOptions: [],
        })
    })

    it.each(pages)("downloads both CSV options on $name", async ({ Page, resource, assignments, order }) => {
        const request = vi.spyOn(apiClient, "download").mockResolvedValue(download)
        const user = renderPage(Page)

        const assignmentDialog = await chooseExport(user, "Export collection assignments")
        expect(within(assignmentDialog).getByText('Export collection assignments for collection "Wetland"?')).toBeVisible()
        await user.click(within(assignmentDialog).getByRole("button", { name: "Export" }))
        expect(request).toHaveBeenNthCalledWith(1, `/v1/${resource}/${assignments}/exports`, {
            params: { project_id: 1, collection_id: 10, order_by: order, order_dir: "asc" },
        })
        expect(downloadFile).toHaveBeenCalledWith(download)

        const tableDialog = await chooseExport(user, "Export table data")
        await user.click(within(tableDialog).getByRole("button", { name: "Export" }))
        expect(request).toHaveBeenNthCalledWith(2, `/v1/${resource}/exports`, {
            params: expect.objectContaining({ project_id: 1, collection_id: 10 }),
        })
    }, 20000)

    it("clears pending export on cancel and collection changes", async () => {
        const request = vi.spyOn(apiClient, "download")
        const user = renderPage(SitesPage)

        const dialog = await chooseExport(user, "Export collection assignments")
        await user.click(within(dialog).getByRole("button", { name: "Cancel" }))
        expect(screen.queryByRole("dialog")).not.toBeInTheDocument()

        await chooseExport(user, "Export collection assignments")
        act(() => useProjectStore.setState({ currentCollectionId: 12 }))
        expect(screen.queryByRole("dialog")).not.toBeInTheDocument()
        expect(request).not.toHaveBeenCalled()
    })

    it("falls back to resource ID sorting and recovers after a download failure", async () => {
        useProjectStore.setState({ currentCollectionId: "" })
        const request = vi.spyOn(apiClient, "download").mockRejectedValueOnce(new Error("Download failed"))
        request.mockResolvedValue(download)
        const errorMessage = vi.spyOn(message, "error")
        const user = renderPage(SitesPage)
        const nameColumn = screen.getByRole("columnheader", { name: "Name" })
        await user.click(within(nameColumn).getByText("Name"))
        await user.click(within(nameColumn).getByText("Name"))

        const dialog = await chooseExport(user, "Export collection assignments")
        expect(within(dialog).getByText('Export collection assignments for project "Field project"?')).toBeVisible()
        await user.click(within(dialog).getByRole("button", { name: "Export" }))
        expect(request).toHaveBeenCalledWith("/v1/sites/collections/exports", {
            params: { project_id: 1, collection_id: undefined, order_by: "site_id", order_dir: "asc" },
        })
        await waitFor(() => expect(errorMessage).toHaveBeenCalledWith("Download failed"))
        expect(downloadFile).not.toHaveBeenCalled()
        expect(screen.getByRole("button", { name: "Export CSV" })).toBeEnabled()
    })
})
