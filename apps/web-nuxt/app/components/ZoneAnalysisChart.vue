<script setup lang="ts">
import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  LineSeries,
  LineStyle,
  createChart,
  type IChartApi,
  type IPriceLine,
  type IPrimitivePaneRenderer,
  type IPrimitivePaneView,
  type ISeriesApi,
  type ISeriesPrimitive,
  type SeriesAttachedParameter,
  type Time,
  type UTCTimestamp,
} from 'lightweight-charts'
import type {
  ChartCandle,
  ChartEmaPoint,
  ChartZone,
  EntryPlanAnalysis,
  PathForecast,
  TradeRecord,
} from '~/types/database'
import {
  RrPositionBoxPrimitive,
  canvasXToTime,
  type RrDragHandle,
} from '~/utils/rrBoxPrimitive'
import type { RrPositionBox, RrPositionOutcome } from '~/utils/rrPositionEval'

const props = defineProps<{
  seriesKey: string
  timeframe: string
  candles: ChartCandle[]
  zones: ChartZone[]
  emaSeries: ChartEmaPoint[]
  emaPeriod: number
  openTrades: TradeRecord[]
  entryPlan: EntryPlanAnalysis | null
  forecast: PathForecast | null
  rrBox: RrPositionBox | null
  rrOutcome: RrPositionOutcome | null
  barSeconds: number
  priceDigits: number
  pointSize: number
  showZones: boolean
  showEma: boolean
  showOrders: boolean
  showEntryPlan: boolean
  showForecast: boolean
  showRrBox: boolean
  highlightedZoneId: string | null
  displayTimezone: string
}>()

const emit = defineEmits<{
  'update:rrBox': [box: RrPositionBox]
}>()

const { theme } = useTheme()
const chartContainer = ref<HTMLElement | null>(null)
const dragCursor = ref<string>('default')

let chart: IChartApi | null = null
let candleSeries: ISeriesApi<'Candlestick'> | null = null
let emaLine: ISeriesApi<'Line'> | null = null
let forecastPrimaryLine: ISeriesApi<'Line'> | null = null
let forecastAltLine: ISeriesApi<'Line'> | null = null
let activePriceLines: IPriceLine[] = []
let resizeObserver: ResizeObserver | null = null
let lastFittedKey = ''
let activeDragHandle: RrDragHandle = null
let hoveredDragHandle: RrDragHandle = null
let dragStartBox: RrPositionBox | null = null
let dragStartPrice = 0
let dragStartTime = 0

interface ZoneDrawItem {
  id: string
  label: string
  polarity: 'BULL' | 'BEAR'
  low: number
  high: number
  startTime: number
  highlighted: boolean
  isProjected?: boolean
}

class ZoneBoxesRenderer implements IPrimitivePaneRenderer {
  constructor(
    private readonly getItems: () => ZoneDrawItem[],
    private readonly getChart: () => IChartApi | null,
    private readonly getSeries: () => ISeriesApi<'Candlestick'> | null,
    private readonly getColors: () => { bull: string; bear: string; accent: string },
  ) {}

