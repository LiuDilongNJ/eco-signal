import { render, screen } from "@testing-library/react"
import type { ReactNode } from "react"
import { describe, expect, it, vi } from "vitest"

vi.mock("../../project/components/modals/Modal", () => ({
    Modal: ({
        open,
        title,
        footer,
        children,
    }: {
        open: boolean
        title: ReactNode
        footer?: ReactNode
        children: ReactNode
    }) => (open ? <section role="dialog"><h1>{title}</h1>{children}{footer}</section> : null),
}))

import type { ImportResult } from "../../../api/tabularImport"
import { CsvImportResultModal } from "./CsvImportResultModal"

function makeResult(overrides: Partial<ImportResult> = {}): ImportResult {
    return {
        source_format: "delimited_text",
        delimiter: ",",
        dry_run: true,
        total: 2,
        succeeded: 0,
        skipped: 0,
        failed: 0,
        committed: false,
        rows: [],
        global_errors: [],
        ...overrides,
    }
}

describe("CsvImportResultModal", () => {
    it("states that import was aborted when dry-run has partial validation failures", () => {
        render(
            <CsvImportResultModal
                open
                label="taxon"
                result={makeResult({
                    dry_run: true,
                    total: 2,
                    succeeded: 1,
                    failed: 1,
                    rows: [
                        { row_number: 2, status: "succeeded", field: null, reason: null },
                        { row_number: 3, status: "failed", field: "binomial", reason: "Unknown binomial: Custom sp" },
                    ],
                })}
                onClose={vi.fn()}
                onConfirm={vi.fn()}
            />,
        )

        expect(screen.getByText("Import aborted: validation failed (1 row(s) failed).")).toBeInTheDocument()
        expect(screen.getByText("No data was written. Fix the reported errors and upload the file again.")).toBeInTheDocument()
        expect(screen.queryByRole("button", { name: "Confirm Import" })).not.toBeInTheDocument()
    })

    it("states that import was aborted when dry-run has global errors", () => {
        render(
            <CsvImportResultModal
                open
                label="taxon"
                result={makeResult({
                    dry_run: true,
                    total: 0,
                    global_errors: ["Header: missing required column(s): cached_scientific_name"],
                })}
                onClose={vi.fn()}
                onConfirm={vi.fn()}
            />,
        )

        expect(screen.getByText("Import aborted: validation failed.")).toBeInTheDocument()
        expect(screen.getByText("No data was written. Fix the reported errors and upload the file again.")).toBeInTheDocument()
        expect(screen.queryByRole("button", { name: "Confirm Import" })).not.toBeInTheDocument()
    })

    it("shows passed validation message and confirm button when no errors occurred", () => {
        render(
            <CsvImportResultModal
                open
                label="taxon"
                result={makeResult({
                    dry_run: true,
                    total: 2,
                    succeeded: 2,
                    rows: [
                        { row_number: 2, status: "succeeded", field: null, reason: null },
                        { row_number: 3, status: "succeeded", field: "taxonomy_source", reason: "Will be imported as custom taxon (not matched in COL)" },
                    ],
                })}
                onClose={vi.fn()}
                onConfirm={vi.fn()}
            />,
        )

        expect(screen.getByText("2 row(s) passed validation.")).toBeInTheDocument()
        expect(screen.getByText("Review the details below and click Confirm Import to save.")).toBeInTheDocument()
        expect(screen.getByRole("button", { name: "Confirm Import" })).toBeInTheDocument()
    })
})
