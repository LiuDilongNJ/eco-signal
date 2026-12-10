import type { ReactNode } from "react"
import { Button, ConfigProvider, CustomScrollArea, FormDrawer, StableText } from "@/components/ui"
import { useAppStore } from "@/store/useAppStore"
import { useAntdBrandConfig, useAppDefaultAntdBrandConfig } from "../../hooks/useAntdBrandConfig"
import "./styles/FormDrawer.css"
import "./BatchEditDrawer.css"

export interface BatchEditDrawerShellProps {
    open: boolean
    title: string
    width?: number
    themeScope?: "project" | "appDefault"
    saving: boolean
    dirtyCount: number
    disableApply?: boolean
    banner: ReactNode
    bannerVariant?: "default" | "warning"
    onClose: () => void
    onSubmit: () => void
    children: ReactNode
}

/** Shared ConfigProvider + FormDrawer + scroll shell for all batch-edit drawers. */
export function BatchEditDrawerShell({
    open,
    title,
    width = 480,
    themeScope = "project",
    saving,
    dirtyCount,
    disableApply = false,
    banner,
    bannerVariant = "default",
    onClose,
    onSubmit,
    children,
}: BatchEditDrawerShellProps) {
    const isDark = useAppStore((s) => s.effectiveTheme === "dark")
    const projectDrawerTheme = useAntdBrandConfig(isDark)
    const appDefaultDrawerTheme = useAppDefaultAntdBrandConfig(isDark)
    const drawerTheme = themeScope === "appDefault" ? appDefaultDrawerTheme : projectDrawerTheme

    return (
        <ConfigProvider theme={drawerTheme}>
            <FormDrawer
                maskClosable={false}
                closable={false}
                title={
                    <span className="form-drawer-title">
                        <StableText>{title}</StableText>
                    </span>
                }
                placement="right"
                onClose={onClose}
                open={open}
                styles={{
                    wrapper: { width },
                    header: {
                        background: isDark ? "var(--bg-surface)" : undefined,
                        borderBottomColor: isDark ? "var(--border-color)" : undefined,
                        color: "var(--text-main)",
                    },
                    body: {
                        background: isDark ? "var(--bg-surface)" : undefined,
                        padding: 0,
                        overflow: "hidden",
                    },
                    mask: { backdropFilter: "blur(4px)" },
                }}
                extra={
                    <div className="batch-edit-footer-actions">
                        <Button onClick={onClose} disabled={saving}>
                            Cancel
                        </Button>
                        <Button
                            type="primary"
                            onClick={onSubmit}
                            loading={saving}
                            disabled={dirtyCount === 0 || disableApply}
                        >
                            {`Apply (${dirtyCount})`}
                        </Button>
                    </div>
                }
            >
                <CustomScrollArea variant="fill">
                    <div className="shared-drawer-form batch-edit-drawer-body">
                        <div
                            className={
                                bannerVariant === "warning"
                                    ? "batch-edit-banner batch-edit-banner--warning"
                                    : "batch-edit-banner"
                            }
                        >
                            {banner}
                        </div>
                        {children}
                    </div>
                </CustomScrollArea>
            </FormDrawer>
        </ConfigProvider>
    )
}
