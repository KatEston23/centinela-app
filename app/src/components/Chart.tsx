import {
  CandlestickSeries, ColorType, createChart, createSeriesMarkers, CrosshairMode, LineSeries, LineStyle, PriceScaleMode,
  type AutoscaleInfo, type IChartApi, type Time,
} from "lightweight-charts";
import { useEffect, useRef, useState } from "preact/hooks";
import { number } from "../lib/format";
import type { Bar } from "../lib/types";

export interface Level { price: number; label: string; tone: "good" | "bad" | "neutral" }
export interface Marker { time: string; text: string; side: "buy" | "sell" }
export interface Line { label: string; points: [string, number][]; tone: "accent" | "muted" }

const css = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

/** Se vuelve a dibujar al cambiar de tema. */
function useThemeKey(): number {
  const [key, setKey] = useState(0);
  useEffect(() => {
    const bump = () => setKey((k) => k + 1);
    const observer = new MutationObserver(bump);
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    media.addEventListener("change", bump);
    return () => {
      observer.disconnect();
      media.removeEventListener("change", bump);
    };
  }, []);
  return key;
}

function base(element: HTMLElement): IChartApi {
  return createChart(element, {
    autoSize: true,
    layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: css("--muted"), attributionLogo: false },
    grid: { vertLines: { visible: false }, horzLines: { color: css("--line") } },
    rightPriceScale: { borderVisible: false },
    timeScale: { borderVisible: false },
    handleScroll: false,
    handleScale: false,
    crosshair: { mode: CrosshairMode.Hidden, vertLine: { visible: false, labelVisible: false }, horzLine: { visible: false, labelVisible: false } },
    localization: { locale: "es-ES", priceFormatter: (p: number) => number(p, Math.abs(p) < 1 ? 4 : 2) },
  });
}

export function Candles({ bars, levels = [], markers = [], label }: { bars: Bar[]; levels?: Level[]; markers?: Marker[]; label: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const theme = useThemeKey();
  useEffect(() => {
    if (!ref.current || bars.length === 0) return;
    const chart = base(ref.current);
    const series = chart.addSeries(CandlestickSeries, {
      upColor: css("--good"), downColor: css("--bad"), wickUpColor: css("--good"), wickDownColor: css("--bad"),
      borderVisible: false, priceLineVisible: false, lastValueVisible: false,
      // La escala incluye también los niveles (un objetivo lejano no puede quedar fuera)
      autoscaleInfoProvider: (original: () => AutoscaleInfo | null) => {
        const info = original();
        if (!info?.priceRange || levels.length === 0) return info;
        const prices = levels.map((l) => l.price);
        return {
          ...info,
          priceRange: {
            minValue: Math.min(info.priceRange.minValue, ...prices),
            maxValue: Math.max(info.priceRange.maxValue, ...prices),
          },
        };
      },
    });
    series.setData(bars.map((b) => ({ ...b, time: b.time as Time })));
    const tones = { good: css("--good"), bad: css("--bad"), neutral: css("--accent") };
    for (const level of levels) {
      series.createPriceLine({ price: level.price, title: level.label, color: tones[level.tone], lineStyle: LineStyle.Dashed, lineWidth: 1, axisLabelVisible: true });
    }
    createSeriesMarkers(series, markers.map((m) => ({
      time: m.time as Time, text: m.text, color: css("--text"),
      position: m.side === "buy" ? "belowBar" as const : "aboveBar" as const,
      shape: m.side === "buy" ? "arrowUp" as const : "arrowDown" as const,
    })));
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [bars, levels, markers, theme]);
  return <div class="chart" ref={ref} role="img" aria-label={label} />;
}

export function Lines({ lines, label, log = false }: { lines: Line[]; label: string; log?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  const theme = useThemeKey();
  useEffect(() => {
    if (!ref.current) return;
    const chart = base(ref.current);
    if (log) chart.priceScale("right").applyOptions({ mode: PriceScaleMode.Logarithmic });
    for (const line of lines) {
      const series = chart.addSeries(LineSeries, {
        color: css(line.tone === "accent" ? "--accent" : "--muted"), lineWidth: 2, priceLineVisible: false, lastValueVisible: false,
      });
      series.setData(line.points.map(([time, value]) => ({ time: time as Time, value })));
    }
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [lines, log, theme]);
  return (
    <figure>
      <div class="chart" ref={ref} role="img" aria-label={label} />
      <figcaption class="legend">
        {lines.map((l) => <span key={l.label}><i class={l.tone} />{l.label}</span>)}
      </figcaption>
    </figure>
  );
}
