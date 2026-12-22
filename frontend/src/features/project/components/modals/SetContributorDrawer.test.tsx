import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { afterEach, describe, expect, it, vi } from "vitest"

import { usersApi } from "@/api/endpoints/users"
import { message } from "@/components/ui"
import { useAppStore } from "@/store/useAppStore"
import { useProjectStore } from "../../stores/useProjectStore"
import { SetContributorDrawer } from "./SetContributorDrawer"

function renderDrawer(userIds = [7]) {
    const onClose = vi.fn()
    const drawer = (open: boolean) => (
        <MemoryRouter>
            <SetContributorDrawer
                open={open}
                userId={open ? userIds[0] ?? null : null}
                userIds={open && userIds.length > 1 ? userIds : undefined}
                initialRole={useProjectStore.getState().currentCollectionId ? "Recorder" : "Coordinator"}
                projectRoles={["Coordinator"]}
                collectionRoles={["Recorder"]}
                onClose={onClose}
                onSuccess={vi.fn()}
            />
        </MemoryRouter>
    )
    const { rerender } = render(drawer(false))
    rerender(drawer(true))
    return onClose
}

async function saveBatch(label: string) {
    fireEvent.mouseDown(screen.getByLabelText(label))
    fireEvent.click(await screen.findByTitle("Recorder"))
    fireEvent.click(screen.getByRole("button", { name: "Save" }))
}

afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
    useAppStore.setState(useAppStore.getInitialState())
    useProjectStore.setState(useProjectStore.getInitialState())
})

describe("SetContributorDrawer", () => {
    it("saves the role for the collection identified by the label", async () => {
        useProjectStore.setState({
            currentProjectId: 3,
            currentCollectionId: "42",
            collectionOptions: [{ id: 41, name: "Forest" }, { id: 42, name: "Wetland" }],
        })
        const save = vi.spyOn(usersApi, "setContributorRole").mockResolvedValue({ code: 0, message: "", data: null })
        renderDrawer()

        expect(screen.getByLabelText("Contribution Role (Wetland)")).toBeInTheDocument()
        fireEvent.click(screen.getByRole("button", { name: "Save" }))
        await waitFor(() => expect(save).toHaveBeenCalledWith(7, {
            project_id: 3, collection_id: 42, contribution_role: "Recorder",
        }))
    })

    it("shows the collection ID until the full name loads for a batch", async () => {
        useProjectStore.setState({ currentProjectId: 3, currentCollectionId: 42 })
        const save = vi.spyOn(usersApi, "setContributorRole").mockResolvedValue({ code: 0, message: "", data: null })
        const onClose = renderDrawer([7, 8])
        expect(screen.getByLabelText("Contribution Role (Collection #42)")).toBeInTheDocument()

        const name = "Wetland".repeat(30) + "-North"
        act(() => useProjectStore.setState({ collectionOptions: [{ id: 42, name }] }))
        await saveBatch(`Contribution Role (${name})`)
        await waitFor(() => expect(onClose).toHaveBeenCalledOnce())
        expect(save.mock.calls.map(([id, body]) => [id, body.collection_id])).toEqual([[7, 42], [8, 42]])
    })

    it("keeps the selected collection visible when only some users are updated", async () => {
        useAppStore.setState({ effectiveTheme: "dark" })
        useProjectStore.setState({
            currentProjectId: 3, currentCollectionId: 42, collectionOptions: [{ id: 42, name: "Wetland" }],
        })
        const save = vi.spyOn(usersApi, "setContributorRole")
            .mockResolvedValueOnce({ code: 0, message: "", data: null })
            .mockResolvedValueOnce({ code: 403, message: "", data: null })
            .mockRejectedValueOnce(new Error("Network error"))
        const error = vi.spyOn(message, "error")
        const onClose = renderDrawer([7, 8, 9])
        await saveBatch("Contribution Role (Wetland)")

        await waitFor(() => expect(error).toHaveBeenCalledWith("2 of 3 users failed to update"))
        expect(save.mock.calls.map(([id, body]) => [id, body.collection_id])).toEqual([[7, 42], [8, 42], [9, 42]])
        expect(onClose).not.toHaveBeenCalled()
        expect(screen.getByLabelText("Contribution Role (Wetland)")).toBeInTheDocument()
    })

    it("shows the current project name and saves without a collection when all collections are selected", async () => {
        useProjectStore.setState({
            currentProjectId: 3,
            projects: [{ id: 2, name: "Forest" }, { id: 3, name: "River Survey" }],
            currentCollectionId: "",
            collectionOptions: [{ id: "", name: "ALL Collections" }],
        })
        const save = vi.spyOn(usersApi, "setContributorRole").mockResolvedValue({ code: 0, message: "", data: null })
        renderDrawer()
        expect(screen.getByLabelText("Contribution Role (River Survey)")).toBeInTheDocument()
        fireEvent.click(screen.getByRole("button", { name: "Save" }))
        await waitFor(() => expect(save).toHaveBeenCalledWith(7, {
            project_id: 3, collection_id: undefined, contribution_role: "Coordinator",
        }))
    })

    it("replaces the project ID with the full name when project options arrive for a batch", async () => {
        useProjectStore.setState({ currentProjectId: "3", currentCollectionId: "all" })
        const save = vi.spyOn(usersApi, "setContributorRole").mockResolvedValue({ code: 0, message: "", data: null })
        const onClose = renderDrawer([7, 8])
        expect(screen.getByLabelText("Contribution Role (Project #3)")).toBeInTheDocument()
        const name = "Long Project Name ".repeat(5).trim()
        act(() => useProjectStore.setState({ projects: [{ id: 3, name }] }))
        fireEvent.mouseDown(screen.getByLabelText(`Contribution Role (${name})`))
        fireEvent.click(await screen.findByTitle("Coordinator"))
        fireEvent.click(screen.getByRole("button", { name: "Save" }))
        await waitFor(() => expect(onClose).toHaveBeenCalledOnce())
        expect(save.mock.calls.map(([id, body]) => [id, body.project_id, body.collection_id])).toEqual([
            [7, 3, undefined], [8, 3, undefined],
        ])
    })
})
