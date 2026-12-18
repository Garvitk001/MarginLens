"""Export real-data static JSON snapshot for Vercel offline/fallback mode."""

import json
from pathlib import Path
from marginlens.config import PROJECT_ROOT
from apps.api.services import build_static_snapshot


def main() -> None:
    snapshot = build_static_snapshot(root=PROJECT_ROOT)
    out_path = PROJECT_ROOT / "apps" / "web" / "src" / "data" / "snapshot.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, indent=2)
    size_kb = out_path.stat().st_size / 1024.0
    print(f"Exported static snapshot -> {out_path} ({size_kb:.1f} KB, presets={len(snapshot['root_cause_presets'])})")


if __name__ == "__main__":
    main()
