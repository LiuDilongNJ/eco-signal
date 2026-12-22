import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter } from "react-router-dom"
import { afterEach, describe, expect, it, vi } from "vitest"

import { apiClient } from "@/api/client"
import { APP_OVERLAY_ROOT_ID } from "@/providers/StageOverlayContext"
import { useProjectStore } from "../../../stores/useProjectStore"
import { AnnotationsPage } from "./AnnotationsPage"
import { AudiosPage } from "./AudiosPage"
import { PhotosPage } from "./PhotosPage"
import { ReviewsPage } from "./ReviewsPage"
import { TasksPage } from "./TasksPage"

vi.mock("@/utils/download", () => ({ downloadFile: vi.fn() }))
vi.mock("@/hooks/usePermissions", () => ({ usePermissions: () => ({ can: () => true }) }))

describe("Media type filters", () => {
    afterEach(() => {
        cleanup()
        vi.restoreAllMocks()
        document.getElementById(APP_OVERLAY_ROOT_ID)?.remove()
        useProjectStore.setState(useProjectStore.getInitialState())
    })

    function setup(resource: string) {
        const user = userEvent.setup()
        const overlay = document.createElement("div")
        overlay.id = APP_OVERLAY_ROOT_ID
        document.body.append(overlay)
        useProjectStore.setState({ currentProjectId: 5, currentCollectionId: 7 })
        const list = vi.spyOn(apiClient, "get").mockResolvedValue({ code: 0, data: [], page_info: { total: 0 } })
        const download = vi.spyOn(apiClient, "download").mockResolvedValue({ blob: new Blob(), filename: "table.csv" })
        const lastQuery = () => list.mock.calls.filter(([url]) => url === `/v1/${resource}`).at(-1)?.[1]?.params
        const choose = async (column: RegExp, label: string) => {
            const input = within(screen.getByRole("columnheader", { name: column })).getByRole("combobox")
            expect(input).toHaveAttribute("readonly")
            fireEvent.mouseDown(input)
            const selector = ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content"
            const option = await screen.findByText(label, { selector })
            if (column.test("Media Type")) {
                expect(Array.from(document.querySelectorAll(selector), item => item.textContent)).toEqual(["all", "audio", "photo"])
            }
            fireEvent.click(option)
        }
        const exportTable = async () => {
            const button = await waitFor(() => {
                const current = screen.getByRole("button", { name: "Export CSV" })
                expect(current).toBeEnabled()
                return current
            }, { timeout: 3000 })
            fireEvent.click(button)
            if (resource === "media") {
                const table = await screen.findByRole("menuitem", { name: "Export table data" })
                await waitFor(() => expect(table).not.toHaveAttribute("aria-disabled", "true"))
                fireEvent.click(table)
            }
            fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Export" }))
        }
        return { user, lastQuery, download, choose, exportTable }
    }

    it.each([
        { Page: ReviewsPage, resource: "reviews", type: "audio" },
        { Page: AnnotationsPage, resource: "annotations", type: "photo" },
        { Page: TasksPage, resource: "tasks", type: "audio" },
    ])("keeps name search separate from the $resource type in lists and exports", async ({ Page, resource, type }) => {
        const { user, lastQuery, download, choose, exportTable } = setup(resource)
        render(<MemoryRouter><Page /></MemoryRouter>)
        const nameColumn = within(screen.getByRole("columnheader", { name: "Media Name" }))
        await user.type(nameColumn.getByRole("textbox"), "au")
        await waitFor(() => expect(lastQuery()).toMatchObject({ media_name: "au" }), { timeout: 3000 })
        expect(lastQuery()).not.toHaveProperty("media_type")

        await choose(/^Media Type/, type)
        const filters = { media_name: "au", media_type: type, project_id: 5, collection_id: 7 }
        await waitFor(() => expect(lastQuery()).toMatchObject(filters), { timeout: 3000 })
        await exportTable()
        expect(download).toHaveBeenCalledWith(`/v1/${resource}/exports`, { params: expect.objectContaining(filters) })

        await choose(/^Media Type/, "all")
        await waitFor(() => expect(lastQuery()).not.toHaveProperty("media_type"), { timeout: 3000 })
        expect(lastQuery()).toMatchObject({ media_name: "au" })
    }, 20000)

    it("applies the annotation object type to lists and exports and clears it independently", async () => {
        const { lastQuery, download, choose, exportTable } = setup("annotations")
        render(<MemoryRouter><AnnotationsPage /></MemoryRouter>)
        await choose(/^Media Type/, "photo")
        const scope = { project_id: 5, collection_id: 7, media_type: "photo" }
        for (const object_type of ["organism", "other"]) {
            await choose(/^Object Type/, object_type)
            const filters = { ...scope, object_type }
            await waitFor(() => expect(lastQuery()).toMatchObject(filters), { timeout: 3000 })
            await exportTable()
            expect(download).toHaveBeenLastCalledWith("/v1/annotations/exports", {
                params: expect.objectContaining(filters),
            })
        }
        await choose(/^Object Type/, "all")
        await waitFor(() => expect(lastQuery()).not.toHaveProperty("object_type"), { timeout: 3000 })
        expect(lastQuery()).toMatchObject(scope)
    }, 20000)

    it.each([
        { Page: AudiosPage, mediaType: "audio", type: "file" },
        { Page: PhotosPage, mediaType: "photo", type: "metadata" },
    ])("keeps the $mediaType scope when filtering and exporting by file type", async ({ Page, mediaType, type }) => {
        const { lastQuery, download, choose, exportTable } = setup("media")
        render(<MemoryRouter><Page /></MemoryRouter>)
        expect(screen.queryByRole("columnheader", { name: /^Media Type/ })).not.toBeInTheDocument()
        const scope = { media_type: mediaType, project_id: 5, collection_id: 7 }
        await choose(/^Type/, type)
        await waitFor(() => expect(lastQuery()).toMatchObject({ ...scope, type }), { timeout: 3000 })
        await exportTable()
        expect(download).toHaveBeenCalledWith(`/v1/${mediaType}s/exports`, {
            params: expect.objectContaining({ ...scope, type }),
        })
        await choose(/^Type/, "all")
        await waitFor(() => expect(lastQuery()).not.toHaveProperty("type"), { timeout: 3000 })
        expect(lastQuery()).toMatchObject(scope)
    }, 20000)
})
