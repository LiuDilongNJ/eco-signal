import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest"

import { FederationSettingsTab } from "./FederationSettingsTab"

const { getSettings, updateSettings, syncNodes, generateFederationSecret, mockMessage } = vi.hoisted(() => ({
    getSettings: vi.fn(),
    updateSettings: vi.fn(),
    syncNodes: vi.fn(),
    generateFederationSecret: vi.fn(),
    mockMessage: {
        success: vi.fn(),
        error: vi.fn(),
    },
}))

vi.mock("../../../../api/endpoints/network", () => ({
    networkApi: {
        getSettings,
        updateSettings,
        syncNodes,
        generateFederationSecret,
    },
}))

vi.mock("@/components/storage/StorageMonitor", () => ({
    useStorageMonitor: () => ({
        storage: { filesystems: [] },
        loading: false,
        error: null,
        refresh: vi.fn(),
    }),
}))

vi.mock("@/components/ui", async (importOriginal) => ({
    ...(await importOriginal<typeof import("@/components/ui")>()),
    message: mockMessage,
}))

beforeAll(() => {
    Object.defineProperty(window, "matchMedia", {
        writable: true,
        value: vi.fn().mockImplementation(() => ({
            matches: false,
            addEventListener: vi.fn(),
            removeEventListener: vi.fn(),
        })),
    })
})

const baseSettings = {
    server_name: "Child Node",
    app_url: "https://child.example.org",
    host_url: "https://hub.example.org",
    latitude: 31.23,
    longitude: 121.47,
    shared: true,
    federation_secret: "secret-123",
}

