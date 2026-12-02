import React from "react";
import { AbsoluteFill, Easing, Img, staticFile } from "remotion";
import { Brand, ScatterScene } from "../types";
import { fmtDec, labelDec, pop, ramp } from "../lib/anim";
import { niceStep } from "../lib/series";
import { HookContext, SceneTitle } from "./Generic";

// BIỂU ĐỒ TƯƠNG QUAN 2 CHIỀU (src/sources/paired.py -> src/render/web.scatter_props).
// Mỗi nước một điểm trên hai trục X–Y, chia 4 góc phần tư bằng đường trung vị đứt nét.
// Nước tâm điểm (Việt Nam, Hàn Quốc, Nhật Bản) có vòng sóng sáng + nhãn giá trị hai trục.

const BOX = { left: 155, right: 985, top: 475, bottom: 1215 };
const W = BOX.right - BOX.left, H = BOX.bottom - BOX.top;
const exitOf = (tl: number, dur: number) => 1 - ramp(tl, dur - 0.15, dur);

export const Scatter: React.FC<{ s: ScatterScene; brand: Brand; tl: number; dur: number }> = ({ s, brand, tl, dur }) => {
  const hook = React.useContext(HookContext);
  const xr = Math.max(s.xMax - s.xMin, 1e-6), yr = Math.max(s.yMax - s.yMin, 1e-6);
  const X = (v: number) => BOX.left + ((v - s.xMin) / xr) * W;
  const Y = (v: number) => BOX.bottom - ((v - s.yMin) / yr) * H;

  const xs = niceStep(xr, W, 175), ys = niceStep(yr, H, 130);
  const xTicks: number[] = [], yTicks: number[] = [];
  for (let i = Math.ceil(s.xMin / xs); i * xs <= s.xMax + 1e-9; i++) xTicks.push(+(i * xs).toFixed(6));
  for (let i = Math.ceil(s.yMin / ys); i * ys <= s.yMax + 1e-9; i++) yTicks.push(+(i * ys).toFixed(6));

  const gridK = hook ? 1 : ramp(tl, 0, 0.35, Easing.out(Easing.cubic));
  const span = hook ? 0.55 : Math.min(1.4, 0.52 * dur);
  const order = s.items.map((_, i) => i).sort((a, b) => Number(s.items[a].strong) - Number(s.items[b].strong));
  const xAxisTxt = [s.xLabel, s.xUnit ? `(${s.xUnit})` : ""].filter(Boolean).join(" ");
  const yAxisTxt = [s.yLabel, s.yUnit ? `(${s.yUnit})` : ""].filter(Boolean).join(" ");

  return (
    <AbsoluteFill style={{ opacity: exitOf(tl, dur) }}>
      <SceneTitle text={s.title} brand={brand} tl={tl} />
      {yAxisTxt && (
        <div style={{ position: "absolute", top: 394, left: BOX.left - 8, right: 240, fontSize: 28, fontWeight: 700,
          color: brand.muted, opacity: gridK, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
          ↑ {yAxisTxt}
        </div>
      )}
      {s.year && (
        <div style={{ position: "absolute", top: 374, right: 86, fontSize: 64, fontWeight: 800, color: brand.accent,
          lineHeight: 1, opacity: 0.9 * gridK }}>{s.year}</div>
      )}

      <svg width={1080} height={1920} style={{ position: "absolute", opacity: gridK }}>
        {yTicks.map((v) => (
          <g key={`y${v}`}>
            <line x1={BOX.left} x2={BOX.right} y1={Y(v)} y2={Y(v)} stroke={brand.surface} strokeWidth={2} />
            <text x={BOX.left - 16} y={Y(v) + 9} fill={brand.muted} fontSize={26} fontWeight={600} textAnchor="end">
              {fmtDec(v, labelDec(v, 2))}
            </text>
          </g>
        ))}
        {xTicks.map((v) => (
          <g key={`x${v}`}>
            <line x1={X(v)} x2={X(v)} y1={BOX.top} y2={BOX.bottom} stroke={brand.surface} strokeWidth={2} />
            <text x={X(v)} y={BOX.bottom + 44} fill={brand.muted} fontSize={26} fontWeight={600} textAnchor="middle">
              {fmtDec(v, labelDec(v, 2))}
            </text>
          </g>
        ))}
        {/* Đường trung vị chia 4 góc phần tư */}
        <line x1={X(s.medX)} x2={X(s.medX)} y1={BOX.top} y2={BOX.bottom}
          stroke={brand.muted} strokeOpacity={0.5} strokeWidth={2.5} strokeDasharray="10 10" />
        <line x1={BOX.left} x2={BOX.right} y1={Y(s.medY)} y2={Y(s.medY)}
          stroke={brand.muted} strokeOpacity={0.5} strokeWidth={2.5} strokeDasharray="10 10" />
        <rect x={BOX.left} y={BOX.top} width={W} height={H} fill="none" stroke={brand.muted} strokeOpacity={0.45} strokeWidth={2.5} rx={6} />

        {order.map((idx, kOrder) => {
          const it = s.items[idx];
          const delay = (kOrder / Math.max(s.items.length, 1)) * span;
          const k = pop(tl, hook ? 0.05 + delay * 0.5 : 0.15 + delay, 0.35);
          if (k <= 0) return null;
          const px = X(it.x), py = Y(it.y);
          const pulse = it.strong ? 22 + ((tl * 48 + idx * 19) % 44) : 0;
          return (
            <g key={`d${idx}`}>
              {it.strong && (
                <circle cx={px} cy={py} r={pulse} fill="none" stroke={it.color} strokeWidth={3.5}
                  strokeOpacity={Math.min(k, 1) * (1 - (pulse - 22) / 44)} />
              )}
              <circle cx={px} cy={py} r={(it.strong ? 22 : 14) * Math.min(k, 1.1)} fill={it.color} fillOpacity={0.22} />
              <circle cx={px} cy={py} r={(it.strong ? 15 : 10) * k} fill={it.color}
                stroke={brand.background} strokeWidth={it.strong ? 4 : 3} />
            </g>
          );
        })}
      </svg>

      {order.map((idx, kOrder) => {
        const it = s.items[idx];
        const delay = (kOrder / Math.max(s.items.length, 1)) * span;
        const k = pop(tl, hook ? 0.05 + delay * 0.5 : 0.15 + delay, 0.35);
        if (k <= 0) return null;
        if (it.hideLabel) return null;   // hết chỗ đặt tên không đè ai (web._place_scatter_labels): chỉ hiện chấm
        const px = X(it.x), py = Y(it.y);
        // vị trí nhãn do Python tính sẵn (lx/ly/ax), tránh đè nhãn/chấm khác; props cũ không có thì đặt bên phải chấm
        const ax = it.ax ?? "start";
        const lx = it.lx ?? px + 20, ly = it.ly ?? py - (it.strong ? 34 : 16);
        const sc = Math.min(k, 1.08);
        return (
          <div key={`l${idx}`} style={{
            position: "absolute", top: ly,
            left: ax === "end" ? undefined : lx,
            right: ax === "end" ? 1080 - lx : undefined,
            transform: ax === "middle" ? `translateX(-50%) scale(${sc})` : `scale(${sc})`,
            transformOrigin: ax === "end" ? "right center" : ax === "middle" ? "center center" : "left center",
            opacity: Math.min(k, 1), lineHeight: 1.2,
            display: "flex", flexDirection: "column",
            alignItems: ax === "end" ? "flex-end" : ax === "middle" ? "center" : "flex-start",
            textShadow: "0 2px 12px rgba(0,0,0,0.92)", whiteSpace: "nowrap",
          }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8,
              fontSize: it.strong ? 32 : 25, fontWeight: it.strong ? 800 : 700, color: it.color }}>
              {it.flag && <Img src={staticFile(`flags/${it.flag}.svg`)}
                style={{ width: it.strong ? 38 : 30, height: it.strong ? 28 : 22, borderRadius: 4 }} />}
              <span>{it.label}</span>
            </div>
            {it.strong && (
              <div style={{ fontSize: 23, fontWeight: 700, color: brand.text, opacity: 0.92 }}>
                {it.xShown} · {it.yShown}
              </div>
            )}
          </div>
        );
      })}

      {xAxisTxt && (
        <div style={{ position: "absolute", top: BOX.bottom + 76, left: BOX.left, right: 1080 - BOX.right,
          textAlign: "center", fontSize: 28, fontWeight: 700, color: brand.muted, opacity: gridK,
          whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
          {xAxisTxt} →
        </div>
      )}
    </AbsoluteFill>
  );
};
