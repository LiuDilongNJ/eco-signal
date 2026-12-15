import { act, fireEvent, render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter } from "react-router-dom"
import { afterEach, describe, expect, it, vi } from "vitest"

import { ApiError } from "@/api/client"

import {
    collectionBundleExportsApi,
    type CollectionBundleExport,
} from "@/api/endpoints/collectionBundleExports"
import { dataImportsApi, type DataImportStatus } from "@/api/endpoints/dataImports"
import { APP_OVERLAY_ROOT_ID } from "@/providers/StageOverlayContext"
import { downloadFileFromUrl } from "@/utils/download"
import { ExportBundleDrawer, ImportBundleDrawer, formatBundleCounts } from "./CollectionBundleDrawers"

function addOverlayRoot() {
    const overlay = document.createElement("div")
    overlay.id = APP_OVERLAY_ROOT_ID
    document.body.append(overlay)
    return overlay
}

vi.mock("@/api/endpoints/dataImports", () => ({
    dataImportsApi: {
        create: vi.fn(),
        uploadChunk: vi.fn(),
        getStatus: vi.fn(),
    },
}))

vi.mock("@/api/endpoints/collectionBundleExports", () => ({
    collectionBundleExportsApi: {
        create: vi.fn(),
        list: vi.fn(),
        get: vi.fn(),
        createDownloadTicket: vi.fn(),
        getDownloadUrl: vi.fn(
            (exportId: string, ticket: string) =>
                `/api/v1/collection-bundle-exports/${exportId}/file?ticket=${encodeURIComponent(ticket)}`
        ),
    },
}))

vi.mock("@/utils/download", () => ({
    downloadFileFromUrl: vi.fn(),
}))

function buildStatus(status: string, overrides: Partial<DataImportStatus> = {}): DataImportStatus {
    return {
        batch_id: "batch-poll",
        project_id: 1,
        uploader_id: 1,
        file_upload_id: 1,
        queue_id: 11,
        status,
        error: null,
        summary_json:
            status === "completed"
                ? {
                    project_id: 1,
                    collection_id: 10,
                    collection_uuid: "col-uuid-poll",
                    signature_verified: true,
                    checksum_verified: true,
                    created_counts: {
                        collections: 1,
                        project_links: 1,
                        sites: 0,
                        site_links: 0,
                        media: 0,
                        audio: 0,
                        photos: 0,
                        media_files: 0,
                        media_links: 0,
                        previews: 0,
                        annotations: 0,
                        reviews: 0,
                        labels: 0,
                        label_links: 0,
                        taxa: 0,
                        sensors: 0,
                        devices: 0,
                        sound_classifications: 0,
                    },
                    skipped_counts: {
                        collections: 0,
                        project_links: 0,
                        sites: 0,
                        site_links: 0,
                        media: 0,
                        audio: 0,
                        photos: 0,
                        media_files: 0,
                        media_links: 0,
                        previews: 0,
                        annotations: 0,
                        reviews: 0,
                        labels: 0,
                        label_links: 0,
                        taxa: 0,
                        sensors: 0,
                        devices: 0,
                        sound_classifications: 0,
                    },
                    conflicts: [],
                    warnings: [],
                }
                : null,
        cleanup_after: null,
        creation_date: "2026-12-11 12:30:00",
        update_date: "2026-12-11 12:37:00",
        ...overrides,
    }
}

afterEach(() => {
    vi.useRealTimers()
    Object.defineProperty(document, "visibilityState", { configurable: true, value: "visible" })
})

