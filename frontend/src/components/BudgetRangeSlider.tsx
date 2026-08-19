import { useEffect, useState } from "react";

interface BudgetRangeSliderProps {
  value: string;
  onChange: (value: string) => void;
  min?: number;
  max?: number;
  step?: number;
}

const DEFAULT_MIN = 0;
const DEFAULT_MAX = 2_000_000;
const DEFAULT_STEP = 5_000;

function formatCompact(n: number): string {
  if (n >= 1_000_000) {
    const m = n / 1_000_000;
    return `${Number.isInteger(m) ? m : m.toFixed(1)}M`;
  }
  if (n >= 1_000) {
    const k = n / 1_000;
    return `${Number.isInteger(k) ? k : k.toFixed(1)}k`;
  }
  return `${n}`;
}

function parseCompact(input: string): number | null {
  const match = input.trim().toLowerCase().match(/^\$?([\d.]+)\s*(k|m)?$/);
  if (!match) return null;
  const num = parseFloat(match[1]);
  if (Number.isNaN(num)) return null;
  if (match[2] === "k") return Math.round(num * 1_000);
  if (match[2] === "m") return Math.round(num * 1_000_000);
  return Math.round(num);
}

function parseRangeString(value: string, fallbackMin: number, fallbackMax: number): [number, number] {
  const parts = value.split("-").map((p) => p.trim());
  if (parts.length === 2) {
    const lo = parseCompact(parts[0]);
    const hi = parseCompact(parts[1]);
    if (lo !== null && hi !== null) return [lo, hi];
  }
  return [fallbackMin, fallbackMax];
}

export default function BudgetRangeSlider({
  value,
  onChange,
  min = DEFAULT_MIN,
  max = DEFAULT_MAX,
  step = DEFAULT_STEP,
}: BudgetRangeSliderProps) {
  const [range, setRange] = useState<[number, number]>(() =>
    parseRangeString(value, 100_000, 500_000)
  );
  const [minText, setMinText] = useState(formatCompact(range[0]));
  const [maxText, setMaxText] = useState(formatCompact(range[1]));

  useEffect(() => {
    onChange(`${formatCompact(range[0])}-${formatCompact(range[1])}`);
    setMinText(formatCompact(range[0]));
    setMaxText(formatCompact(range[1]));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [range[0], range[1]]);

  function updateMin(next: number) {
    const clamped = Math.min(Math.max(next, min), range[1]);
    setRange([clamped, range[1]]);
  }

  function updateMax(next: number) {
    const clamped = Math.max(Math.min(next, max), range[0]);
    setRange([range[0], clamped]);
  }

  function commitMinText() {
    const parsed = parseCompact(minText);
    if (parsed !== null) updateMin(parsed);
    else setMinText(formatCompact(range[0]));
  }

  function commitMaxText() {
    const parsed = parseCompact(maxText);
    if (parsed !== null) updateMax(parsed);
    else setMaxText(formatCompact(range[1]));
  }

  const minPct = ((range[0] - min) / (max - min)) * 100;
  const maxPct = ((range[1] - min) / (max - min)) * 100;

  return (
    <div className="budget-slider">
      <div className="budget-slider__track-wrap">
        <div className="budget-slider__track" />
        <div
          className="budget-slider__range"
          style={{ left: `${minPct}%`, right: `${100 - maxPct}%` }}
        />
        <input
          type="range"
          aria-label="Minimum budget"
          className="budget-slider__input budget-slider__input--min"
          min={min}
          max={max}
          step={step}
          value={range[0]}
          onChange={(e) => updateMin(Number(e.target.value))}
        />
        <input
          type="range"
          aria-label="Maximum budget"
          className="budget-slider__input budget-slider__input--max"
          min={min}
          max={max}
          step={step}
          value={range[1]}
          onChange={(e) => updateMax(Number(e.target.value))}
        />
      </div>
      <div className="budget-slider__fields">
        <div className="budget-slider__field">
          <span className="budget-slider__field-label">Min</span>
          <div className="budget-slider__field-input">
            <span>$</span>
            <input
              type="text"
              inputMode="numeric"
              value={minText}
              onChange={(e) => setMinText(e.target.value)}
              onBlur={commitMinText}
              onKeyDown={(e) => e.key === "Enter" && commitMinText()}
            />
          </div>
        </div>
        <span className="budget-slider__separator">–</span>
        <div className="budget-slider__field">
          <span className="budget-slider__field-label">Max</span>
          <div className="budget-slider__field-input">
            <span>$</span>
            <input
              type="text"
              inputMode="numeric"
              value={maxText}
              onChange={(e) => setMaxText(e.target.value)}
              onBlur={commitMaxText}
              onKeyDown={(e) => e.key === "Enter" && commitMaxText()}
            />
          </div>
        </div>
      </div>
    </div>
  );
}
