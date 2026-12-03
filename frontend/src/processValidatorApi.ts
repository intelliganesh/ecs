export type AuditCaseInput = {
  auditName: string; frequency: string; description: string; emailSubject: string;
  emailBody: string; sqlKey: string; sqlStatement: string; to: string; cc: string;
}
export type AuditCaseSummary = Pick<AuditCaseInput, 'auditName' | 'emailSubject' | 'frequency'> & {
  id: number; frequencyName: string; status: boolean | null;
}
export type AuditCase = AuditCaseInput & AuditCaseSummary
export type AuditFrequency = { value: string; label: string; sequence: number }
export const emptyAuditCase = (): AuditCaseInput => ({ auditName: '', frequency: '', description: '', emailSubject: '', emailBody: '', sqlKey: '', sqlStatement: '', to: '', cc: '' })
export const auditStatus = (status: boolean | null) => status === null ? 'Not set' : status ? 'Enabled' : 'Disabled'
const root = '/api/v1/process-validator'
export async function auditRequest<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(`${root}${path}`, { cache: 'no-store', ...options })
  if (!response.ok) {
    let message = 'Unable to reach Process Validator. Please try again.'
    try {
      const body = await response.json()
      if (typeof body.detail === 'string') message = body.detail
      else if (Array.isArray(body.detail)) message = body.detail.map((item: { loc?: (string | number)[]; msg?: string }) => `${item.loc?.slice(1).join('.') ?? 'Form'}: ${item.msg ?? 'Invalid value'}`).join(' ')
    } catch { /* Keep a readable fallback for non-JSON failures. */ }
    throw new Error(message)
  }
  let body: unknown
  try { body = await response.json() } catch {
    throw new Error('Process Validator returned an invalid response. Please try again.')
  }
  if (!validAuditResponse(path, body, options.method ?? 'GET')) {
    throw new Error('Process Validator returned an unexpected response. Please try again.')
  }
  return body as T
}

export type AuditRunResult = {
  auditId: number; auditName: string; runId: number; ranAt: string; rowCount: number;
  columns: string[]; previewRows: (string | number | boolean | null)[][];
  previewTruncated: boolean; mailSent: boolean;
  notificationBatch?: AuditNotificationBatch | null; notificationError?: string | null;
}

export type AuditNotificationBatch = {
  mode: 'preview' | 'delivery'; mailEnabled: boolean; scope: 'allPendingAudits';
  prepared: number; accepted: number; processedAudits: number[]; failedAudits: number[]; noAlertAudits: number[];
  notifications: { auditId: number; to: string[]; cc: string[]; subject: string; body: string }[];
}

// Validate JSON before state/rendering; TypeScript casts do not check wire data.
const record = (value: unknown): value is Record<string, unknown> => typeof value === 'object' && value !== null && !Array.isArray(value)
const strings = (value: unknown): value is string[] => Array.isArray(value) && value.every(item => typeof item === 'string')
const number = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value)
const numbers = (value: unknown) => Array.isArray(value) && value.every(number)
const summary = (value: unknown) => record(value) && Number.isSafeInteger(value.id) &&
  ['auditName', 'emailSubject', 'frequency', 'frequencyName'].every(key => typeof value[key] === 'string') &&
  (value.status === null || typeof value.status === 'boolean')
const details = (value: unknown) => summary(value) && record(value) &&
  ['description', 'emailBody', 'sqlKey', 'sqlStatement', 'to', 'cc'].every(key => typeof value[key] === 'string')
function validAuditResponse(path: string, value: unknown, method: string): boolean {
  if (path === '/frequencies') return Array.isArray(value) && value.every(item => record(item) && typeof item.value === 'string' && typeof item.label === 'string' && number(item.sequence))
  if (path === '/audit-cases') return method.toUpperCase() === 'POST' ? details(value) : Array.isArray(value) && value.every(summary)
  if (/^\/audit-cases\/\d+$/.test(path)) return details(value)
  if (/^\/audit-cases\/\d+\/run$/.test(path)) return record(value) && number(value.auditId) && typeof value.auditName === 'string' && number(value.runId) && typeof value.ranAt === 'string' && number(value.rowCount) && strings(value.columns) &&
    Array.isArray(value.previewRows) && value.previewRows.every(row => Array.isArray(row) && row.length === (value.columns as string[]).length && row.every(cell => cell === null || ['string', 'boolean'].includes(typeof cell) || number(cell))) && typeof value.previewTruncated === 'boolean' && typeof value.mailSent === 'boolean' &&
    (value.notificationBatch == null || validAuditResponse('/notifications/process', value.notificationBatch, 'POST')) &&
    (value.notificationError == null || typeof value.notificationError === 'string')
  if (path === '/notifications/process') return record(value) && ['preview', 'delivery'].includes(String(value.mode)) && typeof value.mailEnabled === 'boolean' && value.scope === 'allPendingAudits' && number(value.prepared) && number(value.accepted) && numbers(value.processedAudits) && numbers(value.failedAudits) && numbers(value.noAlertAudits) &&
    Array.isArray(value.notifications) && value.notifications.every(mail => record(mail) && number(mail.auditId) && strings(mail.to) && strings(mail.cc) && typeof mail.subject === 'string' && typeof mail.body === 'string')
  return false
}
