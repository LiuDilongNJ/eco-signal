import { cleanup, render, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter } from "react-router-dom"
import { afterEach, describe, expect, it, vi } from "vitest"

import { apiClient } from "@/api/client"
import { APP_OVERLAY_ROOT_ID } from "@/providers/StageOverlayContext"
import { useProjectStore } from "../../../stores/useProjectStore"
import { UsersPage } from "./UsersPage"

vi.mock("@/utils/download", () => ({ downloadFile: vi.fn() }))
vi.mock("@/hooks/usePermissions", () => ({ usePermissions: () => ({ can: () => true }) }))

describe("Users CSV", () => {
    afterEach(() => {
        cleanup()
        vi.restoreAllMocks()
        document.getElementById(APP_OVERLAY_ROOT_ID)?.remove()
        useProjectStore.setState({ currentProjectId: null, currentCollectionId: null })
    })

    it("waits for the filtered total and downloads all matches in scope", async () => {
        useProjectStore.setState({ currentProjectId: 5, currentCollectionId: 7 })
        const overlay = document.createElement("div")
        overlay.id = APP_OVERLAY_ROOT_ID
        document.body.append(overlay)
        const user = userEvent.setup()
        const get = vi.spyOn(apiClient, "get").mockResolvedValue({ code: 0, data: [], page_info: { total: 25 } })
        const download = vi.spyOn(apiClient, "download").mockResolvedValue({
            blob: new Blob(), filename: "users.csv",
        })
        render(<MemoryRouter><UsersPage /></MemoryRouter>)
        const button = () => screen.getByRole("button", { name: "Export CSV" })
        await waitFor(() => expect(button()).toBeEnabled(), { timeout: 3000 })
        get.mockResolvedValue({ code: 0, data: [], page_info: { total: 13 } })
        const column = screen.getByRole("columnheader", { name: "Name" })
        await user.type(within(column).getByRole("textbox"), "River")
        expect(button()).toBeDisabled()
        await waitFor(() => expect(button()).toBeEnabled(), { timeout: 3000 })
        await user.click(button())
        const dialog = await screen.findByRole("dialog")
        expect(dialog).toHaveTextContent("Records to export: 13.")
        await user.click(within(dialog).getByRole("button", { name: "Export" }))
        expect(download).toHaveBeenCalledWith("/v1/users/exports", {
            params: {
                name: "River", scope: "current", project_id: 5, collection_id: 7,
                order_by: "user_id", order_dir: "asc",
            },
        })
    }, 15000)
})
