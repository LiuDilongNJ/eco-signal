import { act, render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import { MemoryRouter } from "react-router-dom"

import { APP_OVERLAY_ROOT_ID } from "@/providers/StageOverlayContext"
import { useProjectStore } from "../../stores/useProjectStore"
import { DataPageLayout, type TableState } from "./DataPageLayout"
import { TABLE_PAGE_SIZE_STORAGE_KEY } from "./tablePageSizePreference"

function addOverlayRoot() {
    const overlay = document.createElement("div")
    overlay.id = APP_OVERLAY_ROOT_ID
    document.body.append(overlay)
    return overlay
}

describe("DataPageLayout collection context", () => {
    afterEach(() => {
        act(() => {
            useProjectStore.setState({
                currentProjectId: null,
                currentCollectionId: null,
            })
        })
    })

    it("shows a tooltip for columns with additional context", async () => {
        render(
            <DataPageLayout
                title="Recorders"
                columns={[{
                    key: "microphone_count",
                    label: "Microphones",
                    tooltip: "Number of microphones associated with this recorder",
                    type: "number",
                }]}
                rows={[]}
                formFields={[]}
            />,
        )

        await userEvent.hover(screen.getAllByText("Microphones")[0]!)
        expect(await screen.findByText("Number of microphones associated with this recorder")).toBeInTheDocument()
    })

    it("requests table data again when the selected collection changes", () => {
        useProjectStore.setState({
            currentProjectId: 1,
            currentCollectionId: 10,
        })
        const onTableStateChange = vi.fn<(state: TableState) => void>()

        render(
            <DataPageLayout
                title="Collections"
                columns={[{ key: "collection_id", label: "ID", type: "number" }]}
                rows={[]}
                formFields={[]}
                serverSide
                showNavFilter
                onTableStateChange={onTableStateChange}
            />,
        )

        expect(onTableStateChange).toHaveBeenLastCalledWith(
            expect.objectContaining({
                filters: expect.objectContaining({ collection_id: "10" }),
            }),
        )

        act(() => {
            useProjectStore.setState({ currentCollectionId: 11 })
        })

        expect(onTableStateChange).toHaveBeenLastCalledWith(
            expect.objectContaining({
                filters: expect.objectContaining({ collection_id: "11" }),
            }),
        )
    })

    it("passes the selected record name to typed deletion confirmation", async () => {
        const overlay = addOverlayRoot()

        render(
            <DataPageLayout
                title="Projects"
                columns={[
                    { key: "id", label: "ID", type: "number" },
                    { key: "name", label: "Name", type: "text" },
                ]}
                rows={[{ id: 1, name: "Forest Sounds" }]}
                formFields={[]}
                deleteConfirmation={{ entityLabel: "project", nameField: "name" }}
            />,
        )

        const checkboxes = screen.getAllByRole("checkbox")
        await userEvent.click(checkboxes[1]!)
        await userEvent.click(screen.getByRole("button", { name: "Delete" }))

        expect(screen.getByText("Delete project", { selector: "h3" })).toBeInTheDocument()
        expect(overlay).toHaveTextContent("Type Forest Sounds to confirm")
        expect(overlay.querySelector("input")).toBeInTheDocument()
        overlay.remove()
    })

    it("disables protected deletion when multiple records are selected", async () => {
        render(
            <DataPageLayout
                title="Collections"
                columns={[
                    { key: "id", label: "ID", type: "number" },
                    { key: "name", label: "Name", type: "text" },
                ]}
                rows={[
                    { id: 1, name: "Forest" },
                    { id: 2, name: "Wetland" },
                ]}
                formFields={[]}
                deleteConfirmation={{ entityLabel: "collection", nameField: "name" }}
            />,
        )

        const checkboxes = screen.getAllByRole("checkbox")
        await userEvent.click(checkboxes[1]!)
        await userEvent.click(checkboxes[2]!)

        expect(screen.getByRole("button", { name: "Delete (2)" })).toBeDisabled()
    })

    it("keeps protected deletion disabled when the confirmation name is unavailable", async () => {
        render(
            <DataPageLayout
                title="Projects"
                columns={[{ key: "id", label: "ID", type: "number" }]}
                rows={[{ id: 1, name: "" }]}
                formFields={[]}
                deleteConfirmation={{ entityLabel: "project", nameField: "name" }}
            />,
        )

        const checkboxes = screen.getAllByRole("checkbox")
        await userEvent.click(checkboxes[1]!)

        const deleteButton = screen.getByRole("button", { name: "Delete" })
        expect(deleteButton).toBeDisabled()
        expect(deleteButton).not.toHaveAttribute("title")
        const tooltipTrigger = deleteButton.parentElement
        expect(tooltipTrigger).toHaveClass("data-toolbar-tooltip-trigger")
        await userEvent.hover(tooltipTrigger!)
        expect(await screen.findByText("This record has no name to confirm")).toBeInTheDocument()
    })

    it("selects and highlights a row when clicking its contents", async () => {
        render(
            <DataPageLayout
                title="Projects"
                columns={[
                    { key: "id", label: "ID", type: "number" },
                    { key: "name", label: "Name", type: "text" },
                ]}
                rows={[{ id: 1, name: "Forest Sounds" }]}
                formFields={[]}
            />,
        )

        const row = screen.getByText("Forest Sounds").closest("tr")
        expect(row).not.toBeNull()
        const checkbox = screen.getAllByRole("checkbox")[1]!
        expect(checkbox).not.toBeChecked()

        await userEvent.click(screen.getByText("Forest Sounds"))
        expect(checkbox).toBeChecked()
        expect(row).toHaveClass("dpl-row-selected")

        await userEvent.click(screen.getByText("Forest Sounds"))
        expect(checkbox).not.toBeChecked()
        expect(row).not.toHaveClass("dpl-row-selected")
    })

    it("clears date range inputs when the table is reset", async () => {
        render(
            <DataPageLayout
                title="Projects"
                columns={[{
                    key: "creation_date",
                    label: "Created",
                    type: "date",
                    filterable: true,
                    filterType: "dateRange",
                    filterShowTime: false,
                }]}
                rows={[]}
                formFields={[]}
            />,
        )

        const dateInputs = screen.getAllByRole("textbox")
        expect(dateInputs).toHaveLength(2)
        await userEvent.click(dateInputs[0]!)
        await userEvent.type(dateInputs[0]!, "2026-01-01")
        await userEvent.keyboard("{Enter}")
        await userEvent.click(dateInputs[1]!)
        await userEvent.type(dateInputs[1]!, "2026-01-31")
        await userEvent.keyboard("{Enter}")

        const resetButton = screen.getByRole("button", { name: "Reset" })
        await userEvent.hover(resetButton)
        expect(
            await screen.findByText("Clear search, filters, sorting, selected rows, and reload the table"),
        ).toBeInTheDocument()
        await userEvent.click(resetButton)

        expect(dateInputs[0]).toHaveValue("")
        expect(dateInputs[1]).toHaveValue("")
    })

    it("uses Add for mixed pages and Import for import-only pages", async () => {
        const { rerender } = render(
            <MemoryRouter>
                <DataPageLayout
                    title="Queue"
                    columns={[{ key: "id", label: "ID", type: "number" }]}
                    rows={[]}
                    formFields={[]}
                />
            </MemoryRouter>,
        )

        expect(screen.queryByRole("button", { name: "Import" })).not.toBeInTheDocument()

        rerender(
            <MemoryRouter>
                <DataPageLayout
                    title="Sites"
                    columns={[{ key: "id", label: "ID", type: "number" }]}
                    rows={[]}
                    formFields={[]}
                    importConfig={{ endpoint: "/v1/sites/imports", resourceKey: "sites" }}
                />
            </MemoryRouter>,
        )

        expect(screen.queryByRole("button", { name: "Import" })).not.toBeInTheDocument()
        await userEvent.click(screen.getByRole("button", { name: "Add" }))
        expect(await screen.findByText("Add Site")).toBeInTheDocument()
        expect(screen.getByText("Import Data")).toBeInTheDocument()
        expect(screen.queryByText("Import Instructions")).not.toBeInTheDocument()

        rerender(
            <MemoryRouter>
                <DataPageLayout
                    title="Annotations"
                    columns={[{ key: "id", label: "ID", type: "number" }]}
                    rows={[]}
                    formFields={[]}
                    importConfig={{ endpoint: "/v1/annotations/imports", resourceKey: "annotations", importOnly: true }}
                    hideAdd
                />
            </MemoryRouter>,
        )

        expect(screen.queryByRole("button", { name: "Add" })).not.toBeInTheDocument()
        const importButton = screen.getByRole("button", { name: "Import" })
        expect(importButton.querySelector("svg")).toBeInTheDocument()
        await userEvent.click(importButton)
        expect(await screen.findByText("Import Data")).toBeInTheDocument()
        expect(screen.queryByText("Import Instructions")).not.toBeInTheDocument()
    })

    it("keeps mixed add/import actions disabled with their disabled reason", async () => {
        render(
            <MemoryRouter>
                <DataPageLayout
                    title="Audios"
                    columns={[{ key: "id", label: "ID", type: "number" }]}
                    rows={[]}
                    formFields={[]}
                    importConfig={{ endpoint: "/v1/media/imports", resourceKey: "audioMetadata" }}
                    addDropdownItems={[{ key: "audios", label: "Audios" }]}
                    addDisabled
                    addDisabledTooltip="Before uploading media, please select a collection in the top-left drop-down menu."
                />
            </MemoryRouter>,
        )

        const addButton = screen.getByRole("button", { name: "Add" })
        expect(addButton).toBeDisabled()

        await userEvent.hover(addButton.parentElement!)
        expect(
            await screen.findByText("Before uploading media, please select a collection in the top-left drop-down menu."),
        ).toBeInTheDocument()
    })
})

describe("DataPageLayout permission gating", () => {
    const COLUMNS = [
        { key: "id", label: "ID", type: "number" as const },
        { key: "name", label: "Name", type: "text" as const },
    ]
    const ROWS = [{ id: 1, name: "Forest Sounds" }]
    const NO_PERMISSION = "You do not have permission to perform this action"

    it("enables Edit for one selected row when the action is allowed", async () => {
        render(
            <DataPageLayout title="Reviews" columns={COLUMNS} rows={ROWS} formFields={[]} canEdit />,
        )

        await userEvent.click(screen.getAllByRole("checkbox")[1]!)

        expect(screen.getByRole("button", { name: "Edit" })).toBeEnabled()
    })

    it("disables Edit when the user lacks write permission", async () => {
        render(
            <DataPageLayout
                title="Reviews"
                columns={COLUMNS}
                rows={ROWS}
                formFields={[]}
                canEdit={false}
            />,
        )

        await userEvent.click(screen.getAllByRole("checkbox")[1]!)

        const editButton = screen.getByRole("button", { name: "Edit" })
        expect(editButton).toBeDisabled()
        // The toolbar moves the hint into an antd Tooltip when the button is disabled.
        await userEvent.hover(editButton.parentElement!)
        expect(await screen.findByText(NO_PERMISSION)).toBeInTheDocument()
    })

    it("disables Delete when the user lacks write permission", async () => {
        render(
            <DataPageLayout
                title="Reviews"
                columns={COLUMNS}
                rows={ROWS}
                formFields={[]}
                canDelete={false}
            />,
        )

        await userEvent.click(screen.getAllByRole("checkbox")[1]!)

        expect(screen.getByRole("button", { name: "Delete" })).toBeDisabled()
    })

    it("uses the selected row capability for Edit", async () => {
        render(
            <DataPageLayout
                title="Audios"
                columns={COLUMNS}
                rows={[
                    { id: 1, name: "Writable", capabilities: { edit: true } },
                    { id: 2, name: "Read only", capabilities: { edit: false } },
                ]}
                formFields={[]}
                canEditRecord={(record) => record.capabilities?.edit === true}
            />,
        )

        const checkboxes = screen.getAllByRole("checkbox")
        await userEvent.click(checkboxes[2]!)
        expect(screen.getByRole("button", { name: "Edit" })).toBeDisabled()
        await userEvent.click(checkboxes[2]!)
        await userEvent.click(checkboxes[1]!)
        expect(screen.getByRole("button", { name: "Edit" })).toBeEnabled()
    })

    it("disables batch Delete when any selected row lacks capability", async () => {
        render(
            <DataPageLayout
                title="Audios"
                columns={COLUMNS}
                rows={[
                    { id: 1, name: "Writable", capabilities: { delete: true } },
                    { id: 2, name: "Read only", capabilities: { delete: false } },
                ]}
                formFields={[]}
                canDeleteRecord={(record) => record.capabilities?.delete === true}
            />,
        )

        const checkboxes = screen.getAllByRole("checkbox")
        await userEvent.click(checkboxes[1]!)
        expect(screen.getByRole("button", { name: "Delete" })).toBeEnabled()
        await userEvent.click(checkboxes[2]!)
        expect(screen.getByRole("button", { name: "Delete (2)" })).toBeDisabled()
    })

    it("disables Add when the user lacks write permission", async () => {
        render(
            <MemoryRouter>
                <DataPageLayout
                    title="Sites"
                    columns={COLUMNS}
                    rows={ROWS}
                    formFields={[]}
                    canAdd={false}
                />
            </MemoryRouter>,
        )

        const addButton = screen.getByRole("button", { name: "Add" })
        expect(addButton).toBeDisabled()
        await userEvent.hover(addButton.parentElement!)
        expect(await screen.findByText(NO_PERMISSION)).toBeInTheDocument()
    })

    it("disables the Import entry point when import permission is unavailable", () => {
        render(
            <MemoryRouter>
                <DataPageLayout
                    title="Annotations"
                    columns={COLUMNS}
                    rows={[]}
                    formFields={[]}
                    importConfig={{
                        endpoint: "/v1/annotations/imports",
                        resourceKey: "annotations",
                        importOnly: true,
                        disabled: true,
                        disabledReason: "You do not have permission to import annotations",
                    }}
                />
            </MemoryRouter>,
        )

        expect(screen.getByRole("button", { name: "Import" })).toBeDisabled()
    })

    it("does not open the edit form on row double-click without permission", async () => {
        const overlay = addOverlayRoot()
        render(
            <DataPageLayout
                title="Reviews"
                columns={COLUMNS}
                rows={ROWS}
                formFields={[{ key: "name", label: "Name", type: "text" }]}
                canEdit={false}
            />,
        )

        await userEvent.dblClick(screen.getByText("Forest Sounds"))

        expect(overlay).not.toHaveTextContent("Edit Review")
        overlay.remove()
    })

    it("opens the edit form on row double-click when permitted", async () => {
        const overlay = addOverlayRoot()
        render(
            <DataPageLayout
                title="Reviews"
                columns={COLUMNS}
                rows={ROWS}
                formFields={[{ key: "name", label: "Name", type: "text" }]}
                canEdit
            />,
        )

        await userEvent.dblClick(screen.getByText("Forest Sounds"))

        expect(await screen.findByText("Edit Review", { selector: "h3" })).toBeInTheDocument()
        overlay.remove()
    })
})

describe("DataPageLayout page size", () => {
    afterEach(() => {
        window.sessionStorage.clear()
    })

    it("reuses the last rows-per-page choice when another table mounts", () => {
        window.sessionStorage.setItem(TABLE_PAGE_SIZE_STORAGE_KEY, "50")
        const onTableStateChange = vi.fn<(state: TableState) => void>()

        const { unmount } = render(
            <DataPageLayout
                title="Projects"
                columns={[{ key: "project_id", label: "ID", type: "number" }]}
                rows={[]}
                formFields={[]}
                serverSide
                onTableStateChange={onTableStateChange}
            />,
        )

        expect(onTableStateChange).toHaveBeenLastCalledWith(
            expect.objectContaining({ pageSize: 50 }),
        )

        unmount()
        onTableStateChange.mockClear()

        render(
            <DataPageLayout
                title="Sites"
                columns={[{ key: "site_id", label: "ID", type: "number" }]}
                rows={[]}
                formFields={[]}
                serverSide
                onTableStateChange={onTableStateChange}
            />,
        )

        expect(onTableStateChange).toHaveBeenLastCalledWith(
            expect.objectContaining({ pageSize: 50 }),
        )
    })
})

describe("DataPageLayout select all matching rows", () => {
    it("selects the current page, then every filtered row, and delete receives all of them", async () => {
        const loadAllMatchingRows = vi.fn(async () => [
            { id: 1, name: "a" },
            { id: 2, name: "b" },
            { id: 3, name: "c" },
        ])
        const onDeleteRequest = vi.fn()

        render(
            <DataPageLayout
                title="Annotations"
                columns={[{ key: "id", label: "ID", type: "number" }]}
                rows={[{ id: 1, name: "a" }]}
                formFields={[]}
                serverSide
                totalRows={3}
                loadAllMatchingRows={loadAllMatchingRows}
                onDeleteRequest={onDeleteRequest}
            />,
        )

        const header = screen.getAllByRole("checkbox")[0]!
        await userEvent.click(header)
        expect(loadAllMatchingRows).not.toHaveBeenCalled()

        await userEvent.click(header)
        await waitFor(() => expect(header).toBeChecked())
        expect(loadAllMatchingRows).toHaveBeenCalledTimes(1)

        await userEvent.click(screen.getByRole("button", { name: "Delete (3)" }))
        expect(onDeleteRequest).toHaveBeenCalledTimes(1)
        const [keys, records] = onDeleteRequest.mock.calls[0] as [unknown[], unknown[]]
        expect(keys.map(String).sort()).toEqual(["1", "2", "3"])
        expect(records).toHaveLength(3)
    })

    it("clears selected keys across pages when a batch edit changes row identities", async () => {
        const table = (version: number) => (
            <DataPageLayout
                title="Reviews"
                columns={[{ key: "id", label: "ID", type: "text" }]}
                rows={[{ id: version === 0 ? "1-8" : "1-10" }]}
                formFields={[]}
                serverSide
                totalRows={2}
                selectionResetKey={version}
                loadAllMatchingRows={async () => [{ id: "1-8" }, { id: "2-9" }]}
            />
        )
        const { rerender } = render(table(0))
        const header = screen.getAllByRole("checkbox")[0]!
        await userEvent.click(header)
        await userEvent.click(header)
        expect(await screen.findByRole("button", { name: "Delete (2)" })).toBeEnabled()
        rerender(table(1))
        expect(screen.getByRole("button", { name: "Delete" })).toBeDisabled()
    })

    it("clears a fully selected page when the table cannot load the remaining rows", async () => {
        render(
            <DataPageLayout
                title="Annotations"
                columns={[{ key: "id", label: "ID", type: "number" }]}
                rows={[{ id: 1, name: "a" }]}
                formFields={[]}
                serverSide
                totalRows={3}
            />,
        )

        const header = screen.getAllByRole("checkbox")[0]!
        await userEvent.click(header)
        expect(screen.getByRole("button", { name: "Delete" })).toBeEnabled()

        await userEvent.click(header)
        expect(screen.getByRole("button", { name: "Delete" })).toBeDisabled()
    })
})
