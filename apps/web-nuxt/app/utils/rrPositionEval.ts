import type {
  ChartCandle,
  EntryPlanAnalysis,
  PathForecast,
  TradeRecord,
} from '~/types/database'

export interface RrPositionBox {
  side: 'BUY' | 'SELL'
  startTime: number
  endTime: number
  entryPrice: number
  stopLoss: number
  takeProfit: number
  source: 'AUTO_OPEN' | 'AUTO_PLAN' | 'MANUAL'
}

export type RrHitStatus = 'WAIT_ENTRY' | 'RUNNING' | 'TP_HIT' | 'SL_HIT'

export interface RrPositionOutcome {
  status: RrHitStatus
  entryTriggered: boolean
  entryTriggeredAt: number | null
  hitTime: number | null
  hitPrice: number | null
  rrRatio: number
  slPoints: number
  tpPoints: number
  currentR: number
  barsScanned: number
}

export function evaluateRrPosition(
  candles: ChartCandle[],
  box: RrPositionBox,
  pointSize: number,
): RrPositionOutcome {
  const safePoint = pointSize > 0 ? pointSize : 0.01
  const riskDist = Math.abs(box.entryPrice - box.stopLoss)
  const rewardDist = Math.abs(box.takeProfit - box.entryPrice)
  const rrRatio = riskDist > 0 ? Math.round((rewardDist / riskDist) * 100) / 100 : 0
  const slPoints = Math.round(riskDist / safePoint)
  const tpPoints = Math.round(rewardDist / safePoint)

  const minT = Math.min(box.startTime, box.endTime)
  const maxT = Math.max(box.startTime, box.endTime)

  const inWindow = candles.filter((c) => c.time >= minT && c.time <= maxT)
  if (inWindow.length === 0 || riskDist <= 0) {
    return {
      status: 'WAIT_ENTRY',
      entryTriggered: false,
      entryTriggeredAt: null,
      hitTime: null,
      hitPrice: null,
      rrRatio,
      slPoints,
      tpPoints,
      currentR: 0,
      barsScanned: 0,
    }
  }

  let entryTriggered = box.source === 'AUTO_OPEN'
  let entryTriggeredAt: number | null = entryTriggered ? inWindow[0].time : null
  let barsScanned = 0

  for (let i = 0; i < inWindow.length; i++) {
    const c = inWindow[i]
    barsScanned++

    if (!entryTriggered) {
      const touchesEntry = c.low <= box.entryPrice && c.high >= box.entryPrice
      const prevClose = i > 0 ? inWindow[i - 1].close : c.open
      const crossedGap =
        (prevClose < box.entryPrice && c.high >= box.entryPrice) ||
        (prevClose > box.entryPrice && c.low <= box.entryPrice)
      if (touchesEntry || crossedGap || (box.source === 'MANUAL' && i === 0)) {
        entryTriggered = true
        entryTriggeredAt = c.time
      } else {
        continue
      }
    }

    const hitSl = box.side === 'BUY' ? c.low <= box.stopLoss : c.high >= box.stopLoss
    const hitTp = box.side === 'BUY' ? c.high >= box.takeProfit : c.low <= box.takeProfit

    // Conservative tie-breaker: if same candle touches both SL & TP, count SL_HIT first
    if (hitSl) {
      return {
        status: 'SL_HIT',
        entryTriggered: true,
        entryTriggeredAt,
        hitTime: c.time,
        hitPrice: box.stopLoss,
        rrRatio,
        slPoints,
        tpPoints,
        currentR: -1,
        barsScanned,
      }
    }
    if (hitTp) {
      return {
        status: 'TP_HIT',
        entryTriggered: true,
        entryTriggeredAt,
        hitTime: c.time,
        hitPrice: box.takeProfit,
        rrRatio,
        slPoints,
        tpPoints,
        currentR: rrRatio,
        barsScanned,
      }
    }
  }

  if (!entryTriggered) {
    return {
      status: 'WAIT_ENTRY',
      entryTriggered: false,
      entryTriggeredAt: null,
      hitTime: null,
      hitPrice: null,
      rrRatio,
      slPoints,
      tpPoints,
      currentR: 0,
      barsScanned,
    }
  }

  const lastClose = inWindow[inWindow.length - 1].close
  const pnlDist = box.side === 'BUY' ? lastClose - box.entryPrice : box.entryPrice - lastClose
  const currentR = Math.round((pnlDist / riskDist) * 100) / 100

  return {
    status: 'RUNNING',
    entryTriggered: true,
    entryTriggeredAt,
    hitTime: null,
    hitPrice: null,
    rrRatio,
    slPoints,
    tpPoints,
    currentR,
    barsScanned,
  }
}