  draw(target: { useBitmapCoordinateSpace: (cb: (scope: { context: CanvasRenderingContext2D; bitmapSize: { width: number; height: number }; horizontalPixelRatio: number; verticalPixelRatio: number }) => void) => void }) {
    const ch = this.getChart()
    const ser = this.getSeries()
    const items = this.getItems()
    if (!ch || !ser || items.length === 0) return

    const colors = this.getColors()
    const timeScale = ch.timeScale()

    target.useBitmapCoordinateSpace((scope) => {
      const ctx = scope.context
      const hRatio = scope.horizontalPixelRatio
      const vRatio = scope.verticalPixelRatio
      const fullWidth = scope.bitmapSize.width

      ctx.save()
      for (const z of items) {
        const yHigh = ser.priceToCoordinate(z.high)
        const yLow = ser.priceToCoordinate(z.low)
        if (yHigh === null || yLow === null) continue

        const top = Math.round(Math.min(yHigh, yLow) * vRatio)
        const bottom = Math.round(Math.max(yHigh, yLow) * vRatio)
        const boxHeight = Math.max(bottom - top, Math.round(4 * vRatio))

        const rawX = timeScale.timeToCoordinate(z.startTime as UTCTimestamp)
        const left = rawX !== null ? Math.max(0, Math.round(rawX * hRatio)) : 0
        const width = Math.max(fullWidth - left, 0)
        if (width <= 0) continue

        const baseHex = z.isProjected ? '#a855f7' : z.polarity === 'BULL' ? colors.bull : colors.bear
        const fillAlpha = z.highlighted ? 0.34 : z.isProjected ? 0.16 : 0.18
        const strokeAlpha = z.highlighted ? 1.0 : 0.85

        ctx.fillStyle = hexToRgba(baseHex, fillAlpha)
        ctx.fillRect(left, top, width, boxHeight)

        ctx.strokeStyle = z.highlighted ? colors.accent : hexToRgba(baseHex, strokeAlpha)
        ctx.lineWidth = Math.max(1, Math.round((z.highlighted ? 2.5 : 1.5) * vRatio))
        if (z.isProjected) {
          ctx.setLineDash([Math.round(5 * hRatio), Math.round(4 * hRatio)])
        } else {
          ctx.setLineDash([])
        }
        ctx.strokeRect(left + 0.5, top + 0.5, width - 1, boxHeight - 1)
        ctx.setLineDash([])

        // Draw crisp inline zone label at top-right inside the zone box
        const fontSize = Math.round(10 * vRatio)
        ctx.font = `700 ${fontSize}px ui-monospace, SFMono-Regular, Menlo, monospace`
        const text = z.label
        const textW = ctx.measureText(text).width
        const padX = Math.round(6 * hRatio)
        const padY = Math.round(3 * vRatio)
        const badgeW = textW + padX * 2
        const badgeH = fontSize + padY * 2
        const maxBadgeX = Math.max(Math.round(4 * hRatio), fullWidth - badgeW - Math.round(8 * hRatio))
        const badgeX = Math.min(Math.max(left + padX, maxBadgeX), maxBadgeX)
        const badgeY = top + Math.round(2 * vRatio)

        ctx.fillStyle = z.highlighted ? colors.accent : hexToRgba(baseHex, 0.9)
        ctx.fillRect(badgeX, badgeY, badgeW, badgeH)
        ctx.fillStyle = z.highlighted ? '#0b0e11' : '#ffffff'
        ctx.textBaseline = 'top'
        ctx.fillText(text, badgeX + padX, badgeY + padY)
      }
      ctx.restore()
    })
  }
}

class ZoneBoxesPrimitive implements ISeriesPrimitive<Time> {
  private _param: SeriesAttachedParameter<Time> | null = null
  private items: ZoneDrawItem[] = []
  private colors = { bull: '#10b981', bear: '#ef4444', accent: '#f59e0b' }

  private readonly view: IPrimitivePaneView = {
    zOrder: () => 'bottom',
    renderer: () =>
      new ZoneBoxesRenderer(
        () => this.items,
        () => this._param?.chart ?? null,
        () => (this._param?.series as ISeriesApi<'Candlestick'> | null) ?? null,
        () => this.colors,
      ),
  }

  attached(param: SeriesAttachedParameter<Time>) {
    this._param = param
  }

  detached() {
    this._param = null
  }

  updateAllViews() {
    // Re-computed dynamically on each render frame via priceToCoordinate / timeToCoordinate
  }

  setData(items: ZoneDrawItem[], colors: { bull: string; bear: string; accent: string }) {
    this.items = items
    this.colors = colors
    this._param?.requestUpdate()
  }

  paneViews(): readonly IPrimitivePaneView[] {
    return [this.view]
  }
}

const zonePrimitive = new ZoneBoxesPrimitive()
const rrBoxPrimitive = new RrPositionBoxPrimitive()

