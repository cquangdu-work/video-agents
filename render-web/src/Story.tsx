import React from "react";
import { AbsoluteFill, Audio, Sequence, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { loadFont } from "@remotion/google-fonts/BeVietnamPro";
import { loadFont as loadKR } from "@remotion/google-fonts/NotoSansKR";
import { LANG } from "./lib/locale";
import { Background } from "./components/Background";
import { Captions } from "./components/Captions";
import { ChartWorld } from "./components/ChartWorld";
import { FindingCard } from "./components/FindingCard";
import {
  BannerContext, BarChart, BigNumber, Clip, HookContext, LineChartTitle, LineSolo, PercentRing, SourceContext, SourceLine, Statement,
  Versus,
} from "./scenes/Generic";
import { BarRace, MapView } from "./scenes/MapRace";
import { HeroLine } from "./scenes/HeroLine";
import { Intro } from "./scenes/Intro";
import { Isotype } from "./scenes/Isotype";
import { Network } from "./scenes/Network";
import { Orbit } from "./scenes/Orbit";
import { Scatter } from "./scenes/Scatter";
import { Scene, StoryProps } from "./types";

// Font của bộ nhận diện (Be Vietnam Pro, giấy phép OFL) — tải lúc render, đủ dấu tiếng Việt.
const vi = loadFont("normal", { weights: ["500", "600", "700", "800"], subsets: ["vietnamese", "latin"] });
// Kênh tiếng Hàn: Be Vietnam Pro không có chữ Hàn -> Noto Sans KR (OFL) đứng sau cho chữ Hàn, chữ số/Latin vẫn
// dùng Be Vietnam Pro để giữ nhận diện kênh. Chỉ nạp khi video là tiếng Hàn (bộ chữ Hàn nặng).
const kr = LANG === "ko" ? loadKR("normal", { weights: ["500", "700", "800"], subsets: ["korean", "latin"] }) : null;
const fontFamily = kr ? `${vi.fontFamily}, ${kr.fontFamily}` : vi.fontFamily;

// Cảnh MỞ ĐẦU chạy hiệu ứng "đi trước" chừng này giây: khung hình đầu tiên đã có hình (cột, số) thay vì
// đang mọc từ 0 — người xem quyết định lướt đi trong 1-2 giây đầu (bản thử 19/11: khung 0 chỉ có tiêu đề).
// Cộng cả vào dur để hiệu ứng thoát cuối cảnh vẫn đúng lúc.
const HOOK_HEAD = 0.6;

const SceneView: React.FC<{ scene: Scene; brand: StoryProps["brand"] }> = ({ scene, brand }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const head = scene.hook ? HOOK_HEAD : 0;
  const tl = frame / fps + head, dur = scene.end - scene.start + head;
  const common = { brand, tl, dur };
  // Mốc tuyệt đối lấy từ Whisper (mục Orbit, chú thích số, nhịp HeroLine, Isotype) được các cảnh đổi sang giờ cục bộ
  // bằng "mốc - s.start", trong khi tl đã cộng head -> cảnh mở đầu bật sớm hơn lời đọc 0,6 giây (03/12/2026). Lùi start
  // cùng head để mọi phép đổi đó dùng cùng trục thời gian với tl.
  if (head) scene = { ...scene, start: scene.start - head };
  switch (scene.kind) {
    case "intro": return <Intro {...common} />;
    case "statement": return <Statement s={scene} {...common} />;
    case "big_number": return <BigNumber s={scene} {...common} />;
    case "versus": return <Versus s={scene} {...common} />;
    case "bar_chart": return <BarChart s={scene} {...common} />;
    case "percent": return <PercentRing s={scene} {...common} />;
    case "line_chart": return <LineChartTitle s={scene} {...common} />;
    case "clip": return <Clip s={scene} {...common} />;
    case "line_solo": return <LineSolo s={scene} {...common} />;
    case "map": return <MapView s={scene} {...common} />;
    case "bar_race": return <BarRace s={scene} {...common} />;
    case "scatter": return <Scatter s={scene} {...common} />;
    // cảnh riêng của bản demo #30
    case "isotype": return <Isotype s={scene} {...common} />;
    case "network": return <Network s={scene} {...common} />;
    case "orbit": return <Orbit s={scene} {...common} />;
    case "heroline": return <HeroLine s={scene} {...common} />;
  }
};

// Cảnh không có tiêu đề: dòng "Nguồn" đặt ở chỗ tiêu đề sẽ nằm (y 205). Cảnh có tiêu đề tự vẽ dòng này ngay dưới tiêu đề
// (SceneTitle / Title của Network). heroline, isotype (cảnh riêng của bản demo #30) có chữ của riêng nó ở y 200 -> bỏ.
const UNTITLED = new Set(["statement"]);

// Dấu nhận diện nhỏ ở góc trên trái, suốt video — thay cho thẻ intro 1,2 giây (bỏ từ 19/11/2026: giây
// đầu tiên là câu mở đầu). Cùng ý bộ nhận diện cũ: số "1" màu nhấn + tên kênh.
const CornerLogo: React.FC<{ brand: StoryProps["brand"] }> = ({ brand }) => (
  <div style={{ position: "absolute", top: 70, left: 56, display: "flex", alignItems: "center", gap: 14,
    opacity: 0.88 }}>
    <div style={{ width: 52, height: 52, borderRadius: 14, background: brand.accent, color: brand.background,
      fontSize: 38, fontWeight: 800, display: "flex", alignItems: "center", justifyContent: "center" }}>1</div>
    <div style={{ fontSize: 25, fontWeight: 800, letterSpacing: "0.08em", color: brand.text }}>{brand.channel}</div>
  </div>
);

// Huy hiệu loạt bài + số tập (#N) ở góc trên phải: cho người xem biết đây là một series định kỳ để bấm theo dõi.
const SeriesBadge: React.FC<{ text: string; brand: StoryProps["brand"] }> = ({ text, brand }) => {
  const [name, ep] = text.includes(" · ") ? text.split(" · ", 2) : [text, ""];
  return (
    <div style={{ position: "absolute", top: 72, right: 56, maxWidth: 460, padding: "8px 20px", borderRadius: 999,
      background: `${brand.surface}e0`, border: `2px solid ${brand.accent}77`, display: "flex", alignItems: "center",
      gap: 10, fontSize: 23, fontWeight: 800, whiteSpace: "nowrap", overflow: "hidden", opacity: 0.94 }}>
      <span style={{ color: brand.text, overflow: "hidden", textOverflow: "ellipsis" }}>{name}</span>
      {ep && <span style={{ color: brand.accent, flexShrink: 0 }}>{ep}</span>}
    </div>
  );
};

export const Story: React.FC<StoryProps> = ({ brand, scenes, words, source, sfx, world, hideCaptions, hideLogo,
  captionSize, finding, opening, seriesBadge, bannerHook }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;
  return (
    // keep-all (kế thừa xuống mọi cảnh): chữ Hàn chỉ xuống dòng ở khoảng trắng — mặc định Chrome ngắt giữa hai âm tiết
    // như chữ Hán ("인공지 / 능"); chữ Việt vốn ngắt ở khoảng trắng nên không đổi. overflowWrap: cụm quá dài vẫn xuống được.
    <AbsoluteFill style={{ fontFamily, color: brand.text, wordBreak: "keep-all", overflowWrap: "break-word" }}>
      <Background brand={brand} t={t} frame={frame} />
      {world && <ChartWorld world={world} scenes={scenes} t={t} brand={brand} />}
      {scenes.map((sc, i) => (
        <Sequence key={i} from={Math.round(sc.start * fps)} durationInFrames={Math.max(1, Math.round((sc.end - sc.start) * fps))}>
          <HookContext.Provider value={!!sc.hook}>
            <BannerContext.Provider value={sc.hook ? (bannerHook || "") : ""}>
              {/* nguồn từng cảnh (spec ghi riêng), không có thì nguồn chung; cảnh Manim lồng vào tự có chữ của nó */}
              <SourceContext.Provider value={sc.kind === "clip" ? "" : (sc.source || source || "")}>
                <SceneView scene={sc} brand={brand} />
                {UNTITLED.has(sc.kind) && (
                  <div style={{ position: "absolute", top: 205, left: 70, right: 70, display: "flex", justifyContent: "center" }}>
                    <SourceLine brand={brand} />
                  </div>
                )}
              </SourceContext.Provider>
            </BannerContext.Provider>
          </HookContext.Provider>
        </Sequence>
      ))}
      {/* 01/12/2026: một khối chữ mỗi lúc. Thẻ cuối có phụ đề câu cuối -> bỏ câu của thẻ (số lớn + nhãn + lời mời);
          thẻ đầu hiện đủ câu mở đầu = đúng lời đang đọc -> tạm ẩn phụ đề tới lúc thẻ mờ đi */}
      {finding && <FindingCard f={finding} brand={brand} t={t} withText={!!hideCaptions} />}
      {finding && opening ? <FindingCard f={finding} brand={brand} t={t} opening={opening} /> : null}
      {!hideLogo && !scenes.some((sc) => sc.kind === "intro") && <CornerLogo brand={brand} />}
      {!hideLogo && seriesBadge && !scenes.some((sc) => sc.kind === "intro") &&
        <SeriesBadge text={seriesBadge} brand={brand} />}
      {!hideCaptions && !(finding && opening && t < opening - 0.3) &&
        <Captions words={words} t={t} brand={brand} size={captionSize} />}
      {sfx.map((s, i) => (
        <Sequence key={`a${i}`} from={Math.round(s.at * fps)} durationInFrames={2 * fps}>
          <Audio src={staticFile(`sfx/${s.name}.wav`)} volume={s.volume} />
        </Sequence>
      ))}
    </AbsoluteFill>
  );
};