export function buildDefaultRrBox(
  candles: ChartCandle[],
  entryPlan: EntryPlanAnalysis | null,
  forecast: PathForecast | null,
  openTrades: TradeRecord[],
  barSeconds: number,
  digits: number,
): RrPositionBox | null {
  if (candles.length < 5) return null
  const lastCandle = candles[candles.length - 1]
  const safeBarSec = Math.max(60, barSeconds || 900)

  // Priority 1: Live Open MT5 position with valid SL & TP
  const livePos = openTrades.find((t) => t.stop_loss && t.take_profit)
  if (livePos && livePos.stop_loss && livePos.take_profit) {
    const openedSec = Math.floor(new Date(livePos.opened_at).getTime() / 1000)
    const snappedStart = Math.max(candles[0].time, Math.min(openedSec, lastCandle.time))
    return {
      side: livePos.side,
      startTime: snappedStart,
      endTime: lastCandle.time + safeBarSec * 6,
      entryPrice: Number(livePos.open_price),
      stopLoss: Number(livePos.stop_loss),
      takeProfit: Number(livePos.take_profit),
      source: 'AUTO_OPEN',
    }
  }

  // Priority 2: Bot's Planned Entry Setup anchored neatly into right-hand future space
  if (entryPlan && entryPlan.entry_price && entryPlan.stop_loss && entryPlan.take_profit) {
    const startTime =
      entryPlan.status === 'TRIGGERED_NOW' || entryPlan.distance_pts === 0
        ? lastCandle.time
        : lastCandle.time + safeBarSec * 2
    const endTime = startTime + safeBarSec * 13
    return {
      side: entryPlan.side,
      startTime,
      endTime,
      entryPrice: entryPlan.entry_price,
      stopLoss: entryPlan.stop_loss,
      takeProfit: entryPlan.take_profit,
      source: 'AUTO_PLAN',
    }
  }

  // Priority 3: Clean visual fallback near recent candles
  const anchorIdx = Math.max(0, candles.length - 12)
  const anchor = candles[anchorIdx]
  const atrEst =
    candles
      .slice(-14)
      .reduce((acc, c) => acc + (c.high - c.low), 0) / Math.min(14, candles.length)
  const slDist = Math.max(atrEst * 1.2, anchor.close * 0.002)
  return {
    side: 'BUY',
    startTime: anchor.time,
    endTime: lastCandle.time + safeBarSec * 6,
    entryPrice: Number(anchor.close.toFixed(digits)),
    stopLoss: Number((anchor.close - slDist).toFixed(digits)),
    takeProfit: Number((anchor.close + slDist * 2.0).toFixed(digits)),
    source: 'MANUAL',
  }
}

export function createManualRrBox(
  side: 'BUY' | 'SELL',
  candles: ChartCandle[],
  barSeconds: number,
  digits: number,
  rrRatio = 2.0,
): RrPositionBox | null {
  if (candles.length < 5) return null
  const safeBarSec = Math.max(60, barSeconds || 900)
  // Place manual draw ~18 bars back so user immediately sees TP/SL hit-test on recent candles!
  const startIdx = Math.max(0, candles.length - 18)
  const startBar = candles[startIdx]
  const lastBar = candles[candles.length - 1]
  const recentAtr =
    candles
      .slice(-14)
      .reduce((acc, c) => acc + (c.high - c.low), 0) / Math.min(14, candles.length)
  const slDist = Math.max(recentAtr * 1.4, startBar.close * 0.0025)
  const entry = Number(startBar.close.toFixed(digits))
  const stopLoss =
    side === 'BUY'
      ? Number((entry - slDist).toFixed(digits))
      : Number((entry + slDist).toFixed(digits))
  const takeProfit =
    side === 'BUY'
      ? Number((entry + slDist * rrRatio).toFixed(digits))
      : Number((entry - slDist * rrRatio).toFixed(digits))

  return {
    side,
    startTime: startBar.time,
    endTime: lastBar.time + safeBarSec * 4,
    entryPrice: entry,
    stopLoss,
    takeProfit,
    source: 'MANUAL',
  }
}
