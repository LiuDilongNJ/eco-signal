import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { useProjectStore } from "../../../stores/useProjectStore"
import { CollectionsPage } from "../../data/pages/CollectionsPage"
import { CreatorSelect } from "../CreatorSelect"
import { EditMediaDrawer } from "../EditMediaDrawer"
import { PhotoMediaDrawer } from "../UploadPhotoDrawer"
import { BatchEditMediaDrawer } from "../BatchEditMediaDrawer"
import { buildMediaUpdatePayload } from "../mediaForm"

const api = vi.hoisted(() => ({
    getCollection: vi.fn(), getCreatorOptions: vi.fn(), getSpheres: vi.fn(),
    getCollectionTaxons: vi.fn(), setCollectionTaxons: vi.fn(), updateCollection: vi.fn(),
    batchUpdate: vi.fn(), getMediaDetail: vi.fn(), updateMedia: vi.fn(), getMe: vi.fn(),
}))
vi.mock("@/api/endpoints/collections", () => ({ collectionsApi: api }))
vi.mock("@/api/endpoints/media", () => ({ mediaApi: api }))
vi.mock("@/api/endpoints/users", () => ({ usersApi: api }))
vi.mock("@/hooks/usePermissions", () => ({ usePermissions: () => ({ can: () => true }) }))
vi.mock("../../data/DataPageLayout", () => ({
    DataPageLayout: ({ onEditCustom }: { onEditCustom: (keys: number[], rows: object[]) => void }) => {
        const rows = [
            { collection_id: 3, creator_id: 8, creator_name: "Alice" },
            { collection_id: 4, creator_id: 9, creator_name: "Ben" },
        ]
        return <>
            <button onClick={() => onEditCustom([3], rows)}>Single</button>
            <button onClick={() => onEditCustom([3, 4], rows)}>Batch</button>
        </>
    },
}))

const users = [{ user_id: 10, name: "Carol" }]
const original = { creator_id: 8, creator_name: "Alice" }

async function chooseCarol() {
    const field = screen.getByRole("combobox", { name: "Creator" })
    await waitFor(() => expect(field).toBeEnabled())
    fireEvent.mouseDown(field)
    fireEvent.change(field, { target: { value: "Car" } })
    fireEvent.click(await screen.findByTitle("Carol"))
}

beforeEach(() => {
    vi.resetAllMocks()
    useProjectStore.setState({ currentProjectId: 15, fetchCollectionOptions: vi.fn() })
    api.getCollection.mockResolvedValue({ code: 0, data: { collection_id: 3, name: "Lake", ...original } })
    api.getCreatorOptions.mockResolvedValue(users)
    api.getSpheres.mockResolvedValue({ data: [] })
    api.getMe.mockResolvedValue({ code: 0, data: { name: "Carol" } })
    api.getCollectionTaxons.mockResolvedValue({ code: 0, data: [{ col_taxon_id: "A", cached_name: "Aves" }] })
    api.updateCollection.mockResolvedValue({ code: 0 })
    api.batchUpdate.mockResolvedValue({ updated_count: 2 })
    api.updateMedia.mockResolvedValue({ code: 0 })
})

afterEach(() => {
    cleanup()
    useProjectStore.setState(useProjectStore.getInitialState())
})

