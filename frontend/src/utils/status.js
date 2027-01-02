export const statuses = {
  Healthy: ['#2f6f4e', '#24553c'], 'Stockout Risk': ['#b91c1c', '#991b1b'],
  'Low Stock': ['#b45309', '#92400e'], Overstock: ['#3b6998', '#2c527a'],
  'Dead Stock': ['#6b7280', '#4b5563'],
}
export const statusColor = name => statuses[name]?.[0] || '#78716c'
