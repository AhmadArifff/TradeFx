import type {
  IChartApi,
  IPrimitivePaneRenderer,
  IPrimitivePaneView,
  ISeriesApi,
  ISeriesPrimitive,
  SeriesAttachedParameter,
  Time,
  UTCTimestamp,
} from 'lightweight-charts'
import type { ChartCandle } from '~/types/database'
import type { RrPositionBox, RrPositionOutcome } from './rrPositionEval'

export type RrDragHandle = 'TP' | 'ENTRY' | 'SL' | 'END_TIME' | 'START_TIME' | null

export interface RrHandleCoords {
  tp: { x: number; y: number }
  entry: { x: number; y: number }
  sl: { x: number; y: number }
  endTime: { x: number; y: number }
  startTime: { x: number; y: number }
}

interface RrRenderState {
  box: RrPositionBox | null
  outcome: RrPositionOutcome | null
  candles: ChartCandle[]
  barSeconds: number
  digits: number
  activeHandle: RrDragHandle
  hoveredHandle: RrDragHandle
  displayTimezone: string
}

export function timeToCanvasX(
  chart: IChartApi,
  targetSec: number,
  candles: ChartCandle[],
  barSeconds: number,
): number | null {
  const ts = chart.timeScale()
  const safeBar = Math.max(60, barSeconds || 900)
  const lastCandle = candles.length > 0 ? candles[candles.length - 1] : null

  // For timestamps within or at historical candles, use exact chart coordinate first
  if (!lastCandle || targetSec <= lastCandle.time) {
    const direct = ts.timeToCoordinate(targetSec as UTCTimestamp)
    if (direct !== null) return Number(direct)
  }

  if (candles.length < 2) return null
  // Compute real pixel width per bar from the last 2 visible candles (scales cleanly into rightOffset future space!)
  let a1: { t: number; x: number } | null = null
  let a2: { t: number; x: number } | null = null
  for (let i = candles.length - 1; i >= 0; i--) {
    const x = ts.timeToCoordinate(candles[i].time as UTCTimestamp)
    if (x !== null) {
      if (!a2) {
        a2 = { t: candles[i].time, x: Number(x) }
      } else if (candles[i].time !== a2.t) {
        a1 = { t: candles[i].time, x: Number(x) }
        break
      }
    }
  }
  if (!a1 || !a2) return null

  const pxPerBar = (a2.x - a1.x) / Math.max(1, (a2.t - a1.t) / safeBar)
  const deltaBars = (targetSec - a2.t) / safeBar
  return a2.x + deltaBars * pxPerBar
}

export function canvasXToTime(
  chart: IChartApi,
  cssX: number,
  candles: ChartCandle[],
  barSeconds: number,
): number | null {
  const ts = chart.timeScale()
  const direct = ts.coordinateToTime(cssX)
  if (typeof direct === 'number') return direct
  if (candles.length < 2) return null

  const safeBar = Math.max(60, barSeconds || 900)
  let a1: { t: number; x: number } | null = null
  let a2: { t: number; x: number } | null = null
  for (let i = candles.length - 1; i >= 0; i--) {
    const x = ts.timeToCoordinate(candles[i].time as UTCTimestamp)
    if (x !== null) {
      if (!a2) {
        a2 = { t: candles[i].time, x: Number(x) }
      } else if (candles[i].time !== a2.t) {
        a1 = { t: candles[i].time, x: Number(x) }
        break
      }
    }
  }
  if (!a1 || !a2 || Math.abs(a2.x - a1.x) < 1e-6) return null

  const pxPerBar = (a2.x - a1.x) / Math.max(1, (a2.t - a1.t) / safeBar)
  if (Math.abs(pxPerBar) < 1e-6) return null
  const deltaBars = Math.round((cssX - a2.x) / pxPerBar)
  return a2.t + deltaBars * safeBar
}

function formatHitClock(unixSec: number, tz: string): string {
  try {
    return new Intl.DateTimeFormat('id-ID', {
      timeZone: tz || 'Asia/Jakarta',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    }).format(new Date(unixSec * 1000))
  } catch {
    return ''
  }
}