describe("ImportCollectionBundleDrawer verification & skip alerts", () => {
    it("renders drawer and file selector", () => {
        const overlay = addOverlayRoot()
        render(
            <MemoryRouter>
                <ImportBundleDrawer
                    open
                    projectId={1}
                    onClose={vi.fn()}
                    onImported={vi.fn()}
                />
            </MemoryRouter>
        )

        expect(screen.getByText("Import Bundle")).toBeInTheDocument()
        expect(screen.getByText("Select ZIP Bundle")).toBeInTheDocument()
        overlay.remove()
    })

    it("cancels import when Cancel is clicked on confirmation dialog", async () => {
        const overlay = addOverlayRoot()
        vi.mocked(dataImportsApi.create).mockClear()

        render(
            <MemoryRouter>
                <ImportBundleDrawer
                    open
                    projectId={1}
                    onClose={vi.fn()}
                    onImported={vi.fn()}
                />
            </MemoryRouter>
        )

        const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement
        const file = new File(["test-zip-content"], "test-bundle.zip", {
            type: "application/zip",
        })
        fireEvent.change(fileInput, { target: { files: [file] } })

        const importButton = screen.getByRole("button", { name: /^import$/i })
        await userEvent.click(importButton)

        // Confirmation dialog appears
        expect(screen.getByText("Import Collection Bundle?")).toBeInTheDocument()
        expect(screen.getByText(/If this bundle is from an external or unsigned source/i)).toBeInTheDocument()

        // Click Cancel
        const cancelButton = screen.getByRole("button", { name: "Cancel" })
        await userEvent.click(cancelButton)

        expect(dataImportsApi.create).not.toHaveBeenCalled()
        overlay.remove()
    })

    it("displays 'Federation Verified' when signature_verified is true after confirmation", async () => {
        const overlay = addOverlayRoot()
        const mockStatus: DataImportStatus = {
            batch_id: "batch-1",
            project_id: 1,
            uploader_id: 1,
            file_upload_id: 1,
            status: "completed",
            error: null,
            summary_json: {
                project_id: 1,
                collection_id: 10,
                collection_uuid: "col-uuid-1",
                signature_verified: true,
                checksum_verified: true,
                created_counts: {
                    collections: 1,
                    project_links: 1,
                    sites: 1,
                    site_links: 1,
                    media: 2,
                    audio: 2,
                    photos: 0,
                    media_files: 2,
                    media_links: 2,
                    previews: 2,
                    annotations: 0,
                    reviews: 0,
                    labels: 0,
                    label_links: 0,
                    taxa: 0,
                    sensors: 0,
                    devices: 0,
                    sound_classifications: 0,
                },
                skipped_counts: {
                    collections: 0,
                    project_links: 0,
                    sites: 0,
                    site_links: 0,
                    media: 0,
                    audio: 0,
                    photos: 0,
                    media_files: 0,
                    media_links: 0,
                    previews: 0,
                    annotations: 0,
                    reviews: 0,
                    labels: 0,
                    label_links: 0,
                    taxa: 0,
                    sensors: 0,
                    devices: 0,
                    sound_classifications: 0,
                },
                conflicts: [],
                warnings: [],
            },
            queue_id: 123,
            cleanup_after: null,
            creation_date: "2026-09-20 12:00:00",
            update_date: "2026-09-20 12:00:00",
        }

        vi.mocked(dataImportsApi.create).mockResolvedValueOnce({
            data: { batch_id: "batch-1" },
        } as any)
        vi.mocked(dataImportsApi.uploadChunk).mockResolvedValue({
            data: {},
        } as any)
        vi.mocked(dataImportsApi.getStatus).mockResolvedValueOnce({
            data: mockStatus,
        } as any)

        render(
            <MemoryRouter>
                <ImportBundleDrawer
                    open
                    projectId={1}
                    onClose={vi.fn()}
                    onImported={vi.fn()}
                />
            </MemoryRouter>
        )

        const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement
        const file = new File(["test-zip-content"], "test-bundle.zip", {
            type: "application/zip",
        })
        fireEvent.change(fileInput, { target: { files: [file] } })

        const importButton = screen.getByRole("button", { name: /^import$/i })
        expect(importButton).toBeEnabled()
        await userEvent.click(importButton)

        // Confirm in dialog
        const confirmButton = screen.getByRole("button", { name: "Confirm & Import" })
        expect(confirmButton).toBeInTheDocument()
        await userEvent.click(confirmButton)

        await waitFor(() => {
            expect(screen.getByText("Federation Verified")).toBeInTheDocument()
        })
        expect(screen.queryByText(/already exist in this database/i)).not.toBeInTheDocument()
        expect(dataImportsApi.create).toHaveBeenCalledWith(1, file.size)

        overlay.remove()
    })

    it("displays 'Checksums Verified (Unsigned)' and duplicate skip alert when items already exist", async () => {
        const overlay = addOverlayRoot()
        const mockStatus: DataImportStatus = {
            batch_id: "batch-2",
            project_id: 1,
            uploader_id: 1,
            file_upload_id: 2,
            status: "completed",
            error: null,
            summary_json: {
                project_id: 1,
                collection_id: 10,
                collection_uuid: "col-uuid-1",
                signature_verified: false,
                checksum_verified: true,
                created_counts: {
                    collections: 0,
                    project_links: 0,
                    sites: 0,
                    site_links: 0,
                    media: 0,
                    audio: 0,
                    photos: 0,
                    media_files: 0,
                    media_links: 0,
                    previews: 0,
                    annotations: 0,
                    reviews: 0,
                    labels: 0,
                    label_links: 0,
                    taxa: 0,
                    sensors: 0,
                    devices: 0,
                    sound_classifications: 0,
                },
                skipped_counts: {
                    collections: 1,
                    project_links: 1,
                    sites: 1,
                    site_links: 1,
                    media: 2,
                    audio: 2,
                    photos: 0,
                    media_files: 2,
                    media_links: 2,
                    previews: 0,
                    annotations: 1,
                    reviews: 0,
                    labels: 0,
                    label_links: 0,
                    taxa: 0,
                    sensors: 0,
                    devices: 0,
                    sound_classifications: 0,
                },
                conflicts: [],
                warnings: [
                    {
                        resource_type: "collection",
                        identifier: "col-uuid-1",
                        message: "Collection 'Test' already exists in this database; existing collection was reused.",
                    },
                    {
                        resource_type: "media",
                        identifier: "",
                        message: "2 media item(s) already exist in this database and were skipped to prevent duplicate records.",
                    },
                ],
            },
            queue_id: 124,
            cleanup_after: null,
            creation_date: "2026-09-20 12:05:00",
            update_date: "2026-09-20 12:05:00",
        }

        vi.mocked(dataImportsApi.create).mockResolvedValueOnce({
            data: { batch_id: "batch-2" },
        } as any)
        vi.mocked(dataImportsApi.uploadChunk).mockResolvedValue({
            data: {},
        } as any)
        vi.mocked(dataImportsApi.getStatus).mockResolvedValueOnce({
            data: mockStatus,
        } as any)

        render(
            <MemoryRouter>
                <ImportBundleDrawer
                    open
                    projectId={1}
                    onClose={vi.fn()}
                    onImported={vi.fn()}
                />
            </MemoryRouter>
        )

        const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement
        const file = new File(["test-zip-content"], "duplicate-bundle.zip", {
            type: "application/zip",
        })
        fireEvent.change(fileInput, { target: { files: [file] } })

        const importButton = screen.getByRole("button", { name: /^import$/i })
        await userEvent.click(importButton)

        const confirmButton = screen.getByRole("button", { name: "Confirm & Import" })
        await userEvent.click(confirmButton)

        await waitFor(() => {
            expect(screen.getByText("Checksums Verified (Unsigned)")).toBeInTheDocument()
        })
        expect(screen.getByText("All bundle items already exist in this database")).toBeInTheDocument()
        expect(
            screen.getByText(/All collections, sites, media, and annotations in this bundle already exist in the target database/i)
        ).toBeInTheDocument()

        overlay.remove()
    })

    it("surfaces insufficient storage errors without uploading chunks", async () => {
        const overlay = addOverlayRoot()
        vi.mocked(dataImportsApi.create).mockReset()
        vi.mocked(dataImportsApi.uploadChunk).mockReset()
        vi.mocked(dataImportsApi.create).mockRejectedValueOnce(
            new Error("Insufficient disk space for collection bundle import: requires 41.0 GB, only 15.0 GB available.")
        )

        render(
            <MemoryRouter>
                <ImportBundleDrawer
                    open
                    projectId={1}
                    onClose={vi.fn()}
                    onImported={vi.fn()}
                />
            </MemoryRouter>
        )

        const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement
        const file = new File(["test-zip-content"], "oversized-bundle.zip", {
            type: "application/zip",
        })
        fireEvent.change(fileInput, { target: { files: [file] } })

        await userEvent.click(screen.getByRole("button", { name: /^import$/i }))
        await userEvent.click(screen.getByRole("button", { name: "Confirm & Import" }))

        await waitFor(() => {
            expect(
                screen.getByText(/Insufficient disk space for collection bundle import/i)
            ).toBeInTheDocument()
        })
        expect(dataImportsApi.create).toHaveBeenCalledWith(1, file.size)
        expect(dataImportsApi.uploadChunk).not.toHaveBeenCalled()

        overlay.remove()
    })

    it("does not poll getStatus while chunk upload is still in progress", async () => {
        const overlay = addOverlayRoot()
        vi.mocked(dataImportsApi.create).mockReset()
        vi.mocked(dataImportsApi.uploadChunk).mockReset()
        vi.mocked(dataImportsApi.getStatus).mockReset()

        let resolveChunk!: (value: unknown) => void
        let resolveStatus!: (value: unknown) => void
        vi.mocked(dataImportsApi.create).mockResolvedValueOnce({
            data: { batch_id: "batch-upload" },
        } as any)
        vi.mocked(dataImportsApi.uploadChunk).mockReturnValueOnce(
            new Promise((resolve) => {
                resolveChunk = resolve
            }) as any
        )
        vi.mocked(dataImportsApi.getStatus).mockReturnValueOnce(
            new Promise((resolve) => {
                resolveStatus = resolve
            }) as any
        )

        render(
            <MemoryRouter>
                <ImportBundleDrawer
                    open
                    projectId={1}
                    onClose={vi.fn()}
                    onImported={vi.fn()}
                />
            </MemoryRouter>
        )

        const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement
        const file = new File(["test-zip-content"], "upload.zip", { type: "application/zip" })
        fireEvent.change(fileInput, { target: { files: [file] } })
        fireEvent.click(screen.getByRole("button", { name: /^import$/i }))
        fireEvent.click(screen.getByRole("button", { name: "Confirm & Import" }))

        await waitFor(() => {
            expect(dataImportsApi.uploadChunk).toHaveBeenCalledTimes(1)
        })
        expect(dataImportsApi.getStatus).not.toHaveBeenCalled()

        await act(async () => {
            resolveChunk({ data: {} })
        })

        // Keep Reset and Import disabled while waiting for the first getStatus response.
        await waitFor(() => {
            expect(dataImportsApi.getStatus).toHaveBeenCalledTimes(1)
        })
        expect(screen.getByRole("button", { name: /^import$/i })).toBeDisabled()
        expect(screen.getByRole("button", { name: /^reset$/i })).toBeDisabled()

        await act(async () => {
            resolveStatus({ data: buildStatus("completed", { batch_id: "batch-upload" }) })
        })

        await waitFor(() => {
            expect(screen.getByText("completed")).toBeInTheDocument()
        })

        overlay.remove()
    })

    it("retries transient polling errors with backoff and transitions to completed", async () => {
        const overlay = addOverlayRoot()
        vi.useFakeTimers()
        vi.mocked(dataImportsApi.create).mockReset()
        vi.mocked(dataImportsApi.uploadChunk).mockReset()
        vi.mocked(dataImportsApi.getStatus).mockReset()

        vi.mocked(dataImportsApi.create).mockResolvedValueOnce({
            data: { batch_id: "batch-retry" },
        } as any)
        vi.mocked(dataImportsApi.uploadChunk).mockResolvedValue({ data: {} } as any)
        vi.mocked(dataImportsApi.getStatus)
            .mockResolvedValueOnce({ data: buildStatus("running", { batch_id: "batch-retry" }) } as any)
            .mockRejectedValueOnce(new ApiError(502, "Bad Gateway"))
            .mockResolvedValueOnce({ data: buildStatus("completed", { batch_id: "batch-retry" }) } as any)

        const onImported = vi.fn()
        render(
            <MemoryRouter>
                <ImportBundleDrawer
                    open
                    projectId={1}
                    onClose={vi.fn()}
                    onImported={onImported}
                />
            </MemoryRouter>
        )

        const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement
        const file = new File(["test-zip-content"], "retry.zip", { type: "application/zip" })
        fireEvent.change(fileInput, { target: { files: [file] } })
        fireEvent.click(screen.getByRole("button", { name: /^import$/i }))
        fireEvent.click(screen.getByRole("button", { name: "Confirm & Import" }))

        await act(async () => {
            await Promise.resolve()
        })
        expect(screen.getByText("running")).toBeInTheDocument()

        await act(async () => {
            await vi.advanceTimersByTimeAsync(2000)
        })
        expect(
            screen.getByText(/Temporary connection issue \(API Error: 502 Bad Gateway\)\. Retrying automatically…/i)
        ).toBeInTheDocument()

        // First retry uses 4s exponential backoff (2s * 2^1)
        await act(async () => {
            await vi.advanceTimersByTimeAsync(4000)
        })

        expect(screen.getByText("completed")).toBeInTheDocument()
        expect(screen.getByText("Federation Verified")).toBeInTheDocument()
        expect(screen.queryByText(/Retrying automatically/i)).not.toBeInTheDocument()
        expect(onImported).toHaveBeenCalledTimes(1)

        overlay.remove()
    })

    it("stops polling on terminal HTTP error such as 404", async () => {
        const overlay = addOverlayRoot()
        vi.useFakeTimers()
        vi.mocked(dataImportsApi.create).mockReset()
        vi.mocked(dataImportsApi.uploadChunk).mockReset()
        vi.mocked(dataImportsApi.getStatus).mockReset()

        vi.mocked(dataImportsApi.create).mockResolvedValueOnce({
            data: { batch_id: "batch-404" },
        } as any)
        vi.mocked(dataImportsApi.uploadChunk).mockResolvedValue({ data: {} } as any)
        vi.mocked(dataImportsApi.getStatus).mockRejectedValueOnce(
            new ApiError(404, "Not Found", { detail: "Data import not found" })
        )

        render(
            <MemoryRouter>
                <ImportBundleDrawer
                    open
                    projectId={1}
                    onClose={vi.fn()}
                    onImported={vi.fn()}
                />
            </MemoryRouter>
        )

        const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement
        const file = new File(["test-zip-content"], "missing.zip", { type: "application/zip" })
        fireEvent.change(fileInput, { target: { files: [file] } })
        fireEvent.click(screen.getByRole("button", { name: /^import$/i }))
        fireEvent.click(screen.getByRole("button", { name: "Confirm & Import" }))

        await act(async () => {
            await Promise.resolve()
        })
        expect(screen.getByText("Data import not found")).toBeInTheDocument()

        await act(async () => {
            await vi.advanceTimersByTimeAsync(20000)
        })
        expect(dataImportsApi.getStatus).toHaveBeenCalledTimes(1)

        overlay.remove()
    })

    it("does not interrupt polling when onImported identity changes and refreshes on visibilitychange", async () => {
        const overlay = addOverlayRoot()
        vi.useFakeTimers()
        vi.mocked(dataImportsApi.create).mockReset()
        vi.mocked(dataImportsApi.uploadChunk).mockReset()
        vi.mocked(dataImportsApi.getStatus).mockReset()

        vi.mocked(dataImportsApi.create).mockResolvedValueOnce({
            data: { batch_id: "batch-vis" },
        } as any)
        vi.mocked(dataImportsApi.uploadChunk).mockResolvedValue({ data: {} } as any)
        vi.mocked(dataImportsApi.getStatus)
            .mockResolvedValueOnce({ data: buildStatus("running", { batch_id: "batch-vis" }) } as any)
            .mockResolvedValueOnce({ data: buildStatus("completed", { batch_id: "batch-vis" }) } as any)

        const firstOnImported = vi.fn()
        const secondOnImported = vi.fn()
        const { rerender } = render(
            <MemoryRouter>
                <ImportBundleDrawer
                    open
                    projectId={1}
                    onClose={vi.fn()}
                    onImported={firstOnImported}
                />
            </MemoryRouter>
        )

        const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement
        const file = new File(["test-zip-content"], "vis.zip", { type: "application/zip" })
        fireEvent.change(fileInput, { target: { files: [file] } })
        fireEvent.click(screen.getByRole("button", { name: /^import$/i }))
        fireEvent.click(screen.getByRole("button", { name: "Confirm & Import" }))

        await act(async () => {
            await Promise.resolve()
        })
        expect(dataImportsApi.getStatus).toHaveBeenCalledTimes(1)

        // Changing onImported prop must not restart polling.
        rerender(
            <MemoryRouter>
                <ImportBundleDrawer
                    open
                    projectId={1}
                    onClose={vi.fn()}
                    onImported={secondOnImported}
                />
            </MemoryRouter>
        )
        expect(dataImportsApi.getStatus).toHaveBeenCalledTimes(1)

        // Returning to visible tab immediately triggers status check without waiting 2s.
        Object.defineProperty(document, "visibilityState", { configurable: true, value: "visible" })
        await act(async () => {
            fireEvent(document, new Event("visibilitychange"))
            await Promise.resolve()
        })

        expect(dataImportsApi.getStatus).toHaveBeenCalledTimes(2)
        expect(screen.getByText("completed")).toBeInTheDocument()
        expect(firstOnImported).not.toHaveBeenCalled()
        expect(secondOnImported).toHaveBeenCalledTimes(1)

        overlay.remove()
    })
})

