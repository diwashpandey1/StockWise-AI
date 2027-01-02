import test from 'node:test'
import assert from 'node:assert/strict'
import { summarizeInsights } from '../src/services/insightSeries.js'

test('insights filter and aggregate daily, weekly, and inventory values', () => {
  const groups = [
    ['2026-01-01', 'S1', 'Home', 4, 20, 10, 2, 0, 0, 10, 0, [['0%', 4, 2]]],
    ['2026-01-02', 'S1', 'Home', 8, 40, 10, 2, 10, 50, 34, 40, [['0–5%', 8, 2]]],
    ['2026-01-02', 'S2', 'Clothing', 2, 10, 5, 1, 0, 0, 4, 0, [['0%', 2, 1]]],
  ]
  const products = [{ sku_key: 'A', store_id: 'S1', category: 'Home', health_status: 'Stockout Risk',
    recent_60d_units_sold: 4, days_to_stockout: 3, total_revenue: 20, idle_capital: 2 }]
  const result = summarizeInsights(groups, products, { days: 14, store: 'S1', weekly: true })
  assert.equal(result.trend.length, 1)
  assert.equal(result.trend[0].units_sold, 12)
  assert.equal(result.trend[0].avg_price, 5)
  assert.equal(result.timeline[0].sku_key, 'A')
  assert.equal(result.matrix[0].stockout_pct, 100)
  assert.equal(result.bands.length, 2)
  assert.ok(Number.isFinite(result.correlation))
})
