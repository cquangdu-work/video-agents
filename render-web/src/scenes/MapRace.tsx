import React from "react";
import { AbsoluteFill, Easing, Img, staticFile } from "remotion";
import { BarRaceScene, Brand, MapLabel, MapScene } from "../types";
import { clamp01, lerp, pop, ramp } from "../lib/anim";
import { LANG } from "../lib/locale";
import { HookContext, SceneTitle } from "./Generic";

// BẢN ĐỒ và CUỘC ĐUA SỐ LIỆU. Mọi hình học do Python tính (src/render/web_map.py) — kể cả
// Hoàng Sa, Trường Sa luôn có mặt, cùng màu Việt Nam, có tên. Ở đây chỉ tô màu và chuyển động.
// Hoạt hình xong trước ~70% cảnh (Kiểm định chụp khung ở 85%).

type P<S> = { s: S; brand: Brand; tl: number; dur: number };
const exitOf = (tl: number, dur: number) => 1 - ramp(tl, dur - 0.15, dur);
/** Ước bề ngang chữ đậm (px): chữ Hàn ~1 em, chữ Latin có dấu ~0,6 em — cùng cách tính với web._text_px. */
const textW = (text: string, size: number) =>
  Array.from(text).reduce((acc, ch) => acc + size * ((ch.codePointAt(0) ?? 0) >= 0x1100 ? 0.98 : 0.6), 0);

/** Mép trái nhãn số (bản đồ châu Á): đặt quanh điểm Python chọn ở vùng biển trống, không tràn mép phải. */
const tagLeft = (c: { label: string; value: string; x: number }) => {
  const w = Math.max(c.label.length * 0.56 * 35, c.value.length * 0.62 * 50);
  return Math.min(c.x - 60, 1046 - w);
};

const Label: React.FC<{ l: MapLabel; brand: Brand }> = ({ l, brand }) => (
  <text x={l.x} y={l.y + l.size * 0.35} fontSize={l.size} fontWeight={800} fill={l.color} textAnchor={l.anchor}
    stroke={brand.background} strokeWidth={5} paintOrder="stroke" strokeLinejoin="round">{l.text}</text>
);

