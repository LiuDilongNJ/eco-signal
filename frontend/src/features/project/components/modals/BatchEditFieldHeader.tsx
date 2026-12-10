import type { ReactNode } from "react"
import { RotateCcw } from "lucide-react"
import { Button as ESButton, FormHelpIcon, Tooltip } from "@/components/ui"
import "./BatchEditDrawer.css"

interface BatchEditFieldHeaderProps {
    label: string
    isMixed: boolean
    isDirty: boolean
    onReset: () => void
    helpText?: string
    labelExtra?: ReactNode
    required?: boolean
}

/** Consistent single-line label + Mixed/Modified/Reset indicators for batch-edit form fields. */
export function BatchEditFieldHeader({
    label,
    isMixed,
    isDirty,
    onReset,
    helpText,
    labelExtra,
    required = false,
}: BatchEditFieldHeaderProps) {
    return (
        <div className="batch-edit-field-header">
            <span className="batch-edit-field-label">
                <span className="batch-edit-field-label-text" title={label}>
                    {label}
                </span>
                {labelExtra}
                {helpText ? (
                    <Tooltip title={helpText}>
                        <span className="site-form-field-label-help-trigger">
                            <FormHelpIcon />
                        </span>
                    </Tooltip>
                ) : null}
                {required ? (
                    <span
                        className="form-drawer-required-suffix"
                        title="Required field: leave untouched to keep each record's value; cannot be cleared once modified"
                    >
                        *
                    </span>
                ) : null}
            </span>
            <span className="batch-edit-field-meta">
                {isDirty ? (
                    <>
                        <span className="batch-edit-pill batch-edit-pill--modified">Modified</span>
                        <ESButton
                            type="button"
                            appearance="unstyled"
                            className="batch-edit-reset-btn"
                            title={`Revert "${label}" to unchanged`}
                            onClick={onReset}
                        >
                            <RotateCcw size={12} /> Reset
                        </ESButton>
                    </>
                ) : isMixed ? (
                    <span className="batch-edit-pill batch-edit-pill--mixed">Mixed</span>
                ) : null}
            </span>
        </div>
    )
}
