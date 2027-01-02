import { getWorkspaceSettings } from '../services/workspaceSettings'

const symbols = { USD: '$', NPR: 'रू', INR: '₹', EUR: '€', GBP: '£' }
const integer = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 })
export const money = value => value == null ? '—' : symbols[getWorkspaceSettings().currency] + integer.format(value)
export const compactMoney = value => value == null ? '—' : symbols[getWorkspaceSettings().currency] +
  new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 }).format(value)
export const num = value => value == null ? '—' : integer.format(value)
export const decimal = (value, digits = 1) => value == null ? '—' : Number(value).toFixed(digits)
export const pct = value => value == null ? '—' : `${decimal(value)}%`
export const dateLabel = value => value ? String(value).slice(0, 10) : '—'
export const modelLabel = value => ({ hist_gbm: 'Hist GBM', xgboost: 'XGBoost', ridge: 'Ridge',
  baseline_ma28: 'MA 28', baseline_lag7: 'Lag 7' })[value] || value || '—'
