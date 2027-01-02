import test from 'node:test'
import assert from 'node:assert/strict'

test('workspace preferences survive a module reload', async () => {
  const values = new Map()
  globalThis.localStorage = {
    getItem: key => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
  }
  try {
    const first = await import('../src/services/workspaceSettings.js?first')
    const original = first.getWorkspaceSettings()
    first.updateWorkspaceSettings({
      currency: 'NPR',
      visiblePanels: { ...original.visiblePanels, 'overview.queue': false },
      savedFilters: [{ id: '1', name: 'Class A', filters: { abc_class: 'A' } }],
    })
    const refreshed = await import('../src/services/workspaceSettings.js?refreshed')
    assert.equal(refreshed.getWorkspaceSettings().currency, 'NPR')
    assert.equal(refreshed.getWorkspaceSettings().visiblePanels['overview.queue'], false)
    assert.equal(refreshed.getWorkspaceSettings().savedFilters[0].filters.abc_class, 'A')
  } finally {
    delete globalThis.localStorage
  }
})
