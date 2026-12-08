import dayjs from "dayjs"
import { apiClient } from "../client"
import { getApiData } from "../utils"
import type { ModelRunCapabilities } from "../capabilities"
import type { AnnotationDeletionPreview } from "./annotations"

export type ModelRunAnnotationDeletionPreview = AnnotationDeletionPreview

export interface ModelRunPublic {
    model_run_id: number
    model_id: number | null
    model_name: string
    model_version: string | null
    user_id: number
    username: string
    project_id: number | null
    queue_id: number | null
    parameters: Record<string, unknown>
    status: string
    media_count: number
    annotation_count: number
    started_at: string | null
    ended_at: string | null
    created_at: string
    error: string | null
    capabilities?: ModelRunCapabilities
}

export interface PagedModelRunsResponse {
    code: number
    message: string
    data: ModelRunPublic[] | null
    page_info: {
        total: number
        page: number
        page_size: number
        total_pages: number
    } | null
}

export interface ListModelRunsParams {
    page?: number
    page_size?: number
    project_id?: number
    model_run_id?: number | string
    model_id?: number | string
    model_name?: string
    model_version?: string
    user_id?: number | string
    username?: string
    queue_id?: number | string
    status?: string
    parameters?: string
    media_count?: string
    annotation_count?: string
    started_at_from?: string
    started_at_to?: string
    ended_at_from?: string
    ended_at_to?: string
    created_at_from?: string
    created_at_to?: string
    error?: string
    order_by?: string
    order_dir?: "asc" | "desc"
}

export interface ModelRunExportParams {
    project_id?: number
    order_by?: string
    order_dir?: "asc" | "desc"
}

export interface ModelRunDeletionResult {
    deleted_ids: number[]
    blocked_ids: number[]
    blocked_reasons: Record<string, string>
    unavailable_ids: number[]
}

export function formatModelRunDate(iso: string | null | undefined): string {
    if (!iso) return ""
    const d = dayjs(iso)
    return d.isValid() ? d.format("YYYY-MM-DD HH:mm:ss") : iso
}

function cleanParams(params?: Record<string, unknown>) {
    if (!params) return undefined
    return Object.fromEntries(
        Object.entries(params).filter(([, v]) => v !== undefined && v !== null && String(v).trim() !== ""),
    ) as Record<string, string | number>
}

export const modelRunsApi = {
    getList(params?: ListModelRunsParams) {
        return apiClient.get<PagedModelRunsResponse>("/v1/model-runs", {
            params: cleanParams(params as Record<string, unknown>),
        })
    },

    async getById(modelRunId: number, projectId?: number | null, ignoreUnauthorized?: boolean): Promise<ModelRunPublic> {
        const res = await apiClient.get<{ code: number; message: string; data: ModelRunPublic }>(
            `/v1/model-runs/${modelRunId}`,
            {
                params: projectId != null ? { project_id: projectId } : undefined,
                ignoreUnauthorized,
            },
        )
        return getApiData(res)
    },

    exportCsv(params?: ModelRunExportParams) {
        return apiClient.download("/v1/model-runs/exports", {
            params: cleanParams(params as Record<string, unknown>),
        })
    },

    async deleteBatch(modelRunIds: number[], projectId?: number | null): Promise<ModelRunDeletionResult> {
        const res = await apiClient.delete<{ code: number; message: string; data: ModelRunDeletionResult }>(
            "/v1/model-runs",
            {
                params: projectId != null ? { project_id: projectId } : undefined,
                body: { model_run_ids: modelRunIds },
            },
        )
        return getApiData(res)
    },

    async previewAnnotationDeletion(
        modelRunIds: number[],
        projectId: number,
        signal?: AbortSignal,
    ): Promise<AnnotationDeletionPreview> {
        const res = await apiClient.post<{ code: number; message: string; data: AnnotationDeletionPreview }>(
            "/v1/model-runs/annotation-deletion-previews",
            { model_run_ids: modelRunIds },
            { params: { project_id: projectId }, signal },
        )
        return getApiData(res)
    },

    async deleteAnnotations(modelRunId: number, projectId: number): Promise<{ deleted_count: number }> {
        const res = await apiClient.delete<{ code: number; message: string; data: { deleted_count: number } }>(
            `/v1/model-runs/${modelRunId}/annotations`,
            { params: { project_id: projectId } },
        )
        return getApiData(res)
    },
}
