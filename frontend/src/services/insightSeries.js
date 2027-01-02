const bands = ['0%', '0–5%', '5–10%', '10–20%', '20%+']

export function summarizeInsights(groups, products, { days = 90, store = '', category = '', weekly = false } = {}) {
  if (!groups.length) return { trend: [], timeline: [], scatter: [], matrix: [], bands: [], correlation: null }
  const latest = Math.max(...groups.map(row => Date.parse(row[0])))
  const cutoff = latest - (days - 1) * 86400000
  const trend = new Map(), bandTotals = new Map()
  let n = 0, sx = 0, sxx = 0, sy = 0, syy = 0, sxy = 0
  for (const [date, sid, cat, units, revenue, priceSum, count, x, xx, yy, xy, rowBands] of groups) {
    if (Date.parse(date) < cutoff || (store && sid !== store) || (category && cat !== category)) continue
    const day = new Date(date)
    if (weekly) day.setUTCDate(day.getUTCDate() - (day.getUTCDay() + 6) % 7)
    const key = day.toISOString().slice(0, 10)
    const point = trend.get(key) || { date: key, units_sold: 0, revenue: 0, priceSum: 0, count: 0 }
    point.units_sold += units; point.revenue += revenue; point.priceSum += priceSum; point.count += count
    trend.set(key, point)
    n += count; sx += x; sxx += xx; sy += units; syy += yy; sxy += xy
    for (const [band, total, samples] of rowBands) {
      const entry = bandTotals.get(band) || { total: 0, samples: 0, dates: new Set() }
      entry.total += total; entry.samples += samples; entry.dates.add(date); bandTotals.set(band, entry)
    }
  }
  const selected = products.filter(p => (!store || p.store_id === store) && (!category || p.category === category))
  const matrix = new Map()
  for (const p of selected) {
    const key = JSON.stringify([p.store_id, p.category])
    const cell = matrix.get(key) || { store_id: p.store_id, store_name: p.store_name, category: p.category,
      sku_count: 0, at_risk_count: 0, dead_stock_count: 0, stockouts: 0, revenue: 0, idle_capital: 0 }
    cell.sku_count += 1
    if (['Stockout Risk', 'Low Stock'].includes(p.health_status)) cell.at_risk_count += 1
    if (p.health_status === 'Stockout Risk') cell.stockouts += 1
    if (p.health_status === 'Dead Stock') cell.dead_stock_count += 1
    cell.revenue += p.total_revenue || 0; cell.idle_capital += p.idle_capital || 0
    matrix.set(key, cell)
  }
  const variance = (n * sxx - sx * sx) * (n * syy - sy * sy)
  return {
    trend: [...trend.values()].sort((a, b) => a.date.localeCompare(b.date))
      .map(p => ({ ...p, avg_price: p.count ? p.priceSum / p.count : null })),
    timeline: selected.filter(p => p.recent_60d_units_sold > 0 && p.days_to_stockout != null &&
      p.days_to_stockout >= 0 && p.days_to_stockout <= 60).sort((a, b) => a.days_to_stockout - b.days_to_stockout),
    scatter: selected,
    matrix: [...matrix.values()].map(c => ({ ...c, stockout_pct: 100 * c.stockouts / c.sku_count })),
    bands: bands.filter(b => bandTotals.has(b)).map(b => {
      const entry = bandTotals.get(b)
      return { discount_bucket: b, avg_units_sold: entry.total / entry.samples, sample_days: entry.dates.size }
    }),
    correlation: variance > 0 ? (n * sxy - sx * sy) / Math.sqrt(variance) : null,
  }
}
