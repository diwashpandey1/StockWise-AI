const headers = [
  'Date', 'Branch', 'Branch_Name', 'Region', 'Item', 'Item_Name', 'Category',
  'Qty', 'Unit_Price', 'Unit_Cost', 'Competitor_Price', 'Discount', 'Promotion',
  'Stock', 'Lead_Time_Days', 'Weather', 'Epidemic',
]

export const syntheticPresets = {
  'Clean Daily Grid': { duplicate_rate: 0, missing_day_rate: 0 },
  'Duplicate Stress Test': { duplicate_rate: 0.2, missing_day_rate: 0 },
  'Missing-Day Stress Test': { duplicate_rate: 0, missing_day_rate: 0.1 },
}

export function generateSyntheticCsv({ start_date, days, stores, products, demand_profile, duplicate_rate, missing_day_rate, seed }, { countOnly = false } = {}) {
  if (!Number.isInteger(days) || days < 1 || days > 730 ||
      !Number.isInteger(stores) || stores < 1 || !Number.isInteger(products) || products < 1 ||
      stores * products * days > 250000 || !Number.isInteger(seed) || seed < 0 || seed > 4294967295 ||
      !Number.isFinite(duplicate_rate) || duplicate_rate < 0 || duplicate_rate > 1 ||
      !Number.isFinite(missing_day_rate) || missing_day_rate < 0 || missing_day_rate > 1) {
    throw new Error('Check the counts, rates and seed. The daily grid must have at most 250,000 rows.')
  }
  const start = new Date(`${start_date}T00:00:00Z`)
  if (!Number.isFinite(start.getTime())) throw new Error('Choose a valid start date.')
  let state = seed >>> 0
  function random() {
    state = (Math.imul(1664525, state) + 1013904223) >>> 0
    return state / 4294967296
  }
  const items = Array.from({ length: products }, () => ({
    price: Math.round((10 + random() * 90) * 100) / 100,
    demand: 8 + random() * 22,
  }))
  const rows = countOnly ? null : [headers.join(',')]
  let rowCount = 0
  for (let day = 0; day < days; day += 1) {
    const date = new Date(start.getTime() + day * 86400000).toISOString().slice(0, 10)
    for (let store = 1; store <= stores; store += 1) {
      for (let product = 0; product < products; product += 1) {
        if (random() < missing_day_rate) continue
        if (countOnly) {
          // Advance through quantity, competitor price, stock and weather draws.
          for (let i = 0; i < 4; i += 1) random()
          rowCount += random() < duplicate_rate ? 2 : 1
          if (rowCount > 250000) throw new Error('Generated CSV exceeds 250,000 rows.')
          continue
        }
        const promo = Number(demand_profile === 'promo_spikes' && day % 14 < 2)
        const shock = Number(demand_profile === 'epidemic_shocks' && day % 90 >= 30 && day % 90 < 44)
        let factor = demand_profile === 'seasonal' ? 1 + 0.3 * Math.sin(2 * Math.PI * day / 30)
          : demand_profile === 'trend_up' ? 1 + day / days : 1
        factor *= promo ? 2.5 : 1
        factor *= shock ? 0.45 : 1
        const qty = Math.max(0, Math.round(items[product].demand * factor + (random() - 0.5) * 6))
        const price = Math.round(items[product].price * (promo ? 0.85 : 1) * 100) / 100
        const competitor = Math.round(price * (0.95 + random() * 0.1) * 100) / 100
        const stock = Math.max(0, Math.round(120 - (day % 14) * qty * 0.5 + random() * 16 - 8))
        const weather = ['Clear', 'Rain', 'Cloudy'][Math.floor(random() * 3)]
        const sku = `SKU_${String(product + 1).padStart(4, '0')}`
        const row = [date, `STORE_${store}`, `Store ${store}`, 'Default', sku, `Item ${sku}`,
          'General', qty, price.toFixed(2), (Math.round(price * 0.65 * 100) / 100).toFixed(2),
          competitor.toFixed(2), promo ? 15 : 0, promo, stock, 7, weather, shock].join(',')
        const repeats = random() < duplicate_rate ? 2 : 1
        rowCount += repeats
        if (rowCount > 250000) throw new Error('Generated CSV exceeds 250,000 rows.')
        if (rows) for (let i = 0; i < repeats; i += 1) rows.push(row)
      }
    }
  }
  if (!rowCount) throw new Error('No rows generated. Reduce the missing-day rate.')
  if (countOnly) return rowCount
  return rows.join('\n') + '\n'
}
