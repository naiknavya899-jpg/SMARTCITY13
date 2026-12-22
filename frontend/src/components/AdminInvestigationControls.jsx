import { useEffect, useState } from 'react'
import { api } from '../services/api'
import './AdminInvestigationControls.css'

const STATUSES = [
  ['pending', 'Pending review'], ['in_progress', 'In progress'],
  ['field_inspection_required', 'Field inspection required'],
  ['more_evidence_required', 'More evidence required'],
  ['confirmed_fault', 'Accepted / confirmed'], ['resolved', 'Resolved'], ['rejected', 'Rejected'],
]

export default function AdminInvestigationControls({ report, onSaved }) {
  const [status, setStatus] = useState(report.status || 'pending')
  const [priority, setPriority] = useState(report.priority || 'medium')
  const [team, setTeam] = useState(report.assigned_team || '')
  const [privateNote, setPrivateNote] = useState(report.admin_notes || '')
  const [confirm, setConfirm] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  useEffect(() => {
    setStatus(report.status || 'pending'); setPriority(report.priority || 'medium')
    setTeam(report.assigned_team || ''); setPrivateNote(report.admin_notes || '')
    setConfirm(false); setError(''); setNotice('')
  }, [report.id])
  const submit = async (event) => {
    event.preventDefault()
    setBusy(true); setError(''); setNotice('')
    try {
      await api.updateComplaint(report.id, {
        status: status !== report.status ? status : undefined,
        priority: priority !== report.priority ? priority : undefined,
        assigned_team: team !== (report.assigned_team || '') ? team : undefined,
        admin_notes: privateNote !== (report.admin_notes || '') ? privateNote : undefined,
      })
      await onSaved()
      setConfirm(false); setNotice('Investigation changes saved to this report and its audit history.')
    } catch (requestError) { setError(requestError.message || 'Could not save investigation changes.') }
    finally { setBusy(false) }
  }
  return <section className="apd-detail-section apd-investigation-controls">
    <h3>Investigation management</h3>
    <form onSubmit={submit}>
      <label>Report status<select value={status} onChange={(event) => { setStatus(event.target.value); setConfirm(false) }}>{STATUSES.map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
      <label>Priority<select value={priority} onChange={(event) => setPriority(event.target.value)}><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option></select></label>
      <label>Assigned investigator / team<input value={team} onChange={(event) => setTeam(event.target.value)} maxLength={120} placeholder="Not assigned"/></label>
      <label className="apd-private-note">Private internal investigation note<textarea value={privateNote} onChange={(event) => setPrivateNote(event.target.value)} maxLength={2000} placeholder="Visible to administrators only. This note is not sent by SMS."/></label>
      <label className="apd-confirm-check"><input type="checkbox" checked={confirm} onChange={(event) => setConfirm(event.target.checked)}/> Confirm these administrative changes.</label>
      {error && <p className="apd-inline-error" role="alert">{error}</p>}{notice && <p className="apd-investigation-notice" role="status">{notice}</p>}
      <button disabled={busy || !confirm}>{busy ? 'Saving…' : 'Save investigation changes'}</button>
    </form>
  </section>
}
