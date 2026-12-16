import { InputNumber } from "@/components/ui"

interface RoiDetectorParamsFieldsProps {
    disabled: boolean
    minFreq: number | null
    maxFreq: number | null
    tlen: number | null
    th: number | null
    onMinFreqChange: (value: number | null) => void
    onMaxFreqChange: (value: number | null) => void
    onTlenChange: (value: number | null) => void
    onThChange: (value: number | null) => void
}

export function RoiDetectorParamsFields({
    disabled,
    minFreq,
    maxFreq,
    tlen,
    th,
    onMinFreqChange,
    onMaxFreqChange,
    onTlenChange,
    onThChange,
}: RoiDetectorParamsFieldsProps) {
    return (
        <div className="ai-model-params">
            <div className="ai-model-param-row">
                <div className="ai-model-param-label">
                    flims (min) <span className="ai-model-param-sub">Lower frequency limit in Hz</span>
                </div>
                <InputNumber
                    disabled={disabled}
                    aria-label="ROI flims min (Hz)"
                    className="ai-model-param-input"
                    min={1}
                    step={100}
                    value={minFreq}
                    onChange={onMinFreqChange}
                />
            </div>

            <div className="ai-model-param-row">
                <div className="ai-model-param-label">
                    flims (max) <span className="ai-model-param-sub">Upper frequency limit in Hz</span>
                </div>
                <InputNumber
                    disabled={disabled}
                    aria-label="ROI flims max (Hz)"
                    className="ai-model-param-input"
                    min={2}
                    step={100}
                    value={maxFreq}
                    onChange={onMaxFreqChange}
                />
            </div>

            <div className="ai-model-param-row">
                <div className="ai-model-param-label">
                    tlen <span className="ai-model-param-sub">Temporal length of signal searched (in s). Default: 2</span>
                </div>
                <InputNumber
                    disabled={disabled}
                    aria-label="ROI tlen"
                    className="ai-model-param-input"
                    min={0.01}
                    max={600}
                    step={0.1}
                    value={tlen}
                    onChange={onTlenChange}
                />
            </div>

            <div className="ai-model-param-row">
                <div className="ai-model-param-label">
                    th <span className="ai-model-param-sub">Threshold to binarize the output. Default: 0</span>
                </div>
                <InputNumber
                    disabled={disabled}
                    aria-label="ROI th"
                    className="ai-model-param-input"
                    min={0}
                    step={0.05}
                    value={th}
                    onChange={onThChange}
                />
            </div>
        </div>
    )
}
