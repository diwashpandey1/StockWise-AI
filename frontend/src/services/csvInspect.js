export const fields = [
  { key: 'date', required: true, aliases: ['date', 'day', 'salesdate', 'transactiondate', 'ds'] },
  { key: 'store_id', required: true, fallback: 'STORE_1', aliases: ['storeid', 'location', 'store', 'branch', 'branchid'] },
  { key: 'product_id', required: true, aliases: ['productid', 'sku', 'itemid', 'item', 'skuId'] },
  { key: 'units_sold', required: true, aliases: ['unitssold', 'qty', 'sales', 'units', 'quantity'] },
  { key: 'price', required: true, aliases: ['price', 'unitprice', 'sellingprice'] },
  { key: 'inventory_level', required: true, aliases: ['inventorylevel', 'stock', 'onhand', 'inventory', 'stockonhand'] },
  { key: 'product_name', aliases: ['productname', 'itemname'] },
  { key: 'store_name', aliases: ['storename', 'branchname'] },
  { key: 'category', fallback: 'General', aliases: ['category'] },
  { key: 'region', fallback: 'Default', aliases: ['region'] },
  { key: 'competitor_pricing', fallback: 'Same as price', numeric: true, computedFallback: true, aliases: ['competitorpricing', 'competitorprice'] },
  { key: 'discount', fallback: '0', numeric: true, aliases: ['discount'] },
  { key: 'promotion', fallback: '0', numeric: true, aliases: ['promotion', 'promo'] },
  { key: 'weather_condition', fallback: 'Neutral', aliases: ['weathercondition', 'weather'] },
  { key: 'epidemic', fallback: '0', numeric: true, aliases: ['epidemic'] },
  { key: 'unit_cost', fallback: '70% of price (estimated)', numeric: true, computedFallback: true, aliases: ['unitcost', 'cost'] },
  { key: 'lead_time_days', fallback: '7', numeric: true, aliases: ['leadtimedays', 'leadtime'] },
  { key: 'ordering_cost', fallback: '25', numeric: true, aliases: ['orderingcost'] },
  { key: 'holding_cost_rate', fallback: '0.20', numeric: true, aliases: ['holdingcostrate'] },
]

const normalize = value => value.toLowerCase().replace(/[^a-z0-9]/g, '')

export function suggestMapping(headers) {
  const mapping = {}
  const used = new Set()
  for (const field of fields) {
    const match = headers.find(h => !used.has(h) && field.aliases.some(a => normalize(a) === normalize(h)))
    mapping[field.key] = match || ''
    if (match) used.add(match)
  }
  return mapping
}

function inferDate(values) {
  const patterns = [
    [/^\d{4}-\d{1,2}-\d{1,2}$/, 'YYYY-MM-DD'],
    [/^\d{4}\/\d{1,2}\/\d{1,2}$/, 'YYYY/MM/DD'],
    [/^\d{1,2}[/-]\d{1,2}[/-]\d{4}$/, 'DD/MM/YYYY or MM/DD/YYYY'],
  ]
  return patterns.find(([pattern]) => values.length && values.every(v => pattern.test(v)))?.[1] || 'Unknown'
}

export function inspectCsv(source) {
  const input = source.replace(/^\uFEFF/, '')
  let headers, row = [], cell = '', quoted = false, afterQuote = false, count = 0
  const samples = [], missing = []
  function finishCell() { row.push(cell.trim()); cell = ''; afterQuote = false }
  function finishRow() {
    finishCell()
    if (row.length === 1 && row[0] === '') { row = []; return }
    if (!headers) {
      headers = row
      if (headers.some(h => !h) || new Set(headers).size !== headers.length) {
        throw new Error('CSV headers must be non-empty and unique.')
      }
      headers.forEach(() => missing.push(0))
    } else {
      count += 1
      if (count > 250000) throw new Error('CSV exceeds the 250,000 row limit.')
      if (row.length !== headers.length) throw new Error(`Data row ${count} has ${row.length} columns. Expected ${headers.length}.`)
      row.forEach((v, i) => { if (!v) missing[i] += 1 })
      if (samples.length < 5) samples.push(row)
    }
    row = []
  }
  for (let i = 0; i < input.length; i += 1) {
    const c = input[i]
    if (quoted) {
      if (c === '"' && input[i + 1] === '"') { cell += '"'; i += 1 }
      else if (c === '"') { quoted = false; afterQuote = true }
      else cell += c
    } else if (c === '"' && !cell && !afterQuote) quoted = true
    else if (c === ',') finishCell()
    else if (c === '\n' || c === '\r') {
      finishRow()
      if (c === '\r' && input[i + 1] === '\n') i += 1
    } else if (afterQuote && /\s/.test(c)) continue
    else if (afterQuote || c === '"') throw new Error('Invalid CSV quoting.')
    else cell += c
  }
  if (quoted) throw new Error('CSV contains an unclosed quoted field.')
  if (cell || row.length || afterQuote) finishRow()
  if (!headers || !count) throw new Error('CSV must contain headers and at least one data row.')
  const mapping = suggestMapping(headers)
  const dateIndex = headers.indexOf(mapping.date)
  return { headers, rowCount: count, samples, missing, mapping,
    dateFormat: inferDate(dateIndex < 0 ? [] : samples.map(row => row[dateIndex]).filter(Boolean)) }
}