describe("ExportBundleDrawer", () => {
    it("loads and displays recent exports on drawer open", async () => {
        const overlay = addOverlayRoot()
        const mockExports: CollectionBundleExport[] = [
            {
                export_id: "export-uuid-1",
                project_id: 1,
                collection_id: 10,
                queue_id: 88,
                status: "completed",
                filename: "collection-10.zip",
                size_b: 1024 * 1024 * 5,
                counts: { media: 10, sites: 2 },
                warnings: null,
                error: null,
                creation_date: "2026-09-20 10:00:00",
                completion_date: "2026-09-20 10:02:00",
                expires_at: "2026-09-21 10:02:00",
            },
        ]
        vi.mocked(collectionBundleExportsApi.list).mockResolvedValueOnce({
            code: 200,
            message: "Success",
            data: mockExports,
        })

        render(
            <MemoryRouter>
                <ExportBundleDrawer
                    open
                    projectId={1}
                    collection={{ collection_id: 10, name: "Test Collection" }}
                    onClose={vi.fn()}
                />
            </MemoryRouter>
        )

        expect(screen.getByRole("button", { name: "Export Bundle" })).toBeInTheDocument()
        expect(
            screen.getByText("An offline bundle includes media, sites, annotations, reviews, and labels.")
        ).toBeInTheDocument()
        await waitFor(() => {
            expect(screen.getByText("collection-10.zip")).toBeInTheDocument()
        })
        expect(screen.getByText("Sites: 2 · Media: 10")).toBeInTheDocument()
        expect(screen.getByRole("button", { name: /download/i })).toBeInTheDocument()
        expect(collectionBundleExportsApi.list).toHaveBeenCalledWith(1, 10)

        overlay.remove()
    })

    it("resumes polling when there is an active running/queued export", async () => {
        const overlay = addOverlayRoot()
        const runningExport: CollectionBundleExport = {
            export_id: "export-uuid-running",
            project_id: 1,
            collection_id: 10,
            queue_id: 89,
            status: "queued",
            filename: null,
            size_b: null,
            counts: null,
            warnings: null,
            error: null,
            creation_date: "2026-09-20 10:10:00",
            completion_date: null,
            expires_at: null,
        }
        vi.mocked(collectionBundleExportsApi.list).mockResolvedValueOnce({
            code: 200,
            message: "Success",
            data: [runningExport],
        })
        vi.mocked(collectionBundleExportsApi.get).mockResolvedValueOnce({
            code: 200,
            message: "Success",
            data: {
                ...runningExport,
                status: "completed",
                filename: "completed-bundle.zip",
            },
        })

        render(
            <MemoryRouter>
                <ExportBundleDrawer
                    open
                    projectId={1}
                    collection={{ collection_id: 10, name: "Test Collection" }}
                    onClose={vi.fn()}
                />
            </MemoryRouter>
        )

        await waitFor(() => {
            expect(collectionBundleExportsApi.get).toHaveBeenCalledWith(
                "export-uuid-running",
                expect.any(AbortSignal)
            )
        })

        await waitFor(() => {
            expect(screen.getByText("completed-bundle.zip")).toBeInTheDocument()
        })

        overlay.remove()
    })

    it("requests a download ticket and starts native browser download on click", async () => {
        const overlay = addOverlayRoot()
        vi.mocked(collectionBundleExportsApi.createDownloadTicket).mockReset()
        vi.mocked(downloadFileFromUrl).mockReset()

        const mockExport: CollectionBundleExport = {
            export_id: "export-uuid-large",
            project_id: 1,
            collection_id: 10,
            queue_id: 90,
            status: "completed",
            filename: "large-collection-6gb.zip",
            size_b: 6 * 1024 * 1024 * 1024,
            counts: { media: 200, sites: 5 },
            warnings: null,
            error: null,
            creation_date: "2026-09-20 10:00:00",
            completion_date: "2026-09-20 10:15:00",
            expires_at: "2026-09-21 10:15:00",
        }
        vi.mocked(collectionBundleExportsApi.list).mockResolvedValueOnce({
            code: 200,
            message: "Success",
            data: [mockExport],
        })
        vi.mocked(collectionBundleExportsApi.createDownloadTicket).mockResolvedValueOnce({
            code: 200,
            message: "Success",
            data: {
                ticket: "short-lived-ticket-123",
                expires_in_seconds: 600,
                expires_at: "2026-09-20 10:25:00",
            },
        })

        render(
            <MemoryRouter>
                <ExportBundleDrawer
                    open
                    projectId={1}
                    collection={{ collection_id: 10, name: "Large Collection" }}
                    onClose={vi.fn()}
                />
            </MemoryRouter>
        )

        const downloadButton = await screen.findByRole("button", { name: /download/i })
        await userEvent.click(downloadButton)

        await waitFor(() => {
            expect(collectionBundleExportsApi.createDownloadTicket).toHaveBeenCalledWith(
                "export-uuid-large"
            )
            expect(downloadFileFromUrl).toHaveBeenCalledWith(
                "/api/v1/collection-bundle-exports/export-uuid-large/file?ticket=short-lived-ticket-123",
                "large-collection-6gb.zip"
            )
        })

        overlay.remove()
    })

    it("does not trigger native download when ticket creation fails", async () => {
        const overlay = addOverlayRoot()
        vi.mocked(collectionBundleExportsApi.createDownloadTicket).mockReset()
        vi.mocked(downloadFileFromUrl).mockReset()

        const mockExport: CollectionBundleExport = {
            export_id: "export-uuid-fail",
            project_id: 1,
            collection_id: 10,
            queue_id: 91,
            status: "completed",
            filename: "expired-bundle.zip",
            size_b: 1024,
            counts: { media: 1 },
            warnings: null,
            error: null,
            creation_date: "2026-09-20 10:00:00",
            completion_date: "2026-09-20 10:01:00",
            expires_at: "2026-09-21 10:01:00",
        }
        vi.mocked(collectionBundleExportsApi.list).mockResolvedValueOnce({
            code: 200,
            message: "Success",
            data: [mockExport],
        })
        vi.mocked(collectionBundleExportsApi.createDownloadTicket).mockRejectedValueOnce(
            new Error("Collection bundle export has expired")
        )

        render(
            <MemoryRouter>
                <ExportBundleDrawer
                    open
                    projectId={1}
                    collection={{ collection_id: 10, name: "Expired Collection" }}
                    onClose={vi.fn()}
                />
            </MemoryRouter>
        )

        const downloadButton = await screen.findByRole("button", { name: /download/i })
        await userEvent.click(downloadButton)

        await waitFor(() => {
            expect(collectionBundleExportsApi.createDownloadTicket).toHaveBeenCalledWith(
                "export-uuid-fail"
            )
        })
        expect(downloadFileFromUrl).not.toHaveBeenCalled()

        overlay.remove()
    })

    it("surfaces insufficient storage error when export creation is rejected", async () => {
        const overlay = addOverlayRoot()
        vi.mocked(collectionBundleExportsApi.list).mockResolvedValueOnce({
            code: 200,
            message: "Success",
            data: [],
        })
        vi.mocked(collectionBundleExportsApi.create).mockRejectedValueOnce(
            new Error("Insufficient disk space for collection bundle export: requires 20.4 GB, only 8.00 GB available.")
        )

        render(
            <MemoryRouter>
                <ExportBundleDrawer
                    open
                    projectId={1}
                    collection={{ collection_id: 10, name: "Large Collection" }}
                    onClose={vi.fn()}
                />
            </MemoryRouter>
        )

        const createButton = await screen.findByRole("button", { name: /export bundle/i })
        await userEvent.click(createButton)

        await waitFor(() => {
            expect(
                screen.getByText(/Insufficient disk space for collection bundle export/i)
            ).toBeInTheDocument()
        })

        overlay.remove()
    })

    it("retries transient polling errors in ExportBundleDrawer and transitions to completed", async () => {
        const overlay = addOverlayRoot()
        vi.useFakeTimers()
        vi.mocked(collectionBundleExportsApi.list).mockReset()
        vi.mocked(collectionBundleExportsApi.get).mockReset()

        const runningExport: CollectionBundleExport = {
            export_id: "export-retry-1",
            project_id: 1,
            collection_id: 10,
            queue_id: 99,
            status: "running",
            filename: "collection-10.zip",
            size_b: null,
            counts: null,
            warnings: null,
            error: null,
            creation_date: "2026-12-11 10:00:00",
            completion_date: null,
            expires_at: null,
        }
        const completedExport: CollectionBundleExport = {
            ...runningExport,
            status: "completed",
            size_b: 2048,
            counts: { sites: 1, media: 2 },
            completion_date: "2026-12-11 10:02:00",
            expires_at: "2026-12-12 10:02:00",
        }

        vi.mocked(collectionBundleExportsApi.list).mockResolvedValueOnce({
            code: 200,
            message: "Success",
            data: [runningExport],
        })
        vi.mocked(collectionBundleExportsApi.get)
            .mockRejectedValueOnce(new ApiError(503, "Service Unavailable"))
            .mockResolvedValueOnce({
                code: 200,
                message: "Success",
                data: completedExport,
            })

        render(
            <MemoryRouter>
                <ExportBundleDrawer
                    open
                    projectId={1}
                    collection={{ collection_id: 10, name: "Retry Collection" }}
                    onClose={vi.fn()}
                />
            </MemoryRouter>
        )

        await act(async () => {
            await Promise.resolve()
        })
        expect(
            screen.getByText(/Temporary connection issue \(API Error: 503 Service Unavailable\)\. Retrying automatically…/i)
        ).toBeInTheDocument()

        await act(async () => {
            await vi.advanceTimersByTimeAsync(4000)
        })

        expect(screen.getByText("completed")).toBeInTheDocument()
        expect(screen.getByRole("button", { name: /download/i })).toBeInTheDocument()
        expect(screen.queryByText(/Retrying automatically/i)).not.toBeInTheDocument()

        overlay.remove()
    })
})

