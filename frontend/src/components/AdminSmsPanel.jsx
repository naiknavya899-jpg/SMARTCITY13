import { useCallback, useEffect, useState } from 'react'
import { api } from '../services/api'
import './AdminSmsPanel.css'

const statusLabel = (status) => ({ accepted: 'Accepted by provider', simulated: 'Simulation | not sent', queued: 'Queued', processing: 'Processing', skipped: 'Skipped', failed: 'Failed' }[status] || status)
const eventLabel = (value) => (value || '').replaceAll('_', ' ')
const dateTime = (value) => value ? new Date(value).toLocaleString() : 'Not sent'

export default function AdminSmsPanel({ report }) {
  const [history, setHistory] = useState([])
  const [message, setMessage] = useState('')
  const [preview, setPreview] = useState(null)
  const [busy, setBusy] = useState(false)
  const [retrying, setRetrying] = useState(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const refresh = useCallback(async () => setHistory(await api.getAdminSmsNotifications(report.id)), [report.id])
  useEffect(() => {
    setHistory([]); setPreview(null); setMessage(''); setError(''); setNotice('')
    refresh().catch((err) => setError(err.message || 'Could not load SMS history.'))
  }, [report.id, refresh])

  const makePreview = async (event) => {
    event.preventDefault()
    setBusy(true); setError(''); setNotice('')
    try { setPreview(await api.previewAdminSms(report.id, message)) }
    catch (err) { setError(err.message || 'Could not preview this SMS.') }
    finally { setBusy(false) }
  }

  const queueMessage = async () => {
    setBusy(true); setError(''); setNotice('')
    try {
      await api.sendAdminProgressSms(report.id, message)
      setNotice(preview.provider_mode === 'simulation' ? 'Progress update queued in simulation mode. No SMS was sent.' : 'Progress update queued for SMS delivery.')
      setPreview(null); setMessage(''); await refresh()
    } catch (err) { setError(err.message || 'Could not queue the progress update.') }
    finally { setBusy(false) }
  }

  const retry = async (entryId) => {
    setRetrying(entryId); setError(''); setNotice('')
    try { await api.retryAdminSms(entryId); setNotice('Failed notification queued for retry.'); await refresh() }
    catch (err) { setError(err.message || 'Could not queue the retry.') }
    finally { setRetrying(null) }
  }

  return <section className="apd-detail-section apd-sms-panel" aria-label="SMS notification controls">
    <div className="apd-sms-heading"><div><h3>SMS updates</h3><p>Automatic status notices, progress messages, and delivery history</p></div><span>Report #{report.id}</span></div>
    <form className="apd-sms-compose" onSubmit={makePreview}>
      <label htmlFor={`sms-progress-${report.id}`}>Progress update</label>
      <textarea id={`sms-progress-${report.id}`} value={message} onChange={(event) => { setMessage(event.target.value); setPreview(null) }} minLength={3} maxLength={500} required placeholder="Write a short, non-sensitive update for the report owner."/>
      <div className="apd-sms-compose-footer"><small>{message.length}/500 | Personal contact details are removed from the SMS.</small><button disabled={busy || message.trim().length < 3}>{busy ? 'Loading...' : 'Preview SMS'}</button></div>
    </form>
    {preview && <div className="apd-sms-preview"><div><b>Preview for {preview.recipient || 'no mobile on file'}</b><span>{preview.provider_mode} | {preview.consent_enabled ? 'SMS consent enabled' : 'SMS consent disabled'}</span></div><p>{preview.message}</p><small>{preview.notice}</small>{!preview.consent_enabled && <small className="apd-sms-warning">The report owner must add a valid number and opt in before an admin message can be queued.</small>}{!preview.provider_configured && <small className="apd-sms-warning">SMS provider configuration is incomplete. Configure credentials and the approved template to send real messages.</small>}<button className="apd-sms-send" disabled={busy || !preview.will_send} onClick={queueMessage}>{preview.provider_mode === 'simulation' ? 'Queue simulation' : 'Queue SMS update'}</button></div>}
    {error && <p className="apd-sms-error" role="alert">{error}</p>}{notice && <p className="apd-sms-notice" role="status">{notice}</p>}
    <div className="apd-sms-history"><h4>Notification history</h4>{history.length ? history.map((item) => <article key={item.id} className="apd-sms-history-item"><div className="apd-sms-history-top"><b>{eventLabel(item.event_type)}</b><span className={`apd-sms-status apd-sms-status-${item.status}`}>{statusLabel(item.status)}</span></div><p>{item.message}</p><div className="apd-sms-history-meta"><span>{dateTime(item.created_at)}</span><span>To {item.recipient || 'number unavailable'}</span>{item.attempts > 0 && <span>{item.attempts} attempt{item.attempts === 1 ? '' : 's'}</span>}</div>{item.provider_response && <small>{item.provider_response}</small>}{item.provider_message_id && <small>Provider reference: {item.provider_message_id}</small>}{item.error && <small className="apd-sms-error-detail">Last error: {item.error}</small>}{item.status === 'failed' && <button className="apd-sms-retry" disabled={retrying === item.id} onClick={() => retry(item.id)}>{retrying === item.id ? 'Queueing...' : 'Retry notification'}</button>}</article>) : <p className="apd-sms-empty">No SMS notifications for this report yet.</p>}</div>
    <small className="apd-sms-delivery-note">"Accepted by provider" means MSG91 accepted the request. Delivery receipts are not configured. Simulation entries are never sent.</small>
  </section>
}
