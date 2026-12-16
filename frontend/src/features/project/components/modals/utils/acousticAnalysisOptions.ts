import { AudioWaveform, Bot, ScanSearch, Sigma } from "lucide-react"

export const ANALYSIS_ICONS = {
    menu: AudioWaveform,
    aiModels: Bot,
    acousticIndices: Sigma,
    acousticAnalysis: ScanSearch,
} as const

export type AcousticAnalysisType = "template_matching" | "max_frequency" | "roi_detector"

export interface AcousticAnalysisOption {
    type: AcousticAnalysisType
    title: string
    description: string
    documentationUrl: string
    documentationLabel: string
}

export interface RoiDetectorParams {
    minFreq: number | null
    maxFreq: number | null
    tlen: number | null
    th: number | null
}

export function validateRoiDetectorParams({ minFreq, maxFreq, tlen, th }: RoiDetectorParams): string | null {
    if (minFreq == null || minFreq < 1) {
        return "Min frequency must be at least 1 Hz"
    }
    if (maxFreq == null || maxFreq <= minFreq) {
        return "Max frequency must be greater than min frequency"
    }
    if (tlen == null || tlen < 0.01) {
        return "tlen must be at least 0.01 seconds"
    }
    if (th != null && th < 0) {
        return "th must be greater than or equal to 0"
    }
    return null
}

export const ACOUSTIC_ANALYSIS_OPTIONS: readonly AcousticAnalysisOption[] = [
    {
        type: "template_matching",
        title: "Template Matching",
        description: "Use normalized spectrogram cross-correlation to detect the occurrence of a template sound in a target audio.",
        documentationUrl: "https://scikit-maad.github.io/generated/maad.rois.template_matching.html#",
        documentationLabel: "Template Matching documentation",
    },
    {
        type: "max_frequency",
        title: "Frequency of Maximum Energy",
        description: "Return the maximum of an array or maximum along an axis.",
        documentationUrl: "https://numpy.org/doc/stable/reference/generated/numpy.max.html",
        documentationLabel: "Frequency of Maximum Energy documentation",
    },
    {
        type: "roi_detector",
        title: "ROI Detector",
        description: "Find region of interest using known estimates of signal length and frequency limits.",
        documentationUrl: "https://scikit-maad.github.io/generated/maad.rois.find_rois_cwt.html",
        documentationLabel: "ROI Detector documentation",
    },
]
