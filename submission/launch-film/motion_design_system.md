# ORBIT Forge — Motion Design System

## 1. Visual Tokens (Aligned 1:1 With Redesigned Light-Theme Product)
- **Canvas**: `#F7F8FA` with 64px hairline architectural grid (`#EBEEF3`)
- **Primary Surface**: `#FFFFFF` with `1px solid #E5E8ED` borders and restrained `0 8px 30px rgba(23,26,33,0.05)` elevation
- **Typography**: `Geist Sans` / `Segoe UI` (display & UI labels) + `Geist Mono` / `Consolas` (commit SHAs, metrics, tabular financials, code diffs)
- **Color Hierarchy**: Ink `#171A21`, Secondary `#606875`, Muted `#89919D`, Primary Accent `#3157D5`, Verified Green `#21845B`, Warning Amber `#A96B16`, Danger Red `#C04444`

## 2. Motion Curves & Choreography Rules
- **Primary Entrance Easing**: `easeOutExpo` / `cubic-bezier(0.22, 1, 0.36, 1)` — crisp deceleration, zero cartoon bounce or overshoot.
- **Stagger Cadence**: `4–6` frames (`133–200ms`) between sequential table rows, verification gates, and DAG nodes.
- **SVG Path Drawing**: Progressive `stroke-dashoffset` animation over `18–24` frames (`0.6–0.8s`) for dependency edges and architecture flows.
- **Camera Movement**: Subtle `1.00 -> 1.025` slow dolly-in pushes on prototype UI panels to create cinematic depth without distraction.
- **Prohibited Effects**: Zero neon glows, zero purple gradients, zero floating blobs, zero generic 3D brains or stock footage.