export const MapView: React.FC<P<MapScene>> = ({ s, brand, tl, dur }) => {
  // Cảnh MỞ ĐẦU (26/11/2026): bản đồ tô gần xong ngay khung đầu, viền nước mình + bảng số hiện trong ~0,5 giây.
  // Đo thật: tô dần tới giây ~2,5 làm khung 0 gần như màn hình tối, 37-63% người xem lướt qua ngay giây đầu.
  // (Story.tsx đã cho cảnh mở đầu chạy trước HOOK_HEAD = 0,6 giây: tl ở khung đầu = 0,6.)
  // cảnh ĐỊNH VỊ (s.locator, 01/12/2026): một-hai nước, cảnh 2 giây -> tô + hiện tên trong ~0,9 giây như cảnh mở đầu
  const hook = React.useContext(HookContext) || !!s.locator;
  const fillStart = hook ? 0.1 : 0.35, fillSpan = hook ? 0.8 : Math.max(0.6, 0.4 * dur);
  const fillEnd = fillStart + fillSpan;
  const late = ramp(tl, fillEnd - 0.1, fillEnd + 0.4);
  // Cảnh mở đầu / định vị: khung đầu zoom sâu vào nước/vùng tâm điểm (focusOrigin) kèm vòng sóng sáng để người xem
  // trên điện thoại thấy rõ ngay từ khung 0, rồi thu mượt về 1.0x trước 60% cảnh (Kiểm định chụp ở 85% thấy trọn bản đồ).
  const pullSpan = Math.min(1.9, 0.58 * dur);
  const startZoom = s.region === "world" || s.region === "kr_sgg" ? 1.95 : 1.5;
  const cam = hook && s.focusOrigin
    ? lerp(startZoom, 1.0, ramp(tl, 0.45, 0.45 + pullSpan, Easing.out(Easing.cubic)))
    : lerp(1.0, 1.035, ramp(tl, 0, dur, Easing.linear));
  const defaultOrigin = s.region === "world" ? "540px 720px" : s.region === "kr" || s.region === "kr_sgg" ? "540px 690px"
    : s.region === "vn" ? "540px 815px" : "540px 790px";
  const origin = hook && s.focusOrigin ? `${s.focusOrigin[0]}px ${s.focusOrigin[1]}px` : defaultOrigin;
  const ringK = hook && s.focusOrigin ? ramp(tl, 0.45, 1.85, Easing.out(Easing.cubic)) : 0;
  const glow = 0.5 + 0.5 * Math.sin(tl * 4);
  const inset = s.inset;
  return (
    <AbsoluteFill style={{ opacity: exitOf(tl, dur) }}>
      <SceneTitle text={s.title} brand={brand} tl={tl} />
      <svg width={1080} height={1920} style={{ position: "absolute" }}>
        <g style={{ transform: `scale(${cam})`, transformOrigin: origin }}>
          {s.context && (
            <>
              <defs>
                <linearGradient id="ctxfade" gradientUnits="userSpaceOnUse" x1={0} x2={0}
                  y1={s.contextFade?.[0] ?? 0} y2={s.contextFade?.[1] ?? 0}>
                  <stop offset="0" stopColor={brand.muted} stopOpacity={0} />
                  <stop offset="1" stopColor={brand.muted} stopOpacity={0.22} />
                </linearGradient>
              </defs>
              <path d={s.context} fill="url(#ctxfade)" opacity={ramp(tl, 0, 0.35)} stroke="none" />
            </>
          )}
          {s.base && <path d={s.base} fill={brand.surface} fillOpacity={0.55 * ramp(tl, 0, 0.35)} stroke="none" />}
          <path d={s.outline} fill="none" stroke={brand.muted} strokeOpacity={0.45 * ramp(tl, 0, 0.35)} strokeWidth={1} />
          {s.fills.map((f) => {
            // tô từ thấp lên cao: mắt theo được thứ hạng
            const a = fillStart + f.k * (fillSpan - 0.3);
            const o = ramp(tl, a, a + 0.3);
            return (
              <g key={f.code} opacity={o}>
                <path d={f.d} fill={f.color} stroke={brand.background} strokeWidth={0.8} />
                {f.dot && <circle cx={f.dot[0]} cy={f.dot[1]} r={f.dot[2]} fill={f.color} />}
              </g>
            );
          })}
          {s.borders && <path d={s.borders} fill="none" stroke={brand.background} strokeWidth={2.4} strokeLinejoin="round" />}
          {/* Hoàng Sa, Trường Sa: hiện ngay từ đầu cùng nền bản đồ, cùng màu Việt Nam */}
          {s.islands.map(([x, y], i) => <circle key={`i${i}`} cx={x} cy={y}
            r={s.region === "world" ? 1.8 : s.region === "kr" || s.region === "kr_sgg" ? 6 : s.region === "vn" ? 4.5 : 3.4}
            fill={s.islandColors?.[i] ?? s.islandColor} />)}
          {s.islandLabels.map((l) => <Label key={l.text} l={l} brand={brand} />)}
          {s.marks.map((m, i) => (
            <g key={`m${i}`} opacity={late}>
              <path d={m.d} fill="none" stroke={m.color} strokeOpacity={0.35 * glow} strokeWidth={12} strokeLinejoin="round" />
              <path d={m.d} fill="none" stroke={m.color} strokeWidth={s.region === "asia" ? 4 : 3} strokeLinejoin="round" />
            </g>
          ))}
          {ringK > 0 && ringK < 1 && s.focusOrigin && (
            <circle cx={s.focusOrigin[0]} cy={s.focusOrigin[1]} r={18 + 95 * ringK} fill="none"
              stroke={brand.accent} strokeWidth={3.5 * (1 - ringK)} strokeOpacity={0.85 * (1 - ringK)} />
          )}
          {s.names?.map((l) => <g key={`n${l.text}`} opacity={late}><Label l={l} brand={brand} /></g>)}
          {s.callouts?.map((c, i) => {
            const k = pop(tl, fillEnd + 0.1 + i * 0.15, 0.4);
            return k > 0 ? <line key={`cl${i}`} x1={tagLeft(c) - 8} y1={c.y} x2={c.to[0]} y2={c.to[1]} stroke={c.color}
              strokeWidth={3} opacity={Math.min(k, 1)} /> : null;
          })}
          {inset && (() => {
            const [[x0, y0], [x1, y1]] = inset.frame;
            const [[m0x, m0y], [m1x, m1y]] = inset.mark;
            const k = ramp(tl, fillEnd - 0.2, fillEnd + 0.3, Easing.out(Easing.cubic));
            return (
              <g opacity={k}>
                <rect x={m0x} y={m0y} width={m1x - m0x} height={m1y - m0y} fill="none" stroke={brand.text} strokeWidth={2} />
                {inset.lines !== false && <line x1={m0x} y1={m1y} x2={x0} y2={y0} stroke={brand.muted} strokeWidth={1.5} />}
                {inset.lines !== false && <line x1={m1x} y1={m1y} x2={x1} y2={y0} stroke={brand.muted} strokeWidth={1.5} />}
                <g style={{ transform: `translateY(${(1 - k) * 40}px)` }}>
                  <rect x={x0} y={y0} width={x1 - x0} height={y1 - y0} fill={inset.background} stroke={brand.muted} strokeWidth={2} rx={8} />
                  {inset.shapes.map((sh, i) => (
                    <path key={`s${i}`} d={sh.d} fill={sh.fill ?? "none"} stroke={sh.stroke}
                      strokeWidth={sh.vn ? 2.5 : 1} strokeOpacity={sh.fill ? 1 : 0.5} />
                  ))}
                  {inset.islands.map(([x, y], i) => <circle key={`ii${i}`} cx={x} cy={y} r={3.6} fill={s.islandColor} />)}
                  {inset.labels.map((l) => <Label key={l.text} l={l} brand={brand} />)}
                </g>
              </g>
            );
          })()}
        </g>
      </svg>

      {s.callouts?.map((c, i) => {
        const k = pop(tl, fillEnd + 0.1 + i * 0.15, 0.4);
        const left = tagLeft(c);
        return (
          <div key={`c${i}`} style={{ position: "absolute", left, top: c.y - 54, transform: `scale(${k})`,
            transformOrigin: "left center", textShadow: "0 2px 10px rgba(0,0,0,0.9)" }}>
            <div style={{ fontSize: 35, fontWeight: 800, color: c.color }}>{c.label}</div>
            <div style={{ fontSize: 50, fontWeight: 800, color: c.color, lineHeight: 1 }}>{c.value}</div>
          </div>
        );
      })}

      {s.panel?.map((r, i) => {
        const k = pop(tl, fillEnd + 0.15 + i * 0.15, 0.4);
        const narrow = (s.panelWidth ?? 620) < 500;
        const step = narrow ? 80 : 95;
        // tên dài ("Cao nhất: Cộng hòa Dân chủ Congo") thu chữ cho vừa bề ngang bảng thay vì bị cắt "…" (bảng bản đồ
        // thế giới hẹp lại 500 px từ 05/12/2026 để ô phóng to tránh cột nút của Shorts)
        const labelBase = narrow ? 31 : 33;
        const labelSize = Math.max(24, Math.min(labelBase, labelBase * ((s.panelWidth ?? 620) - 6) / Math.max(textW(r.label, labelBase), 1)));
        return (
          <div key={`p${i}`} style={{ position: "absolute", left: s.panelLeft ?? 60, top: (s.panelTop ?? 1066) + i * step,
            width: s.panelWidth ?? 620,
            transform: `translateX(${(1 - Math.min(k, 1)) * -40}px)`, opacity: Math.min(k, 1) }}>
            <div style={{ fontSize: labelSize, fontWeight: 800, color: r.color, whiteSpace: "nowrap", overflow: "hidden",
              textOverflow: "ellipsis" }}>{r.label}</div>
            <div style={{ display: "flex", alignItems: "baseline", gap: narrow ? 10 : 14, whiteSpace: "nowrap" }}>
              <span style={{ fontSize: narrow ? 46 : 50, fontWeight: 800, color: r.color, lineHeight: 1.05 }}>{r.value}</span>
              <span style={{ fontSize: narrow ? 25 : 30, fontWeight: 700, color: brand.text, overflow: "hidden",
                textOverflow: "ellipsis" }}>{r.pos}</span>
            </div>
          </div>
        );
      })}

      {s.legend && (() => {
        const lg = s.legend!;
        const world = s.region === "world";
        const side = world || lg.left !== undefined; // thế giới / 17 시도: canh trái ở một cột
        const k = ramp(tl, fillEnd - 0.1, fillEnd + 0.4);
        return (
          <div style={{ position: "absolute", top: lg.y, left: side ? (lg.left ?? 60) : 0, right: side ? undefined : 0,
            width: side ? (lg.width ?? 620) : undefined,
            display: "flex", flexDirection: "column", alignItems: side ? "flex-start" : "center", gap: 6, opacity: k }}>
            <div style={{ display: "flex", alignItems: "center", gap: 12, fontSize: 29, fontWeight: 800, color: brand.text }}>
              <span>{lg.lo}</span>
              <div style={{ display: "flex" }}>{lg.stops.map((c, i) => <div key={i} style={{ width: lg.stop ?? 34, height: 20, background: c }} />)}</div>
              <span>{lg.hi}</span>
            </div>
            <div style={{ fontSize: 27, fontWeight: 600, color: brand.muted }}>{lg.caption}</div>
          </div>
        );
      })()}
    </AbsoluteFill>
  );
};

