export function Switch({ on, onChange, children }: { on: boolean; onChange: (v: boolean) => void; children: string }) {
  return (
    <button role="switch" aria-checked={on} className="switch" onClick={() => onChange(!on)}>
      <span className="switch-track" />
      {children}
    </button>
  );
}
