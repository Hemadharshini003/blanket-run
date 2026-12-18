// Winter Hacks-inspired snowfall: dense crisp white snow pixels + drifting crystal flakes

const PIXEL_FLAKES = Array.from({ length: 64 }, (_, i) => ({
  id: `px-${i}`,
  left: `${((i * 17 + 3) % 98) + 1}%`,
  size: `${(i % 4) * 2 + 4}px`,
  duration: `${6 + (i % 7) * 1.6}s`,
  delay: `${-((i * 1.37) % 12)}s`,
  opacity: 0.72 + (i % 4) * 0.07,
}));

const CRYSTAL_FLAKES = Array.from({ length: 8 }, (_, i) => ({
  id: `cr-${i}`,
  left: `${((i * 23 + 11) % 90) + 5}%`,
  size: `${18 + (i % 3) * 6}px`,
  duration: `${11 + (i % 4) * 2.5}s`,
  delay: `${-((i * 2.3) % 11)}s`,
  opacity: 0.78 + (i % 2) * 0.14,
}));

export default function Snowfall() {
  return (
    <div className="snow-layer" aria-hidden="true">
      {PIXEL_FLAKES.map((f) => (
        <span
          key={f.id}
          className="snowflake"
          style={{
            left: f.left,
            width: f.size,
            height: f.size,
            opacity: f.opacity,
            animationDuration: f.duration,
            animationDelay: f.delay,
          }}
        />
      ))}
      {CRYSTAL_FLAKES.map((f) => (
        <span
          key={f.id}
          className="snowflake-crystal"
          style={{
            left: f.left,
            fontSize: f.size,
            opacity: f.opacity,
            animationDuration: f.duration,
            animationDelay: f.delay,
          }}
        >
          ❄️
        </span>
      ))}
    </div>
  );
}