// ------------------------------------------------------------------------- cuộc đua
export const BarRace: React.FC<P<BarRaceScene>> = ({ s, brand, tl, dur }) => {
  const n = s.items.length, legs = Math.max(s.years.length - 1, 1);
  const top = 400, rowH = Math.min(84, 800 / Math.max(n, 1)), barH = rowH * 0.62;
  const BAR_X = 416, BAR_W = 480;
  // chạy hết các mốc trong [0,5 giây .. 75% cảnh] rồi dừng ở năm cuối; chặng có vượt hạng đi chậm hơn (s.legEnds)
  const span = Math.max(0.75 * dur, 1.0) - 0.5;
  const u = ramp(tl, 0.5, 0.5 + span, Easing.linear);
  const ends = s.legEnds && s.legEnds.length === legs
    ? s.legEnds : Array.from({ length: legs }, (_, idx) => (idx + 1) / legs);
  let k = legs - 1;
  for (let idx = 0; idx < legs - 1; idx++) {
    if (u < ends[idx]) { k = idx; break; }
  }
  const e0 = k === 0 ? 0 : ends[k - 1], e1 = ends[k];
  const f = Easing.inOut(Easing.cubic)(clamp01((u - e0) / Math.max(e1 - e0, 1e-6)));
  const started = tl >= 0.5;
  const shownIdx = started ? Math.min(k + 1, s.years.length - 1) : 0; // số + năm đổi NGAY đầu chặng
  const layout = (j: number) => {
    const vals = s.items.map((it) => it.values[j]);
    const vmax = Math.max(...vals, 1e-9);
    const order = vals.map((_, i) => i).sort((a, b) => vals[b] - vals[a]);
    const rank: number[] = [];
    order.forEach((i, r) => { rank[i] = r; });
    return s.items.map((_, i) => ({ y: top + rank[i] * rowH, w: Math.max((vals[i] / vmax) * BAR_W, 4), r: rank[i] }));
  };
  const a = layout(started ? k : 0), b = layout(started ? Math.min(k + 1, s.years.length - 1) : 0);
  const appear = ramp(tl, 0, 0.4);
  // NHÃN VƯỢT (24/11/2026: chuyển động phải giúp hiểu số liệu): chặng nước "ta" vượt nước khác -> "↑ vượt …" bám
  // theo thanh, giữ 1,4 giây; nhiều lần vượt sát nhau thì hiện lần mới nhất
  const legT = (leg: number) => {
    const a0 = leg > 0 ? ends[Math.min(leg - 1, ends.length - 1)] : 0;
    const a1 = ends[Math.min(leg, ends.length - 1)];
    return 0.5 + 0.5 * (a0 + a1) * span;
  };
  const ev = [...(s.overtakes ?? [])].reverse().find((e) => tl >= legT(e.leg) && tl <= legT(e.leg) + 1.4);
  return (
    <AbsoluteFill style={{ opacity: exitOf(tl, dur) }}>
      <SceneTitle text={s.title} brand={brand} tl={tl} />
      {s.items.map((it, i) => {
        const y = lerp(a[i].y, b[i].y, f), w = lerp(a[i].w, b[i].w, f);
        // hạng đổi ĐÚNG MỘT lần ở giữa chặng (Math.round(lerp) từng làm hai thanh đang đổi chỗ cùng hiện một số hạng)
        const curRank = (f < 0.5 ? a[i].r : b[i].r) + 1;
        // tên dài ("Vương quốc Anh", "Cộng hòa Séc"...) nhỏ chữ lại để không đè lên huy hiệu hạng (x 34–86)
        const labelSize = (it.strong ? 32 : 28) - (it.label.length > 12 ? 6 : 0);
        return (
          <div key={i} style={{ position: "absolute", top: y, left: 0, width: 1080, height: rowH, opacity: appear }}>
            <div style={{ position: "absolute", left: 34, width: 52, top: (rowH - 40) / 2, height: 40, borderRadius: 10,
              background: it.strong ? brand.accent : brand.surface, color: it.strong ? brand.background : brand.muted,
              fontSize: 24, fontWeight: 800, display: "flex", alignItems: "center", justifyContent: "center" }}>
              {curRank}
            </div>
            <div style={{ position: "absolute", right: 1080 - BAR_X + 14, top: (rowH - 40) / 2, display: "flex",
              alignItems: "center", gap: 10, fontSize: labelSize, fontWeight: it.strong ? 800 : 600,
              color: it.ink, whiteSpace: "nowrap", maxWidth: BAR_X - 14 - 96 }}>
              {it.flag && <Img src={staticFile(`flags/${it.flag}.svg`)}
                style={{ width: 40, height: 30, borderRadius: 4, flexShrink: 0 }} />}
              <span style={{ overflow: "hidden", textOverflow: "ellipsis", minWidth: 0 }}>{it.label}</span>
            </div>
            <div style={{ position: "absolute", left: BAR_X, top: (rowH - barH) / 2, width: w, height: barH, borderRadius: 8,
              background: it.strong ? `linear-gradient(90deg, ${it.fill}aa, ${it.fill})` : it.fill,
              opacity: it.strong ? 1 : 0.5, boxShadow: it.strong ? `0 0 30px ${it.fill}55` : undefined }} />
            <div style={{ position: "absolute", left: BAR_X + w + 12, top: (rowH - 40) / 2, fontSize: 32, fontWeight: 800,
              color: it.ink }}>{it.shown[shownIdx]}</div>
            {ev && ev.item === i && (() => {
              const eStart = legT(ev.leg), k2 = Math.min(ramp(tl, eStart, eStart + 0.25), 1 - ramp(tl, eStart + 1.15, eStart + 1.4));
              const text = LANG === "ko" ? `↑ ${ev.passed.join("·")} 추월` : `↑ vượt ${ev.passed.join(", ")}`;
              // Đặt SAU con số của thanh nếu đủ chỗ; không thì nép vào khe PHÍA TRÊN thanh, chữ nhỏ hơn — nước ta đang vượt
              // lên nên khe dưới là chỗ hai thanh đổi chỗ cắt nhau, khe trên đứng yên. (Bản cũ kẹp left <= 700: thanh dài thì
              // nhãn đè mất con số của chính nước đang vượt — chạy thử 02/12/2026.)
              const after = BAR_X + w + 12 + textW(it.shown[shownIdx], 32) + 16;
              const fitsAfter = after + textW(text, 30) + 28 <= 1066;
              const pos = fitsAfter
                ? { left: after, top: (rowH - 46) / 2, fontSize: 30, padding: "4px 14px" }
                : { left: BAR_X + 8, top: (rowH - barH) / 2 - 29, fontSize: 21, padding: "1px 10px" };
              return (
                <div style={{ position: "absolute", left: pos.left, top: pos.top, opacity: k2, maxWidth: 1066 - pos.left,
                  overflow: "hidden", textOverflow: "ellipsis", zIndex: 2,
                  transform: `translateY(${(1 - k2) * 10}px)`, fontSize: pos.fontSize, fontWeight: 800, color: brand.background,
                  background: brand.good, borderRadius: 12, padding: pos.padding, whiteSpace: "nowrap" }}>
                  {text}
                </div>
              );
            })()}
          </div>
        );
      })}
      {/* năm ở y ~1080-1300: lùi khỏi dải ~175 px bên phải mà cột nút Thích/Bình luận của Shorts che (05/12/2026) */}
      <div style={{ position: "absolute", right: 190, top: top + n * rowH + 6, fontSize: 104, fontWeight: 800,
        color: brand.muted, opacity: appear, lineHeight: 1 }}>{s.years[shownIdx]}</div>
      {s.unit && <div style={{ position: "absolute", left: 70, top: top + n * rowH + 40, fontSize: 28, fontWeight: 600,
        color: brand.muted, opacity: appear }}>{s.unit}</div>}
    </AbsoluteFill>
  );
};