class RrBoxRenderer implements IPrimitivePaneRenderer {
  constructor(
    private readonly getState: () => RrRenderState,
    private readonly getChart: () => IChartApi | null,
    private readonly getSeries: () => ISeriesApi<'Candlestick'> | null,
    private readonly onHandlesComputed: (coords: RrHandleCoords | null) => void,
  ) {}

  draw(target: {
    useBitmapCoordinateSpace: (
      cb: (scope: {
        context: CanvasRenderingContext2D
        bitmapSize: { width: number; height: number }
        horizontalPixelRatio: number
        verticalPixelRatio: number
      }) => void,
    ) => void
  }) {
    const ch = this.getChart()
    const ser = this.getSeries()
    const st = this.getState()
    if (!ch || !ser || !st.box) {
      this.onHandlesComputed(null)
      return
    }

    const box = st.box
    const x1Css = timeToCanvasX(ch, box.startTime, st.candles, st.barSeconds)
    const x2Css = timeToCanvasX(ch, box.endTime, st.candles, st.barSeconds)
    const yEntryCss = ser.priceToCoordinate(box.entryPrice)
    const yTpCss = ser.priceToCoordinate(box.takeProfit)
    const ySlCss = ser.priceToCoordinate(box.stopLoss)

    if (
      x1Css === null ||
      x2Css === null ||
      yEntryCss === null ||
      yTpCss === null ||
      ySlCss === null
    ) {
      this.onHandlesComputed(null)
      return
    }

    const leftCss = Math.min(x1Css, x2Css)
    const minVisibleWidth = box.source === 'AUTO_PLAN' ? 96 : 36
    const rightCss = Math.max(leftCss + minVisibleWidth, Math.max(x1Css, x2Css))
    const midXCss = (leftCss + rightCss) / 2

    this.onHandlesComputed({
      tp: { x: midXCss, y: Number(yTpCss) },
      entry: { x: midXCss, y: Number(yEntryCss) },
      sl: { x: midXCss, y: Number(ySlCss) },
      endTime: { x: rightCss, y: Number(yEntryCss) },
      startTime: { x: leftCss, y: Number(yEntryCss) },
    })

    target.useBitmapCoordinateSpace((scope) => {
      const ctx = scope.context
      const hR = scope.horizontalPixelRatio
      const vR = scope.verticalPixelRatio

      const left = Math.round(leftCss * hR)
      const right = Math.round(rightCss * hR)
      const boxW = Math.max(right - left, Math.round(24 * hR))
      const yEntry = Math.round(Number(yEntryCss) * vR)
      const yTp = Math.round(Number(yTpCss) * vR)
      const ySl = Math.round(Number(ySlCss) * vR)

      ctx.save()

      // 1. Green Profit Zone (Entry -> TP)
      const tpTop = Math.min(yEntry, yTp)
      const tpH = Math.max(Math.abs(yTp - yEntry), Math.round(4 * vR))
      ctx.fillStyle = 'rgba(16, 185, 129, 0.24)'
      ctx.fillRect(left, tpTop, boxW, tpH)
      ctx.strokeStyle = 'rgba(16, 185, 129, 0.90)'
      ctx.lineWidth = Math.max(1, Math.round(1.5 * vR))
      ctx.beginPath()
      ctx.moveTo(left, yTp)
      ctx.lineTo(left + boxW, yTp)
      ctx.stroke()

      // 2. Red Risk Zone (Entry -> SL)
      const slTop = Math.min(yEntry, ySl)
      const slH = Math.max(Math.abs(ySl - yEntry), Math.round(4 * vR))
      ctx.fillStyle = 'rgba(239, 68, 68, 0.26)'
      ctx.fillRect(left, slTop, boxW, slH)
      ctx.strokeStyle = 'rgba(239, 68, 68, 0.90)'
      ctx.lineWidth = Math.max(1, Math.round(1.5 * vR))
      ctx.beginPath()
      ctx.moveTo(left, ySl)
      ctx.lineTo(left + boxW, ySl)
      ctx.stroke()

      // 3. Entry Separator Line (Gold/Amber)
      ctx.strokeStyle = '#f59e0b'
      ctx.lineWidth = Math.max(1, Math.round(1.75 * vR))
      ctx.beginPath()
      ctx.moveTo(left, yEntry)
      ctx.lineTo(left + boxW, yEntry)
      ctx.stroke()

      // 4. Crisp Blue Direction Arrow (Entry Start -> TP End, TradingView style)
      const arrowX1 = left + Math.round(4 * hR)
      const arrowY1 = yEntry
      const arrowX2 = left + boxW - Math.round(4 * hR)
      const arrowY2 = yTp
      ctx.strokeStyle = '#3b82f6'
      ctx.fillStyle = '#3b82f6'
      ctx.lineWidth = Math.max(2, Math.round(2.5 * vR))
      ctx.beginPath()
      ctx.moveTo(arrowX1, arrowY1)
      ctx.lineTo(arrowX2, arrowY2)
      ctx.stroke()

      const angle = Math.atan2(arrowY2 - arrowY1, arrowX2 - arrowX1)
      const headLen = Math.round(10 * Math.min(hR, vR))
      ctx.beginPath()
      ctx.moveTo(arrowX2, arrowY2)
      ctx.lineTo(
        arrowX2 - headLen * Math.cos(angle - Math.PI / 6),
        arrowY2 - headLen * Math.sin(angle - Math.PI / 6),
      )
      ctx.lineTo(
        arrowX2 - headLen * Math.cos(angle + Math.PI / 6),
        arrowY2 - headLen * Math.sin(angle + Math.PI / 6),
      )
      ctx.closePath()
      ctx.fill()

      // 5. Labels inside TP & SL zones + Hit Status Pill
      const fontSize = Math.round(10.5 * vR)
      ctx.font = `700 ${fontSize}px ui-monospace, SFMono-Regular, Menlo, monospace`
      ctx.textBaseline = 'middle'

      const out = st.outcome
      if (out) {
        const tpText = `TP +${out.tpPoints}pt | RR 1:${out.rrRatio.toFixed(2)}`
        const slText = `SL -${out.slPoints}pt`
        const padX = Math.round(6 * hR)
        const textX = left + padX

        if (tpH >= fontSize + Math.round(6 * vR)) {
          ctx.fillStyle = '#d1fae5'
          ctx.fillText(tpText, textX, tpTop + Math.round(fontSize * 0.85))
        }
        if (slH >= fontSize + Math.round(6 * vR)) {
          ctx.fillStyle = '#fee2e2'
          ctx.fillText(slText, textX, slTop + slH - Math.round(fontSize * 0.85))
        }

        // First-Hit Marker & Outcome Pill
        let pillText = 'WAIT ENTRY'
        let pillBg = '#0284c7'
        if (out.status === 'TP_HIT') {
          const clk = out.hitTime ? ` @ ${formatHitClock(out.hitTime, st.displayTimezone)}` : ''
          pillText = `TP HIT DULUAN${clk} (+${out.rrRatio.toFixed(2)}R)`
          pillBg = '#059669'
        } else if (out.status === 'SL_HIT') {
          const clk = out.hitTime ? ` @ ${formatHitClock(out.hitTime, st.displayTimezone)}` : ''
          pillText = `SL HIT DULUAN${clk} (-1.00R)`
          pillBg = '#dc2626'
        } else if (out.status === 'RUNNING') {
          pillText = `RUNNING (${out.currentR >= 0 ? '+' : ''}${out.currentR.toFixed(2)}R)`
          pillBg = out.currentR >= 0 ? '#0d9488' : '#d97706'
        }

        const pillW = ctx.measureText(pillText).width + Math.round(14 * hR)
        const pillH = fontSize + Math.round(8 * vR)
        const boxTopOverall = Math.min(tpTop, slTop)
        const pillX = Math.max(Math.round(6 * hR), Math.min(left, scope.bitmapSize.width - pillW - Math.round(8 * hR)))
        const pillY = Math.max(Math.round(4 * vR), boxTopOverall - pillH - Math.round(4 * vR))
        ctx.fillStyle = pillBg
        ctx.fillRect(pillX, pillY, pillW, pillH)
        ctx.fillStyle = '#ffffff'
        ctx.fillText(pillText, pillX + Math.round(7 * hR), pillY + pillH / 2)

        // Draw Hit Point Circle on the exact candle where TP/SL was hit
        if ((out.status === 'TP_HIT' || out.status === 'SL_HIT') && out.hitTime && out.hitPrice) {
          const hitXCss = timeToCanvasX(ch, out.hitTime, st.candles, st.barSeconds)
          const hitYCss = ser.priceToCoordinate(out.hitPrice)
          if (hitXCss !== null && hitYCss !== null) {
            const hx = Math.round(hitXCss * hR)
            const hy = Math.round(Number(hitYCss) * vR)
            ctx.beginPath()
            ctx.arc(hx, hy, Math.round(6 * Math.min(hR, vR)), 0, Math.PI * 2)
            ctx.fillStyle = out.status === 'TP_HIT' ? '#10b981' : '#ef4444'
            ctx.fill()
            ctx.strokeStyle = '#ffffff'
            ctx.lineWidth = Math.max(1.5, Math.round(2 * vR))
            ctx.stroke()
          }
        }
      }

      // 6. Interactive Drag Handles (TP, ENTRY, SL, LEFT/START, RIGHT/END)
      const handles: Array<{ key: RrDragHandle; x: number; y: number; color: string }> = [
        { key: 'TP', x: Math.round(midXCss * hR), y: yTp, color: '#10b981' },
        { key: 'ENTRY', x: Math.round(midXCss * hR), y: yEntry, color: '#f59e0b' },
        { key: 'SL', x: Math.round(midXCss * hR), y: ySl, color: '#ef4444' },
        { key: 'START_TIME', x: left, y: yEntry, color: '#38bdf8' },
        { key: 'END_TIME', x: left + boxW, y: yEntry, color: '#38bdf8' },
      ]

      for (const h of handles) {
        const isActive = st.activeHandle === h.key || st.hoveredHandle === h.key
        const r = Math.round((isActive ? 6.5 : 5) * Math.min(hR, vR))
        ctx.beginPath()
        ctx.arc(h.x, h.y, r, 0, Math.PI * 2)
        ctx.fillStyle = isActive ? '#ffffff' : h.color
        ctx.fill()
        ctx.strokeStyle = isActive ? h.color : '#0b0e11'
        ctx.lineWidth = Math.max(1.5, Math.round(2 * vR))
        ctx.stroke()
      }

      ctx.restore()
    })
  }
}

