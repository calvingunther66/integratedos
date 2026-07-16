import { useRef, useState } from "react";

interface Series {
  name: string;
  color: string;
  values: number[];
}

interface Props {
  series: Series[];
  height?: number;
  format: (v: number) => string;
  /** Fixed y-max (e.g. 100 for percent); otherwise auto. */
  yMax?: number;
  /**
   * Fixed number of x slots. While a series is still filling up, its values
   * are right-aligned so new points scroll in from the right instead of
   * re-stretching the whole line on every tick. Defaults to auto (fit data).
   */
  points?: number;
}

/** Minimal multi-series line chart with a crosshair + tooltip. */
export default function Sparkline({ series, height = 64, format, yMax, points }: Props) {
  const ref = useRef<SVGSVGElement>(null);
  const [hover, setHover] = useState<number | null>(null);
  const width = 300;
  const n = points ?? Math.max(...series.map((s) => s.values.length), 2);
  const max = yMax ?? Math.max(1e-9, ...series.flatMap((s) => s.values)) * 1.1;

  const x = (i: number) => (i / (n - 1)) * width;
  const y = (v: number) => height - 4 - (Math.min(v, max) / max) * (height - 8);
  const offset = (values: number[]) => Math.max(0, n - values.length);

  function path(values: number[]): string {
    if (values.length < 2) return "";
    const o = offset(values);
    return values.map((v, i) => `${i === 0 ? "M" : "L"}${x(i + o).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  }

  function onMove(e: React.MouseEvent) {
    const rect = ref.current?.getBoundingClientRect();
    if (!rect) return;
    const frac = (e.clientX - rect.left) / rect.width;
    setHover(Math.max(0, Math.min(n - 1, Math.round(frac * (n - 1)))));
  }

  /** Value under the crosshair for a series, accounting for right-alignment. */
  function hoverValue(values: number[]): number | null {
    if (hover === null) return null;
    const i = Math.min(hover, n - 1) - offset(values);
    return i >= 0 && i < values.length ? values[i] : null;
  }

  return (
    <div style={{ position: "relative" }}>
      <svg
        ref={ref}
        viewBox={`0 0 ${width} ${height}`}
        preserveAspectRatio="none"
        style={{ width: "100%", height, display: "block" }}
        onMouseMove={onMove}
        onMouseLeave={() => setHover(null)}
      >
        <line x1={0} y1={height - 4} x2={width} y2={height - 4} stroke="var(--baseline)" strokeWidth={1} />
        {series.map((s) => (
          <path key={s.name} d={path(s.values)} fill="none" stroke={s.color} strokeWidth={2} vectorEffect="non-scaling-stroke" />
        ))}
        {hover !== null && (
          <line x1={x(hover)} y1={0} x2={x(hover)} y2={height} stroke="var(--muted)" strokeWidth={1} strokeDasharray="3 3" vectorEffect="non-scaling-stroke" />
        )}
      </svg>
      {hover !== null && (
        <div
          style={{
            position: "absolute",
            top: -6,
            right: 0,
            background: "var(--surface-2)",
            border: "1px solid var(--border)",
            borderRadius: 6,
            padding: "3px 8px",
            fontSize: 11.5,
            display: "flex",
            gap: 10,
            pointerEvents: "none",
          }}
        >
          {series.map((s) => {
            const v = hoverValue(s.values);
            return (
              <span key={s.name} style={{ display: "flex", alignItems: "center", gap: 5 }}>
                <span style={{ width: 7, height: 7, borderRadius: "50%", background: s.color }} />
                {s.name} {v == null ? "–" : format(v)}
              </span>
            );
          })}
        </div>
      )}
    </div>
  );
}
