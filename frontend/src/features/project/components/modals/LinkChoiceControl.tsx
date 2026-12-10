import { Button, Checkbox, Tooltip } from "@/components/ui"
import type { LinkChoice } from "./linkSiteSelection"

export interface LinkChoiceControlProps {
    choice: LinkChoice
    label: string
    entityLabel?: string
    onCycle: () => void
}

/** Shared tri-state checkbox displaying partial membership as a bracketed check mark. */
export function LinkChoiceControl({
    choice,
    label,
    entityLabel = "items",
    onCycle,
}: LinkChoiceControlProps) {
    if (choice === "keep") {
        return (
            <Tooltip
                title={`Some selected ${entityLabel} are linked. Leave this unchanged, or click to link all and click again to unlink all.`}
            >
                <Button
                    appearance="unstyled"
                    type="button"
                    className="link-partial-choice"
                    role="checkbox"
                    aria-checked="mixed"
                    aria-label={`${label}. Some selected ${entityLabel} are linked`}
                    onClick={onCycle}
                >
                    (<span aria-hidden="true">✓</span>)
                </Button>
            </Tooltip>
        )
    }
    return <Checkbox checked={choice === "all"} aria-label={label} onChange={onCycle} />
}