describe("Collection creator selection", () => {
    it("uses the selected project and leaves existing taxa untouched", async () => {
        render(<MemoryRouter><CollectionsPage /></MemoryRouter>)
        fireEvent.click(screen.getByText("Single"))
        expect(await screen.findByText("Alice")).toBeInTheDocument()
        expect(await screen.findByText("Aves")).toBeInTheDocument()
        expect(api.getCreatorOptions).toHaveBeenCalledWith("3", 15)
        await chooseCarol()
        fireEvent.click(screen.getByRole("button", { name: "Save" }))
        await waitFor(() => expect(api.updateCollection).toHaveBeenCalledWith(3, expect.objectContaining({ creator_id: 10 }), 15))
        expect(api.setCollectionTaxons).not.toHaveBeenCalled()
    })

    it("keeps an unavailable original creator when the options request fails", async () => {
        api.getCreatorOptions.mockRejectedValue(new Error("Unavailable"))
        render(<MemoryRouter><CollectionsPage /></MemoryRouter>)
        fireEvent.click(screen.getByText("Single"))
        expect(await screen.findByText("Alice")).toBeInTheDocument()
        expect(screen.getByRole("combobox", { name: "Creator" })).toBeDisabled()
        fireEvent.change(screen.getByDisplayValue("Lake"), { target: { value: "Forest" } })
        fireEvent.click(screen.getByRole("button", { name: "Save" }))
        await waitFor(() => expect(api.updateCollection).toHaveBeenCalled())
        expect(api.updateCollection.mock.calls[0]?.[1]).not.toHaveProperty("creator_id")
    })

    it("resets a mixed batch and submits the common replacement across projects", async () => {
        useProjectStore.setState({ dataPageNavFilters: { collection: "all" } })
        render(<MemoryRouter><CollectionsPage /></MemoryRouter>)
        fireEvent.click(screen.getByText("Batch"))
        expect(await screen.findByText("Multiple values (keep unchanged)")).toBeInTheDocument()
        expect(api.getCreatorOptions).toHaveBeenCalledWith("3,4", undefined)
        await chooseCarol()
        fireEvent.click(screen.getByTitle('Revert "Creator" to unchanged'))
        expect(screen.getByRole("button", { name: "Apply (0)" })).toBeDisabled()
        await chooseCarol()
        fireEvent.click(screen.getByRole("button", { name: "Apply (1)" }))
        await waitFor(() => expect(api.batchUpdate).toHaveBeenCalledWith({
            collection_ids: [3, 4], updates: { creator_id: 10 },
        }, undefined))
    })

    it("disambiguates a duplicate name and disables the original out-of-scope user", async () => {
        render(<CreatorSelect users={users} currentId={7} currentName="Carol" value={7} />)
        expect(screen.getByText("Carol (#7)")).toBeInTheDocument()
        fireEvent.mouseDown(screen.getByRole("combobox", { name: "Creator" }))
        expect(await screen.findByTitle("Carol (#10)")).toBeInTheDocument()
        expect(document.querySelector(".ant-select-item-option-disabled")).toHaveTextContent("Carol (#7)")
        expect(screen.getByText("Current only")).toBeInTheDocument()
    })

    it("shows an ID for a missing name while loading", () => {
        render(<CreatorSelect users={[]} currentId={7} value={7} loading />)
        expect(screen.getByText("#7")).toBeInTheDocument()
    })
})

describe("Media creator selection", () => {
    it.each(["audio", "photo"])("preserves the current %s creator on an unrelated edit", async (kind) => {
        api.getMediaDetail.mockResolvedValue({ data: {
            media_id: 1, media_type: kind, name: "Lake", date_time: "2026-12-10 10:00:00",
            sensor_id: 1, audio_setting: { recording_gain_db: 5 }, uploader_name: "Ben", ...original,
        } })
        const props = { open: true, mediaId: 1, projectId: 15, userOptions: users, onClose: vi.fn() }
        render(<MemoryRouter>{kind === "audio" ? <EditMediaDrawer {...props} /> :
            <PhotoMediaDrawer {...props} mode="edit" sites={[]} licenses={[]} sensors={[]} />}</MemoryRouter>)
        expect(await screen.findByText("Alice")).toBeInTheDocument()
        expect(screen.getByDisplayValue("Ben")).toBeDisabled()
        fireEvent.change(screen.getByDisplayValue("Lake"), { target: { value: "Forest" } })
        fireEvent.click(screen.getByRole("button", { name: "Save" }))
        await waitFor(() => expect(api.updateMedia).toHaveBeenCalled())
        const payload = api.updateMedia.mock.calls[0]?.[2]
        expect(payload.name).toBe("Forest")
        expect(payload).not.toHaveProperty("creator_id")
        expect(payload).not.toHaveProperty("uploader_id")
    })

    it("keeps the original name visible and replaces only the creator in a batch", async () => {
        render(<MemoryRouter><BatchEditMediaDrawer open mediaType="photo" projectId={15}
            mediaIds={[1, 2]} records={[original, original]} userOptions={users} onClose={vi.fn()} /></MemoryRouter>)
        expect(await screen.findByText("Alice")).toBeInTheDocument()
        await chooseCarol()
        fireEvent.click(screen.getByRole("button", { name: "Apply (1)" }))
        await waitFor(() => expect(api.batchUpdate).toHaveBeenCalledWith(15, {
            media_ids: [1, 2], updates: { creator_id: 10 },
        }))
    })

    it("sends null only for an explicit clear of the original creator", () => {
        expect(buildMediaUpdatePayload({ creator_id: null }, "photo", 8)).toHaveProperty("creator_id", null)
        expect(buildMediaUpdatePayload({ creator_id: 10 }, "audio", 8)).toHaveProperty("creator_id", 10)
        expect(buildMediaUpdatePayload({}, "audio", 8)).not.toHaveProperty("creator_id")
        expect(buildMediaUpdatePayload({}, "metadata", null)).not.toHaveProperty("creator_id")
    })
})
