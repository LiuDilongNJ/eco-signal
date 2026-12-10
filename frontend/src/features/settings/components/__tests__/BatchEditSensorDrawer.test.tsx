import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { APP_OVERLAY_ROOT_ID } from "@/providers/StageOverlayContext"
import { camerasApi } from "@/api/endpoints/cameras"
import { fetchLensListAll } from "@/api/endpoints/lenses"
import { fetchMicrophoneListAll, microphonesApi } from "@/api/endpoints/microphones"
import { recordersApi } from "@/api/endpoints/recorders"
import { sensorsApi } from "@/api/endpoints/sensors"
import { BatchEditSensorDrawer } from "../BatchEditSensorDrawer"

vi.mock("@/api/endpoints/sensors", () => ({
    sensorsApi: { batchUpdate: vi.fn() },
}))
vi.mock("@/api/endpoints/recorders", () => ({
    recordersApi: { getOptions: vi.fn().mockResolvedValue({ code: 200, data: [] }) },
}))
vi.mock("@/api/endpoints/microphones", () => ({
    microphonesApi: { getOptions: vi.fn().mockResolvedValue({ code: 200, data: [] }) },
    fetchMicrophoneListAll: vi.fn().mockResolvedValue({ data: [] }),
}))
vi.mock("@/api/endpoints/cameras", () => ({
    camerasApi: {
        list: vi.fn().mockResolvedValue({ code: 200, data: [] }),
        get: vi.fn().mockResolvedValue({ code: 200, data: { lenses: [] } }),
    },
}))
vi.mock("@/api/endpoints/lenses", () => ({
    fetchLensListAll: vi.fn().mockResolvedValue({ data: [] }),
}))

function ensureOverlayRoot() {
    let overlay = document.getElementById(APP_OVERLAY_ROOT_ID)
    if (!overlay) {
        overlay = document.createElement("div")
        overlay.id = APP_OVERLAY_ROOT_ID
        document.body.append(overlay)
    }
    return overlay
}

describe("BatchEditSensorDrawer", () => {
    beforeEach(() => {
        vi.clearAllMocks()
        ensureOverlayRoot()
    })

    it("does not fetch options when closed", () => {
        render(
            <MemoryRouter>
                <BatchEditSensorDrawer open={false} sensorIds={[1]} records={[{ sensor_id: 1, sensor_type: "audio" }]} onClose={vi.fn()} />
            </MemoryRouter>,
        )
        expect(recordersApi.getOptions).not.toHaveBeenCalled()
        expect(microphonesApi.getOptions).not.toHaveBeenCalled()
        expect(camerasApi.list).not.toHaveBeenCalled()
        expect(fetchLensListAll).not.toHaveBeenCalled()
    })

    it("shows audio or photo device selects by uniform type and hides them on mixed selection", async () => {
        const onClose = vi.fn()
        const onSuccess = vi.fn()
        vi.mocked(sensorsApi.batchUpdate).mockResolvedValue({ updated_count: 2 })

        const { rerender } = render(
            <MemoryRouter>
                <BatchEditSensorDrawer
                    open
                    sensorIds={[1, 2]}
                    records={[
                        { sensor_id: 1, sensor_type: "audio", recorder_id: 10, microphone_id: 20 },
                        { sensor_id: 2, sensor_type: "audio", recorder_id: 10, microphone_id: 21 },
                    ]}
                    onClose={onClose}
                    onSuccess={onSuccess}
                />
            </MemoryRouter>,
        )

        expect(screen.getByText("Recorder")).toBeInTheDocument()
        expect(screen.getByText("Microphone")).toBeInTheDocument()
        expect(screen.queryByText("Camera")).not.toBeInTheDocument()

        rerender(
            <MemoryRouter>
                <BatchEditSensorDrawer
                    open
                    sensorIds={[1, 3]}
                    records={[
                        { sensor_id: 1, sensor_type: "audio", description: "d1" },
                        { sensor_id: 3, sensor_type: "photo", description: "d2" },
                    ]}
                    onClose={onClose}
                    onSuccess={onSuccess}
                />
            </MemoryRouter>,
        )

        expect(screen.queryByText("Recorder")).not.toBeInTheDocument()
        expect(screen.queryByText("Camera")).not.toBeInTheDocument()
        expect(screen.getByText(/includes both audio and photo sensors/)).toBeInTheDocument()

        const descBox = screen.getByPlaceholderText("Multiple values (keep unchanged)")
        fireEvent.change(descBox, { target: { value: "Mixed sensor note" } })
        fireEvent.click(screen.getByRole("button", { name: /Apply \(1\)/ }))

        await waitFor(() => {
            expect(sensorsApi.batchUpdate).toHaveBeenCalledWith({
                sensor_ids: [1, 3],
                updates: { description: "Mixed sensor note" },
            })
        })
        expect(fetchMicrophoneListAll).not.toHaveBeenCalledTimes(99)
        expect(onSuccess).toHaveBeenCalledTimes(1)
        expect(onClose).toHaveBeenCalledTimes(1)
    })
})