function hexToRgba(color: string, alpha: number): string {
  const c = color.trim()
  if (c.startsWith('#')) {
    const raw = c.slice(1)
    const full = raw.length === 3 ? raw.split('').map((x) => x + x).join('') : raw
    const r = Number.parseInt(full.slice(0, 2), 16)
    const g = Number.parseInt(full.slice(2, 4), 16)
    const b = Number.parseInt(full.slice(4, 6), 16)
    if (!Number.isNaN(r) && !Number.isNaN(g) && !Number.isNaN(b)) {
      return `rgba(${r}, ${g}, ${b}, ${alpha})`
    }
  }
  return `rgba(16, 185, 129, ${alpha})`
}

function readThemePalette() {
  if (!import.meta.client) {
    return {
      surface: '#131722',
      text: '#94a3b8',
      border: '#242b3d',
      bull: '#10b981',
      bear: '#ef4444',
      accent: '#f59e0b',
    }
  }
  const styles = getComputedStyle(document.documentElement)
  const pick = (name: string, fallback: string) => styles.getPropertyValue(name).trim() || fallback
  return {
    surface: pick('--tfx-surface', '#131722'),
    text: pick('--tfx-text-secondary', '#94a3b8'),
    border: pick('--tfx-border', '#242b3d'),
    bull: pick('--tfx-profit', '#10b981'),
    bear: pick('--tfx-loss', '#ef4444'),
    accent: pick('--tfx-accent', '#f59e0b'),
  }
}

function formatTimeWib(timeSec: number): string {
  try {
    return new Intl.DateTimeFormat('id-ID', {
      timeZone: props.displayTimezone || 'Asia/Jakarta',
      day: '2-digit',
      month: 'short',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    }).format(new Date(timeSec * 1000))
  } catch {
    return new Date(timeSec * 1000).toISOString().slice(5, 16)
  }
}

