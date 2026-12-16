import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { APP_OVERLAY_ROOT_ID } from "@/providers/StageOverlayContext"
import { DeviceAssociationDrawer } from "./DeviceAssociationDrawer"

function addOverlayRoot() {
    let overlay = document.getElementById(APP_OVERLAY_ROOT_ID)
    if (!overlay) {
        overlay = document.createElement("div")
        overlay.id = APP_OVERLAY_ROOT_ID
        document.body.append(overlay)
    }
    return overlay
}

describe("DeviceAssociationDrawer", () => {
    beforeEach(() => {
        vi.clearAllMocks()
        addOverlayRoot()
    })

    it("pre-checks existing associations, allows unchecking/checking and editing notes in single mode", async () => {
        const loadOptions = vi.fn().mockResolvedValue({
            code: 200,
            data: {
                options: [
                    { id: 1, name: "SMM-A2", meta: "MEMS", notes: "Existing note" },
                    { id: 2, name: "SMM-U2", meta: "Ultrasonic", notes: "Keep note" },
                    { id: 3, name: "Built-in", meta: "Internal", notes: null },
                ],
                selectedIds: [1, 2],
                partialIds: [],
            },
        })
        const saveLinks = vi.fn().mockResolvedValue({ code: 200, message: "ok" })
        const onClose = vi.fn()
        const onSuccess = vi.fn()

        render(
            <MemoryRouter initialEntries={["/settings"]}>
                <DeviceAssociationDrawer
                    open={true}
                    targetIds={[10]}
                    sourcePluralLabel="Recorders"
                    optionLabel="Microphone"
                    optionPluralLabel="Microphones"
                    loadOptions={loadOptions}
                    saveLinks={saveLinks}
                    onClose={onClose}
                    onSuccess={onSuccess}
                />
            </MemoryRouter>,
        )

        const smmA2Checkbox = await screen.findByLabelText("SMM-A2")
        const smmU2Checkbox = screen.getByLabelText("SMM-U2")
        const builtInCheckbox = screen.getByLabelText("Built-in")

        expect(smmA2Checkbox).toBeChecked()
        expect(smmU2Checkbox).toBeChecked()
        expect(builtInCheckbox).not.toBeChecked()
        expect(screen.getByLabelText("Notes for SMM-A2")).toHaveValue("Existing note")
        expect(screen.queryByLabelText("Notes for Built-in")).not.toBeInTheDocument()

        // Uncheck SMM-A2, check Built-in, edit note on SMM-U2 and add note on Built-in
        fireEvent.click(smmA2Checkbox)
        fireEvent.click(builtInCheckbox)
        fireEvent.change(screen.getByLabelText("Notes for SMM-U2"), {
            target: { value: "Updated keep note" },
        })
        fireEvent.change(screen.getByLabelText("Notes for Built-in"), {
            target: { value: "Foam cover" },
        })

        fireEvent.click(screen.getByRole("button", { name: "Save" }))

        await waitFor(() => {
            expect(saveLinks).toHaveBeenCalledWith({
                targetIds: [10],
                addIds: [3],
                removeIds: [1],
                notesById: {
                    2: "Updated keep note",
                    3: "Foam cover",
                },
            })
        })
        expect(onSuccess).toHaveBeenCalledTimes(1)
        expect(onClose).toHaveBeenCalledTimes(1)
    })

    it("supports filtering and closes without saving when nothing changed", async () => {
        const loadOptions = vi.fn().mockResolvedValue({
            code: 200,
            data: {
                options: [
                    { id: 1, name: "Canon 50mm", meta: "Canon · 50mm", notes: null },
                    { id: 2, name: "Sigma 105mm", meta: "Sigma · 105mm", notes: null },
                ],
                selectedIds: [1],
                partialIds: [],
            },
        })
        const saveLinks = vi.fn()
        const onClose = vi.fn()

        render(
            <MemoryRouter initialEntries={["/settings"]}>
                <DeviceAssociationDrawer
                    open={true}
                    targetIds={[7]}
                    sourcePluralLabel="Cameras"
                    optionLabel="Lens"
                    optionPluralLabel="Lenses"
                    loadOptions={loadOptions}
                    saveLinks={saveLinks}
                    onClose={onClose}
                />
            </MemoryRouter>,
        )

        await screen.findByLabelText("Canon 50mm")
        fireEvent.change(screen.getByLabelText("Filter lenses"), {
            target: { value: "Sigma" },
        })
        expect(screen.queryByLabelText("Canon 50mm")).not.toBeInTheDocument()
        expect(screen.getByLabelText("Sigma 105mm")).toBeInTheDocument()

        fireEvent.click(screen.getByRole("button", { name: "Save" }))
        expect(saveLinks).not.toHaveBeenCalled()
        expect(onClose).toHaveBeenCalledTimes(1)
    })

    it("handles multi-device tri-state partial links without rendering note inputs", async () => {
        const loadOptions = vi.fn().mockResolvedValue({
            code: 200,
            data: {
                options: [
                    { id: 1, name: "SharedMic", meta: null, notes: null },
                    { id: 2, name: "PartialMic", meta: null, notes: null },
                    { id: 3, name: "UnlinkedMic", meta: null, notes: null },
                ],
                selectedIds: [1],
                partialIds: [2],
            },
        })
        const saveLinks = vi.fn().mockResolvedValue({ code: 200, message: "ok" })
        const onClose = vi.fn()

        render(
            <MemoryRouter initialEntries={["/settings"]}>
                <DeviceAssociationDrawer
                    open={true}
                    targetIds={[10, 11]}
                    sourcePluralLabel="Recorders"
                    optionLabel="Microphone"
                    optionPluralLabel="Microphones"
                    loadOptions={loadOptions}
                    saveLinks={saveLinks}
                    onClose={onClose}
                />
            </MemoryRouter>,
        )

        await screen.findByLabelText("SharedMic")
        expect(screen.getByRole("checkbox", { name: /PartialMic\. Some selected recorders are linked/i })).toBeInTheDocument()
        expect(screen.queryByLabelText("Notes for SharedMic")).not.toBeInTheDocument()

        // Leave PartialMic untouched, only check UnlinkedMic
        fireEvent.click(screen.getByLabelText("UnlinkedMic"))
        fireEvent.click(screen.getByRole("button", { name: "Save" }))

        await waitFor(() => {
            expect(saveLinks).toHaveBeenCalledWith({
                targetIds: [10, 11],
                addIds: [3],
                removeIds: [],
                notesById: {},
            })
        })
    })
})