describe("FederationSettingsTab", () => {
    beforeEach(() => {
        vi.clearAllMocks()
        getSettings.mockResolvedValue({ code: 0, message: "success", data: baseSettings })
    })

    it("displays the deployment address as read-only and omits it from saves", async () => {
        updateSettings.mockResolvedValueOnce({ code: 0, data: baseSettings })
        render(<FederationSettingsTab />)
        const address = await screen.findByDisplayValue(baseSettings.app_url)
        expect(address).toHaveAttribute("readonly")
        expect(address).not.toHaveAttribute("aria-required")
        fireEvent.click(screen.getByRole("button", { name: "Save" }))
        await waitFor(() => expect(updateSettings).toHaveBeenCalledOnce())
        const { app_url: _address, ...editable } = baseSettings
        expect(updateSettings).toHaveBeenCalledWith(editable)
    })

    it("allows copying the read-only App URL", async () => {
        const user = userEvent.setup()
        render(<FederationSettingsTab />)
        const address = await screen.findByDisplayValue(baseSettings.app_url)
        expect(address).toBeEnabled()
        await user.click(address)
        await user.keyboard("{Control>}a{/Control}")
        await user.copy()
        expect(await navigator.clipboard.readText()).toBe(baseSettings.app_url)
    })

    it("explains child registration on Save focus", async () => {
        render(<FederationSettingsTab />)
        await screen.findByDisplayValue(baseSettings.host_url)
        fireEvent.focus(screen.getByRole("button", { name: "Save" }))
        expect(await screen.findByRole("tooltip")).toHaveTextContent(
            "Save settings, register this node with the hub, and refresh the map.",
        )
    })

    it("updates Save help for an unsaved hub configuration without hiding Sync now", async () => {
        render(<FederationSettingsTab />)
        fireEvent.change(await screen.findByDisplayValue(baseSettings.host_url), { target: { value: "" } })
        fireEvent.focus(screen.getByRole("button", { name: "Save" }))
        expect(await screen.findByRole("tooltip")).toHaveTextContent("Save federation settings for this hub.")
        expect(screen.getByRole("button", { name: "Sync now" })).toBeInTheDocument()
    })

    it("explains on hover that Sync now does not save edits", async () => {
        render(<FederationSettingsTab />)
        fireEvent.mouseEnter(await screen.findByRole("button", { name: "Sync now" }))
        expect(await screen.findByRole("tooltip", {}, { timeout: 2500 })).toHaveTextContent(
            "Register this node with the hub and refresh the map using saved settings. Unsaved edits are ignored.",
        )
        expect(syncNodes).not.toHaveBeenCalled()
        expect(updateSettings).not.toHaveBeenCalled()
    })

    it("shows standard success toast and hides Sync now when saving a hub node", async () => {
        const hubSettings = { ...baseSettings, host_url: "" }
        getSettings.mockResolvedValueOnce({ code: 0, message: "success", data: hubSettings })
        updateSettings.mockResolvedValueOnce({
            code: 0,
            message: "success",
            data: { ...hubSettings, registration: { status: "skipped", error: null } },
        })

        render(<FederationSettingsTab />)
        await screen.findByDisplayValue("Child Node")
        expect(screen.queryByRole("button", { name: "Sync now" })).not.toBeInTheDocument()

        fireEvent.click(screen.getByRole("button", { name: "Save" }))

        await waitFor(() => {
            expect(mockMessage.success).toHaveBeenCalledWith("Federation settings saved")
        })
        expect(mockMessage.error).not.toHaveBeenCalled()
        expect(
            screen.queryByText("Settings saved locally, but registration with the hub failed"),
        ).not.toBeInTheDocument()
    })

    it("shows Saving... state while save is in flight and hub sync success toast on completion", async () => {
        let resolveSave!: (value: unknown) => void
        updateSettings.mockImplementationOnce(
            () =>
                new Promise((resolve) => {
                    resolveSave = resolve
                }),
        )

        render(<FederationSettingsTab />)
        await screen.findByDisplayValue("Child Node")

        fireEvent.click(screen.getByRole("button", { name: "Save" }))

        const savingBtn = await screen.findByRole("button", { name: "Saving..." })
        expect(savingBtn).toBeDisabled()
        expect(screen.getByRole("button", { name: "Sync now" })).toBeDisabled()

        resolveSave({
            code: 0,
            message: "success",
            data: { ...baseSettings, registration: { status: "succeeded", error: null } },
        })

        await waitFor(() => {
            expect(mockMessage.success).toHaveBeenCalledWith(
                "Federation settings saved and synced with hub",
            )
        })
        expect(screen.getByRole("button", { name: "Save" })).not.toBeDisabled()
        expect(mockMessage.error).not.toHaveBeenCalled()
    })

    it("shows concise error toast and persistent alert banner when hub registration fails, and clears on retry", async () => {
        const errorDetail =
            "Hub rejected registration (HTTP 401): Invalid or missing federation signature"
        updateSettings
            .mockResolvedValueOnce({
                code: 0,
                message: "Settings saved locally, but hub registration failed",
                data: {
                    ...baseSettings,
                    shared: false,
                    registration: { status: "failed", error: errorDetail },
                },
            })
            .mockResolvedValueOnce({
                code: 0,
                message: "success",
                data: {
                    ...baseSettings,
                    shared: false,
                    registration: { status: "succeeded", error: null },
                },
            })

        render(<FederationSettingsTab />)
        await screen.findByDisplayValue("Child Node")

        fireEvent.click(screen.getByRole("button", { name: "Save" }))

        await waitFor(() => {
            expect(mockMessage.error).toHaveBeenCalledWith(
                "Settings saved locally, but hub registration failed",
            )
        })
        expect(mockMessage.success).not.toHaveBeenCalled()
        expect(
            screen.getByText("Settings saved locally, but registration with the hub failed"),
        ).toBeInTheDocument()
        expect(screen.getByText(errorDetail)).toBeInTheDocument()

        fireEvent.click(screen.getByRole("button", { name: "Save" }))

        await waitFor(() => {
            expect(mockMessage.success).toHaveBeenCalledWith(
                "Federation settings saved and synced with hub",
            )
        })
        expect(
            screen.queryByText("Settings saved locally, but registration with the hub failed"),
        ).not.toBeInTheDocument()
    })

    it("supports manual Sync now for child nodes and surfaces sync errors", async () => {
        const syncError = "Hub unreachable at https://hub.example.org/api/v1/network-nodes: refused"
        syncNodes
            .mockResolvedValueOnce({
                code: 0,
                message: "Failed to sync nodes from hub",
                data: { synced: 0, message: syncError, ok: false },
            })
            .mockResolvedValueOnce({
                code: 0,
                message: "success",
                data: { synced: 2, message: "ok", ok: true },
            })

        render(<FederationSettingsTab />)
        await screen.findByDisplayValue("Child Node")

        fireEvent.click(screen.getByRole("button", { name: "Sync now" }))

        await waitFor(() => {
            expect(mockMessage.error).toHaveBeenCalledWith("Failed to sync nodes from the hub")
        })
        expect(screen.getByRole("alert")).toHaveTextContent("Failed to sync nodes from the hub")
        expect(screen.getByRole("alert")).toHaveTextContent(syncError)

        fireEvent.click(screen.getByRole("button", { name: "Sync now" }))

        await waitFor(() => {
            expect(mockMessage.success).toHaveBeenCalledWith("Synced 2 remote nodes from hub")
        })
        expect(screen.queryByRole("alert")).not.toBeInTheDocument()
    })
})