function applyThemeAndSeries() {
  if (!chart || !candleSeries || !emaLine) return
  const pal = readThemePalette()

  chart.applyOptions({
    layout: {
      background: { type: ColorType.Solid, color: pal.surface },
      textColor: pal.text,
      fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace',
      fontSize: 11,
    },
    grid: {
      vertLines: { color: hexToRgba(pal.border, 0.45) },
      horzLines: { color: hexToRgba(pal.border, 0.45) },
    },
    rightPriceScale: {
      borderColor: pal.border,
    },
    timeScale: {
      borderColor: pal.border,
      timeVisible: true,
      secondsVisible: false,
      rightOffset: 18,
      tickMarkFormatter: (t: Time) => {
        if (typeof t === 'number') {
          try {
            const isDaily = props.timeframe === 'D1'
            return new Intl.DateTimeFormat('id-ID', {
              timeZone: props.displayTimezone || 'Asia/Jakarta',
              ...(isDaily
                ? { day: '2-digit', month: 'short' }
                : { hour: '2-digit', minute: '2-digit', hour12: false }),
            }).format(new Date(t * 1000))
          } catch {
            return ''
          }
        }
        return ''
      },
    },
    localization: {
      timeFormatter: (t: Time) => (typeof t === 'number' ? formatTimeWib(t) : String(t)),
    },
  })

  candleSeries.applyOptions({
    upColor: pal.bull,
    downColor: pal.bear,
    wickUpColor: pal.bull,
    wickDownColor: pal.bear,
    borderVisible: false,
    priceFormat: {
      type: 'price',
      precision: props.priceDigits,
      minMove: props.pointSize || 0.01,
    },
  })

  emaLine.applyOptions({
    color: pal.accent,
    lineWidth: 2,
    visible: props.showEma,
    priceLineVisible: false,
    lastValueVisible: true,
    title: `EMA ${props.emaPeriod}`,
  })

  const candleData = props.candles.map((c) => ({
    time: c.time as UTCTimestamp,
    open: c.open,
    high: c.high,
    low: c.low,
    close: c.close,
  }))
  candleSeries.setData(candleData)

  const emaData = props.emaSeries.map((e) => ({
    time: e.time as UTCTimestamp,
    value: e.value,
  }))
  emaLine.setData(emaData)

  // Render Future Forecast Primary & Alternative Paths
  if (forecastPrimaryLine && forecastAltLine) {
    if (props.showForecast && props.forecast) {
      forecastPrimaryLine.applyOptions({
        color: '#a855f7',
        lineWidth: 2,
        lineStyle: LineStyle.Dashed,
        visible: true,
        priceLineVisible: false,
        lastValueVisible: true,
        pointMarkersVisible: true,
        pointMarkersRadius: 4,
        title: `PROYEKSI (${props.forecast.primary_probability_pct}%)`,
      })
      forecastPrimaryLine.setData(
        props.forecast.primary_path.map((p) => ({
          time: p.time as UTCTimestamp,
          value: p.value,
        })),
      )

      forecastAltLine.applyOptions({
        color: pal.text,
        lineWidth: 1,
        lineStyle: LineStyle.Dotted,
        visible: true,
        priceLineVisible: false,
        lastValueVisible: false,
        pointMarkersVisible: true,
        pointMarkersRadius: 3,
        title: `ALT (${props.forecast.alt_probability_pct}%)`,
      })
      forecastAltLine.setData(
        props.forecast.alt_path.map((p) => ({
          time: p.time as UTCTimestamp,
          value: p.value,
        })),
      )
    } else {
      forecastPrimaryLine.applyOptions({ visible: false })
      forecastPrimaryLine.setData([])
      forecastAltLine.applyOptions({ visible: false })
      forecastAltLine.setData([])
    }
  }

  // Render translucent Zone Marking boxes (+ optional Projected Target Zone)
  const zoneItems: ZoneDrawItem[] = props.showZones
    ? props.zones.map((z) => ({
        id: z.id,
        label: z.label,
        polarity: z.polarity,
        low: z.low,
        high: z.high,
        startTime: z.start_time,
        highlighted: props.highlightedZoneId === z.id,
      }))
    : []
  if (props.showForecast && props.forecast?.projected_zone) {
    const pz = props.forecast.projected_zone
    zoneItems.push({
      id: 'PROJECTED_TARGET_ZONE',
      label: pz.label,
      polarity: pz.polarity,
      low: pz.low,
      high: pz.high,
      startTime: pz.start_time,
      highlighted: false,
      isProjected: true,
    })
  }
  zonePrimitive.setData(zoneItems, { bull: pal.bull, bear: pal.bear, accent: pal.accent })

  // Render Interactive TradingView RR Position Box (Green TP / Red SL / Blue Arrow / Handles)
  rrBoxPrimitive.setState({
    box: props.showRrBox ? props.rrBox : null,
    outcome: props.showRrBox ? props.rrOutcome : null,
    candles: props.candles,
    barSeconds: props.barSeconds,
    digits: props.priceDigits,
    activeHandle: activeDragHandle,
    hoveredHandle: hoveredDragHandle,
    displayTimezone: props.displayTimezone,
  })

  // Clear and re-draw active Open Position lines (Entry, SL, TP)
  for (const pl of activePriceLines) {
    candleSeries.removePriceLine(pl)
  }
  activePriceLines = []

  if (props.showEntryPlan && props.entryPlan) {
    const plan = props.entryPlan
    activePriceLines.push(
      candleSeries.createPriceLine({
        price: plan.entry_price,
        color: '#38bdf8',
        lineWidth: 1,
        lineStyle: LineStyle.Dotted,
        axisLabelVisible: true,
        title: `PLAN ${plan.side} (${plan.grade_label} ${plan.score})`,
      }),
    )
    activePriceLines.push(
      candleSeries.createPriceLine({
        price: plan.stop_loss,
        color: pal.bear,
        lineWidth: 1,
        lineStyle: LineStyle.SparseDotted,
        axisLabelVisible: true,
        title: 'PLAN SL',
      }),
    )
    activePriceLines.push(
      candleSeries.createPriceLine({
        price: plan.take_profit,
        color: pal.bull,
        lineWidth: 1,
        lineStyle: LineStyle.SparseDotted,
        axisLabelVisible: true,
        title: `PLAN TP (1:${plan.rr_ratio})`,
      }),
    )
  }

  if (props.showOrders) {
    for (const pos of props.openTrades) {
      activePriceLines.push(
        candleSeries.createPriceLine({
          price: Number(pos.open_price),
          color: pal.accent,
          lineWidth: 2,
          lineStyle: LineStyle.Solid,
          axisLabelVisible: true,
          title: `${pos.side} ${pos.filled_volume} (#${pos.mt5_position_id})`,
        }),
      )
      if (pos.stop_loss) {
        activePriceLines.push(
          candleSeries.createPriceLine({
            price: Number(pos.stop_loss),
            color: pal.bear,
            lineWidth: 1,
            lineStyle: LineStyle.Dashed,
            axisLabelVisible: true,
            title: `SL #${pos.mt5_position_id}`,
          }),
        )
      }
      if (pos.take_profit) {
        activePriceLines.push(
          candleSeries.createPriceLine({
            price: Number(pos.take_profit),
            color: pal.bull,
            lineWidth: 1,
            lineStyle: LineStyle.Dashed,
            axisLabelVisible: true,
            title: `TP #${pos.mt5_position_id}`,
          }),
        )
      }
    }
  }

  if (lastFittedKey !== props.seriesKey) {
    chart.timeScale().fitContent()
    lastFittedKey = props.seriesKey
  }
}

