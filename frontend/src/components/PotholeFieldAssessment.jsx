import { useEffect, useState } from 'react'
import { api } from '../services/api'

export default function PotholeFieldAssessment({ report }) {
  const [items, setItems] = useState([])
  const [form, setForm] = useState({ measurement_method: 'tape_measure', repair_status: 'unrepaired', inspector_name: '', findings: '', severity: '' })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const refresh = () => api.getPotholeAssessments(report.id).then(setItems).catch((e) => setError(e.message))
  useEffect(() => { refresh() }, [report.id])
  const submit = async (event) => {
    event.preventDefault(); setBusy(true); setError('')
    const numberOrNull = (value) => value === '' ? null : Number(value)
    try {
      await api.addPotholeAssessment(report.id, { ...form, length_cm: numberOrNull(form.length_cm), width_cm: numberOrNull(form.width_cm), depth_cm: numberOrNull(form.depth_cm), severity: form.severity || null })
      setForm((old) => ({ ...old, length_cm: '', width_cm: '', depth_cm: '', findings: '' })); await refresh()
    } catch (e) { setError(e.message || 'Could not save field assessment.') } finally { setBusy(false) }
  }
  return <section className="apd-detail-section pothole-field-assessment"><h3>Pothole field measurements and repair</h3>
    <p>Record dimensions measured onsite. Image-based estimates above are separate and do not provide physical depth.</p>
    <form onSubmit={submit}>
      <label>Inspector name<input required minLength="2" value={form.inspector_name} onChange={(e) => setForm({ ...form, inspector_name: e.target.value })}/></label>
      <label>Measurement method<select value={form.measurement_method} onChange={(e) => setForm({ ...form, measurement_method: e.target.value })}><option value="tape_measure">Tape measure</option><option value="depth_gauge">Depth gauge</option><option value="measuring_rod">Measuring rod</option><option value="other">Other documented method</option></select></label>
      <label>Length (cm)<input type="number" min="0.1" step="any" value={form.length_cm || ''} onChange={(e) => setForm({ ...form, length_cm: e.target.value })}/></label>
      <label>Width (cm)<input type="number" min="0.1" step="any" value={form.width_cm || ''} onChange={(e) => setForm({ ...form, width_cm: e.target.value })}/></label>
      <label>Depth (cm)<input type="number" min="0" step="any" value={form.depth_cm || ''} onChange={(e) => setForm({ ...form, depth_cm: e.target.value })}/></label>
      <label>Severity<select value={form.severity} onChange={(e) => setForm({ ...form, severity: e.target.value })}><option value="">Not assessed</option><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option><option value="critical">Critical</option></select></label>
      <label>Repair state<select value={form.repair_status} onChange={(e) => setForm({ ...form, repair_status: e.target.value })}><option value="unassessed">Unassessed</option><option value="unrepaired">Unrepaired</option><option value="scheduled">Scheduled</option><option value="repaired">Repaired</option><option value="reinspection_required">Reinspection required</option></select></label>
      <label className="pothole-assessment-findings">Inspection findings<textarea required minLength="3" maxLength="2000" value={form.findings} onChange={(e) => setForm({ ...form, findings: e.target.value })}/></label>
      {error && <p role="alert">{error}</p>}<button disabled={busy}>{busy ? 'Saving…' : 'Save field assessment'}</button>
    </form>
    <ol className="pothole-assessment-history">{items.map((item) => <li key={item.id}><b>{item.repair_status.replaceAll('_', ' ')} · {item.inspector_name}</b><span>{new Date(item.created_at).toLocaleString()} · {item.measurement_method.replaceAll('_', ' ')}</span><span>Length {item.length_cm ?? '—'} cm · Width {item.width_cm ?? '—'} cm · Depth {item.depth_cm ?? '—'} cm · Severity {item.severity || 'not recorded'}</span><p>{item.findings}</p></li>)}</ol>
  </section>
}
