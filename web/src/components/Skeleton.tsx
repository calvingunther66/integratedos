/**
 * Loading placeholders sized like the final content, so page structure
 * appears immediately and nothing shifts when data lands.
 */

export function Skeleton({
  h = 14,
  w = "100%",
  style,
}: {
  h?: number;
  w?: number | string;
  style?: React.CSSProperties;
}) {
  return <div className="skeleton" style={{ height: h, width: w, ...style }} />;
}

/** A grid of card-shaped placeholders (matches `.grid` card layouts). */
export function SkeletonCards({
  count = 6,
  h = 120,
  minWidth = 320,
}: {
  count?: number;
  h?: number;
  minWidth?: number;
}) {
  return (
    <div className="grid" style={{ gridTemplateColumns: `repeat(auto-fill, minmax(${minWidth}px, 1fr))` }}>
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="card" style={{ height: h, display: "flex", flexDirection: "column", gap: 10 }}>
          <Skeleton h={16} w="55%" />
          <Skeleton h={12} w="85%" />
          <Skeleton h={12} w="70%" />
        </div>
      ))}
    </div>
  );
}

/** Table-row placeholders (matches `.card > table` layouts). */
export function SkeletonRows({ count = 6 }: { count?: number }) {
  return (
    <div style={{ padding: "10px 12px", display: "flex", flexDirection: "column", gap: 12 }}>
      {Array.from({ length: count }, (_, i) => (
        <Skeleton key={i} h={16} w={`${88 - (i % 3) * 9}%`} />
      ))}
    </div>
  );
}