onMounted(() => {
  if (!chartContainer.value) return
  chart = createChart(chartContainer.value, {
    width: chartContainer.value.clientWidth || 640,
    height: 430,
    crosshair: { mode: CrosshairMode.Normal },
    handleScroll: { mouseWheel: true, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: false },
    handleScale: { axisPressedMouseMove: true, mouseWheel: true, pinch: true },
  })
  candleSeries = chart.addSeries(CandlestickSeries, {})
  candleSeries.attachPrimitive(zonePrimitive)
  candleSeries.attachPrimitive(rrBoxPrimitive)
  emaLine = chart.addSeries(LineSeries, {})
  forecastPrimaryLine = chart.addSeries(LineSeries, {})
  forecastAltLine = chart.addSeries(LineSeries, {})

  applyThemeAndSeries()

  resizeObserver = new ResizeObserver((entries) => {
    for (const entry of entries) {
      if (chart && entry.contentRect.width > 0) {
        chart.applyOptions({ width: Math.floor(entry.contentRect.width) })
      }
    }
  })
  resizeObserver.observe(chartContainer.value)
})

watch(
  () => [
    props.candles,
    props.zones,
    props.emaSeries,
    props.openTrades,
    props.entryPlan,
    props.forecast,
    props.rrBox,
    props.rrOutcome,
    props.showZones,
    props.showEma,
    props.showOrders,
    props.showEntryPlan,
    props.showForecast,
    props.showRrBox,
    props.highlightedZoneId,
    props.priceDigits,
    theme.value,
  ],
  () => {
    nextTick(() => applyThemeAndSeries())
  },
  { deep: true },
)

function cursorForHandle(h: RrDragHandle): string {
  if (h === 'END_TIME' || h === 'START_TIME') return 'ew-resize'
  if (h === 'TP' || h === 'SL') return 'ns-resize'
  if (h === 'ENTRY') return 'move'
  return 'default'
}

function getLocalCoords(ev: PointerEvent): { x: number; y: number } | null {
  const el = chartContainer.value
  if (!el) return null
  const rect = el.getBoundingClientRect()
  return { x: ev.clientX - rect.left, y: ev.clientY - rect.top }
}

function onPointerDown(ev: PointerEvent) {
  if (!props.showRrBox || !props.rrBox || !chart || !candleSeries) return
  const pt = getLocalCoords(ev)
  if (!pt) return
  const hit = rrBoxPrimitive.hitTestHandle(pt.x, pt.y)
  if (!hit) return

  activeDragHandle = hit
  dragStartBox = { ...props.rrBox }
  const px = candleSeries.coordinateToPrice(pt.y)
  dragStartPrice = px !== null ? Number(px) : props.rrBox.entryPrice
  dragStartTime =
    canvasXToTime(chart, pt.x, props.candles, props.barSeconds) ?? props.rrBox.startTime

  chart.applyOptions({ handleScroll: false, handleScale: false })
  ;(ev.currentTarget as HTMLElement | null)?.setPointerCapture?.(ev.pointerId)
  dragCursor.value = cursorForHandle(hit)
  rrBoxPrimitive.setState({ activeHandle: hit })
  ev.preventDefault()
}

