const GRID_SIZE = 3;
const SPEED_SECONDS = 1;

const CELLS = Array.from({ length: GRID_SIZE * GRID_SIZE }, (_, i) => {
  const x = i % GRID_SIZE;
  const y = Math.floor(i / GRID_SIZE);
  // Diagonal wave: cells closer to the top-left corner light up first.
  const delay = ((x + y) / (2 * (GRID_SIZE - 1))) * SPEED_SECONDS;
  return { key: i, delay };
});

interface DotMatrixLoaderProps {
  size?: number;
  label?: string;
}

export default function DotMatrixLoader({ size = 20, label = "Loading" }: DotMatrixLoaderProps) {
  const gap = size / 6;
  const dot = (size - gap * (GRID_SIZE - 1)) / GRID_SIZE;

  return (
    <span
      className="dot-matrix-loader"
      role="status"
      aria-label={label}
      style={{ width: size, height: size, gap }}
    >
      {CELLS.map((cell) => (
        <span
          key={cell.key}
          className="dot-matrix-loader__dot"
          style={{ width: dot, height: dot, animationDelay: `${cell.delay}s` }}
        />
      ))}
    </span>
  );
}