describe("formatBundleCounts", () => {
    it("formats bundle counts with media breakdown and plural audios/photos", () => {
        const counts = {
            sites: 1,
            media: 7,
            audio: 4,
            photos: 3,
            media_files: 7,
            annotations: 201,
            reviews: 0,
            labels: 0,
        }
        expect(formatBundleCounts(counts)).toBe(
            "Sites: 1 · Media: 7 (4 audios, 3 photos) · Annotations: 201 · Reviews: 0 · Labels: 0"
        )
    })

    it("handles singular audio and photo counts", () => {
        const counts = {
            media: 2,
            audio: 1,
            photos: 1,
        }
        expect(formatBundleCounts(counts)).toBe("Media: 2 (1 audio, 1 photo)")
    })

    it("renders lookup summary labels in completed import drawer", async () => {
        const overlay = addOverlayRoot()
        vi.mocked(dataImportsApi.create).mockResolvedValueOnce({
            code: 200,
            message: "ok",
            data: { batch_id: "batch-lookup", project_id: 1, status: "uploading" },
        })
        vi.mocked(dataImportsApi.uploadChunk).mockResolvedValueOnce({
            code: 200,
            message: "ok",
            data: {
                filename: "bundle.zip",
                uploaded_chunks: 1,
                total_chunks: 1,
                is_complete: true,
                file_upload_id: 1,
            },
        })
        const completed = buildStatus("completed", {
            batch_id: "batch-lookup",
        })
        completed.summary_json!.created_counts.taxa = 2
        completed.summary_json!.created_counts.sensors = 1
        completed.summary_json!.created_counts.devices = 3
        completed.summary_json!.created_counts.sound_classifications = 1
        vi.mocked(dataImportsApi.getStatus).mockResolvedValueOnce({
            code: 200,
            message: "ok",
            data: completed,
        })

        render(
            <MemoryRouter>
                <ImportBundleDrawer open projectId={1} onClose={vi.fn()} onImported={vi.fn()} />
            </MemoryRouter>
        )

        const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement
        fireEvent.change(fileInput, {
            target: { files: [new File(["zip"], "bundle.zip", { type: "application/zip" })] },
        })
        await userEvent.click(screen.getByRole("button", { name: /^import$/i }))
        await userEvent.click(screen.getByRole("button", { name: "Confirm & Import" }))

        await waitFor(() => {
            expect(screen.getAllByText("Taxa").length).toBeGreaterThanOrEqual(2)
            expect(screen.getAllByText("Sensors").length).toBeGreaterThanOrEqual(2)
            expect(screen.getAllByText("Devices").length).toBeGreaterThanOrEqual(2)
            expect(screen.getAllByText("Sound classifications").length).toBeGreaterThanOrEqual(2)
        })
        const taxaLabel = screen.getAllByText("Taxa")[0]
        expect(taxaLabel?.closest("th")?.nextElementSibling).toHaveTextContent("2")
        const devicesLabel = screen.getAllByText("Devices")[0]
        expect(devicesLabel?.closest("th")?.nextElementSibling).toHaveTextContent("3")
        overlay.remove()
    })

    it("formats counts without audio/photo breakdown", () => {
        const counts = {
            sites: 2,
            media: 10,
        }
        expect(formatBundleCounts(counts)).toBe("Sites: 2 · Media: 10")
    })

    it("returns empty string for null or undefined counts", () => {
        expect(formatBundleCounts(null)).toBe("")
        expect(formatBundleCounts(undefined)).toBe("")
    })
})