function onPointerMove(ev: PointerEvent) {
  if (!props.showRrBox || !props.rrBox || !chart || !candleSeries) return
  const pt = getLocalCoords(ev)
  if (!pt) return

  if (!activeDragHandle || !dragStartBox) {
    const hover = rrBoxPrimitive.hitTestHandle(pt.x, pt.y)
    if (hover !== hoveredDragHandle) {
      hoveredDragHandle = hover
      dragCursor.value = cursorForHandle(hover)
      rrBoxPrimitive.setState({ hoveredHandle: hover })
    }
    return
  }

  const next: RrPositionBox = { ...dragStartBox, source: 'MANUAL' }
  const minStep = Math.max(props.pointSize * 5, 1e-4)
  const safeBar = Math.max(60, props.barSeconds || 900)
  const curPrice = candleSeries.coordinateToPrice(pt.y)
  const curTime = canvasXToTime(chart, pt.x, props.candles, safeBar)

  if (activeDragHandle === 'TP' && curPrice !== null) {
    const p = Number(curPrice)
    next.takeProfit =
      next.side === 'BUY'
        ? Number(Math.max(next.entryPrice + minStep, p).toFixed(props.priceDigits))
        : Number(Math.min(next.entryPrice - minStep, p).toFixed(props.priceDigits))
  } else if (activeDragHandle === 'SL' && curPrice !== null) {
    const p = Number(curPrice)
    next.stopLoss =
      next.side === 'BUY'
        ? Number(Math.min(next.entryPrice - minStep, p).toFixed(props.priceDigits))
        : Number(Math.max(next.entryPrice + minStep, p).toFixed(props.priceDigits))
  } else if (activeDragHandle === 'ENTRY' && curPrice !== null) {
    const dp = Number(curPrice) - dragStartPrice
    next.entryPrice = Number((dragStartBox.entryPrice + dp).toFixed(props.priceDigits))
    next.stopLoss = Number((dragStartBox.stopLoss + dp).toFixed(props.priceDigits))
    next.takeProfit = Number((dragStartBox.takeProfit + dp).toFixed(props.priceDigits))
    if (curTime !== null) {
      const dt = Math.round((curTime - dragStartTime) / safeBar) * safeBar
      next.startTime = dragStartBox.startTime + dt
      next.endTime = dragStartBox.endTime + dt
    }
  } else if (activeDragHandle === 'END_TIME' && curTime !== null) {
    next.endTime = Math.max(next.startTime + safeBar, curTime)
  } else if (activeDragHandle === 'START_TIME' && curTime !== null) {
    next.startTime = Math.min(next.endTime - safeBar, curTime)
  }

  emit('update:rrBox', next)
}

function onPointerUp(ev: PointerEvent) {
  if (!activeDragHandle) return
  activeDragHandle = null
  dragStartBox = null
  chart?.applyOptions({
    handleScroll: { mouseWheel: true, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: false },
    handleScale: { axisPressedMouseMove: true, mouseWheel: true, pinch: true },
  })
  ;(ev.currentTarget as HTMLElement | null)?.releasePointerCapture?.(ev.pointerId)
  dragCursor.value = 'default'
  rrBoxPrimitive.setState({ activeHandle: null })
}

onBeforeUnmount(() => {
  resizeObserver?.disconnect()
  resizeObserver = null
  chart?.remove()
  chart = null
  candleSeries = null
  emaLine = null
  forecastPrimaryLine = null
  forecastAltLine = null
  activePriceLines = []
})
</script>

<template>
  <div class="w-full overflow-hidden rounded-btn border border-subtle bg-surface">
    <div
      ref="chartContainer"
      class="w-full h-[430px] touch-pan-y select-none"
      :style="{ cursor: dragCursor }"
      @pointerdown="onPointerDown"
      @pointermove="onPointerMove"
      @pointerup="onPointerUp"
      @pointercancel="onPointerUp"
    />
  </div>
</template>
