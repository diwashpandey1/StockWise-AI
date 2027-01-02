import test from 'node:test'
import assert from 'node:assert/strict'
import { inspectCsv } from '../src/services/csvInspect.js'

test('suggests mappings for renamed retail columns', () => {
  const rows = ['Date,Branch,Item,Qty,UnitPrice,Stock']
  for (let day = 0; day < 120; day += 1) {
    const date = new Date(Date.UTC(2026, 0, day + 1)).toISOString().slice(0, 10)
    for (const store of ['A', 'B']) {
      for (const sku of ['1', '2', '3']) rows.push(`${date},${store},${sku},12,9.5,40`)
    }
  }
  const result = inspectCsv(rows.join('\n'))
  assert.equal(result.rowCount, 720)
  assert.equal(result.samples.length, 5)
  assert.equal(result.dateFormat, 'YYYY-MM-DD')
  assert.equal(result.mapping.store_id, 'Branch')
  assert.equal(result.mapping.product_id, 'Item')
  assert.equal(result.mapping.units_sold, 'Qty')
  assert.equal(result.mapping.price, 'UnitPrice')
  assert.equal(result.mapping.inventory_level, 'Stock')
})

test('handles quoted cells, missing values and malformed CSV', () => {
  const result = inspectCsv('\uFEFFDate,Item,Qty\r\n2026-01-01,"Box, large",\r\n2026-01-02,"A ""B""",2')
  assert.deepEqual(result.missing, [0, 0, 1])
  assert.equal(result.samples[1][1], 'A "B"')
  assert.throws(() => inspectCsv('Date,Item\n2026-01-01'), /columns/)
  assert.throws(() => inspectCsv('Date,Date\na,b'), /unique/)
  assert.throws(() => inspectCsv('Date,Item\na,"b'), /unclosed/)
})
