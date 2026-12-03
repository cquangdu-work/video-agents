import React from "react";
import { AbsoluteFill } from "remotion";
import { Brand, Finding } from "../types";
import { pop, ramp } from "../lib/anim";

// THẺ PHÁT HIỆN cuối video (24/11/2026, Du: "mỗi video phải có một phát hiện đáng nhớ", "hình ảnh phải đẹp ngay cả
// khi tắt âm thanh"). Chữ = câu mở đầu đã qua mọi cổng kiểm số (src/render/web.finding_of), con số lớn = số chính của
// câu đó. Người tắt tiếng / xem lặp lại vẫn mang về đúng một điều.
// opening: THẺ MỞ ĐẦU (24/11/2026) — cùng nội dung, hiện ĐỦ ngay khung đầu (người xem quyết định lướt trong 1-2 giây)
// rồi mờ đi trong 0,3 giây cuối, mở ra cảnh đầu đã chạy sẵn. Thẻ cuối = thẻ đầu -> video phát lặp liền mạch.
// withText (thẻ cuối): false khi phụ đề câu cuối đang chạy — hai khối chữ khác nhau cùng lúc thì người xem không đọc
// kịp cái nào (khung cuối video 30/11/2026: câu mở đầu trên thẻ + phụ đề "mạng an toàn" + lời mời theo dõi).
// Cỡ chữ của con số lớn: vừa khung (03/12/2026 — hai cỡ cố định 182/144px + nowrap làm "24 điểm phần trăm" (~1.470px)
// hay "1,234달러" (~900px) tràn khỏi thẻ rộng 844px). Ước bề rộng theo loại ký tự: chữ Hàn ~0,95em, khoảng trắng ~0,3em,
// chữ số / Latin / dấu ~0,6em (Be Vietnam Pro đậm); cỡ trong khoảng 72px..max.
const widthEm = (text: string) => [...text].reduce((w, ch) =>
  w + (/[가-힣]/.test(ch) ? 0.95 : ch === " " ? 0.3 : 0.6), 0);
const fitSize = (text: string, max: number, room: number) =>
  Math.max(72, Math.min(max, Math.floor(room / Math.max(widthEm(text), 1))));

export const FindingCard: React.FC<{ f: Finding; brand: Brand; t: number; opening?: number; withText?: boolean }> = (
  { f, brand, t, opening, withText = true }) => {
  const start = opening ? 0 : f.start, end = opening ? opening : f.end;
  if (t < start || t > end + 0.05) return null;
  const tl = t - start;
  const out = opening ? 1 - ramp(t, end - 0.3, end) : 1;
  const bg = (opening ? 1 : ramp(tl, 0, 0.35)) * out;
  const num = opening ? out : pop(tl, 0.15, 0.5);
  const txt = (opening ? 1 : ramp(tl, 0.45, 0.9)) * out;
  const cta = !opening && f.cta ? ramp(tl, 0.35, 0.7) : 0;
  const long = f.text.length > 70;
  if (opening) {
    return (
      <AbsoluteFill style={{ background: `${brand.background}${Math.round(bg * 250).toString(16).padStart(2, "0")}`,
        display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", padding: "0 80px" }}>
        <div style={{ fontSize: 34, fontWeight: 800, letterSpacing: "0.22em", color: brand.accent, opacity: bg,
          border: `3px solid ${brand.accent}`, borderRadius: 999, padding: "8px 26px", marginTop: -140 }}>{f.label}</div>
        {f.value && (
          <div style={{ marginTop: 40, fontSize: fitSize(f.value, 190, 920), fontWeight: 800, lineHeight: 1,
            color: brand.accent, transform: `scale(${num})`, textShadow: `0 0 70px ${brand.accent}66`,
            whiteSpace: "nowrap" }}>{f.value}</div>
        )}
        <div style={{ marginTop: 44, fontSize: long ? 50 : 58, fontWeight: 800, lineHeight: 1.3, color: brand.text,
          textAlign: "center", wordBreak: "keep-all", opacity: txt, transform: `translateY(${(1 - txt) * 24}px)` }}>{f.text}</div>
      </AbsoluteFill>
    );
  }
  // Thẻ cuối: kính mờ nổi gọn ở vùng giữa-trên, giữ bản đồ/biểu đồ đã vẽ ẩn hiện phía sau (không che tối đen 100% khung)
  return (
    <AbsoluteFill style={{ background: `rgba(6, 10, 20, ${(0.56 * bg).toFixed(3)})`,
      backdropFilter: `blur(${Math.round(10 * bg)}px)`,
      display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", padding: "0 56px" }}>
      <div style={{ width: "100%", maxWidth: 940, marginTop: withText ? -80 : -150, padding: "52px 48px",
        borderRadius: 36, background: `${brand.surface}e8`, border: `2.5px solid ${brand.accent}77`,
        boxShadow: `0 24px 80px rgba(0,0,0,0.7), 0 0 60px ${brand.accent}22`,
        display: "flex", flexDirection: "column", alignItems: "center", opacity: bg,
        transform: `translateY(${(1 - bg) * 28}px)` }}>
        <div style={{ fontSize: 32, fontWeight: 800, letterSpacing: "0.22em", color: brand.accent,
          border: `3px solid ${brand.accent}`, borderRadius: 999, padding: "6px 24px" }}>{f.label}</div>
        {f.value && (
          <div style={{ marginTop: 34, fontSize: fitSize(f.value, 182, 844), fontWeight: 800, lineHeight: 1,
            color: brand.accent, transform: `scale(${num})`, textShadow: `0 0 60px ${brand.accent}66`,
            whiteSpace: "nowrap" }}>{f.value}</div>
        )}
        {withText && (
          <div style={{ marginTop: 38, fontSize: long ? 48 : 54, fontWeight: 800, lineHeight: 1.3, color: brand.text,
            textAlign: "center", wordBreak: "keep-all", opacity: txt, transform: `translateY(${(1 - txt) * 20}px)` }}>{f.text}</div>
        )}
        {cta > 0 && (
          <div style={{ marginTop: 36, padding: "12px 26px", borderRadius: 999, background: `${brand.accent}22`,
            border: `2px solid ${brand.accent}99`, fontSize: 32, fontWeight: 700, color: brand.text, opacity: cta,
            transform: `translateY(${(1 - cta) * 14}px)`, textAlign: "center", wordBreak: "keep-all" }}>
            <span style={{ color: brand.accent, marginRight: 8 }}>🔔</span>{f.cta}
          </div>
        )}
      </div>
    </AbsoluteFill>
  );
};