export class RrPositionBoxPrimitive implements ISeriesPrimitive<Time> {
  private _param: SeriesAttachedParameter<Time> | null = null
  private _handles: RrHandleCoords | null = null
  private _state: RrRenderState = {
    box: null,
    outcome: null,
    candles: [],
    barSeconds: 900,
    digits: 2,
    activeHandle: null,
    hoveredHandle: null,
    displayTimezone: 'Asia/Jakarta',
  }

  private readonly view: IPrimitivePaneView = {
    zOrder: () => 'top',
    renderer: () =>
      new RrBoxRenderer(
        () => this._state,
        () => this._param?.chart ?? null,
        () => (this._param?.series as ISeriesApi<'Candlestick'> | null) ?? null,
        (coords) => {
          this._handles = coords
        },
      ),
  }

  attached(param: SeriesAttachedParameter<Time>) {
    this._param = param
  }

  detached() {
    this._param = null
    this._handles = null
  }

  updateAllViews() {
    // Dynamically projected on each canvas paint
  }

  setState(next: Partial<RrRenderState>) {
    this._state = { ...this._state, ...next }
    this._param?.requestUpdate()
  }

  hitTestHandle(cssX: number, cssY: number, radius = 13): RrDragHandle {
    const h = this._handles
    if (!h) return null
    const checks: Array<{ key: RrDragHandle; pt: { x: number; y: number } }> = [
      { key: 'END_TIME', pt: h.endTime },
      { key: 'START_TIME', pt: h.startTime },
      { key: 'TP', pt: h.tp },
      { key: 'SL', pt: h.sl },
      { key: 'ENTRY', pt: h.entry },
    ]
    for (const c of checks) {
      const dx = cssX - c.pt.x
      const dy = cssY - c.pt.y
      if (dx * dx + dy * dy <= radius * radius) {
        return c.key
      }
    }
    return null
  }

  paneViews(): readonly IPrimitivePaneView[] {
    return [this.view]
  }
}
