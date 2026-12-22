import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { api } from '../services/api'
import { SecureMedia, SecureMediaLink } from '../components/SecureMedia'
import './AdminStreetlightVerification.css'

const ExistingAdminAnalysis = lazy(() => import('./AdminDashboard'))

const statusLabels = {
  pending: 'Pending review', in_progress: 'In progress', confirmed_fault: 'Accepted',
  field_inspection_required: 'Field inspection required', more_evidence_required: 'More evidence required',
  resolved: 'Resolved', rejected: 'Rejected',
}
const actionLabels = {
  report_submitted: 'Report submitted', fault_confirmed: 'Fault confirmed', inspection_requested: 'Field inspection requested',
  more_evidence_requested: 'More evidence requested', issue_resolved: 'Issue marked resolved', report_rejected: 'Report rejected',
  metadata_checked: 'Metadata reviewed', visual_assessment: 'Manual visual assessment recorded',
  status_changed: 'Status changed', admin_note: 'Admin note recorded', evidence_resubmitted: 'New evidence submitted', evidence_reviewed: 'Evidence reviewed', admin_opened_report: 'Admin opened report',
  photo_evidence_accepted: 'Photo evidence verified by independent source', photo_evidence_rejected: 'Photo evidence rejected',
  photo_evidence_requested: 'Additional photo evidence requested', photo_evidence_inconclusive: 'Photo evidence marked inconclusive', photo_evidence_note: 'Photo evidence note recorded',
}
function validPoint(lat, lon) {
  if (lat === null || lat === undefined || lat === '' || lon === null || lon === undefined || lon === '') return false
  const a = Number(lat), b = Number(lon)
  return Number.isFinite(a) && Number.isFinite(b) && a >= -90 && a <= 90 && b >= -180 && b <= 180
}
function distanceMeters(aLat, aLon, bLat, bLon) {
  const rad = (n) => n * Math.PI / 180
  const dLat = rad(bLat - aLat), dLon = rad(bLon - aLon)
  const x = Math.sin(dLat / 2) ** 2 + Math.cos(rad(aLat)) * Math.cos(rad(bLat)) * Math.sin(dLon / 2) ** 2
  return 6371000 * 2 * Math.atan2(Math.sqrt(x), Math.sqrt(1 - x))
}
function dateValue(raw) {
  if (!raw) return null
  const normalized = String(raw).replace(/^(\d{4}):(\d{2}):(\d{2})/, '$1-$2-$3')
  const parsed = new Date(normalized)
  return Number.isNaN(parsed.getTime()) ? null : parsed
}
function displayDate(value) {
  return value ? new Date(value).toLocaleString() : 'Unavailable'
}

function AdminNavGlyph({ name }) {
  const paths = { dashboard: 'M3 10 12 3l9 7v10H3z', all: 'M5 4h14v16H5z M8 8h8 M8 12h8 M8 16h5', pending: 'M12 7v5l3 2 M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0', accepted: 'm5 12 4 4L19 6', rejected: 'm7 7 10 10M17 7 7 17', evidence: 'M12 8v4m0 4h.01 M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18', evidence_verification: 'M5 4h14v16H5z M8 8h8 M8 12h4 M14 15l2 2 4-5', users: 'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2m7-10a4 4 0 1 0 0-8 4 4 0 0 0 0 8m9 3 2 2 4-5', city: 'M4 19V5m0 14h17M8 15l3-4 3 2 6-7', activity: 'M3 12h4l3-8 4 16 3-8h4', logout: 'M10 17l5-5-5-5m5 5H3m9-9h8v18h-8' }
  return <svg className="admin-nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[name] || paths.all} /></svg>
}

function EvidenceReviewList({ complaintId, items, onReviewed }) {
  const [notes, setNotes] = useState({})
  const [busy, setBusy] = useState(null)
  const [error, setError] = useState('')
  if (!items?.length) return <p>No additional evidence has been submitted.</p>
  const review = async (item) => {
    setBusy(item.id); setError('')
    try {
      await api.reviewComplaintEvidence(complaintId, item.id, notes[item.id] || '')
      await onReviewed()
    } catch (e) { setError(e.message || 'Could not save the evidence review.') }
    finally { setBusy(null) }
  }
  return <div className="admin-evidence-list">{items.map((item) => <article key={item.id}>
    {item.media_type === 'image' ? <SecureMediaLink path={item.file_path}><SecureMedia path={item.file_path} alt={item.original_filename} /></SecureMediaLink> : item.media_type === 'video' ? <SecureMedia path={item.file_path} as="video" controls /> : <SecureMediaLink path={item.file_path}>{item.original_filename} · Open PDF</SecureMediaLink>}
    <p><b>{item.original_filename}</b> {!item.reviewed_at && <span className="evidence-new-badge">NEW</span>} · {displayDate(item.submitted_at)}</p>{item.description && <p>{item.description}</p>}
    {item.reviewed_at ? <p className="evidence-reviewed">Reviewed {displayDate(item.reviewed_at)}{item.review_note ? ` · ${item.review_note}` : ''}</p> : <div className="evidence-review-control"><input aria-label={`Review note for ${item.original_filename}`} maxLength="1000" placeholder="Optional review note" value={notes[item.id] || ''} onChange={(event) => setNotes((value) => ({ ...value, [item.id]: event.target.value }))} /><button disabled={busy === item.id} onClick={() => review(item)}>{busy === item.id ? 'Saving…' : 'Mark reviewed'}</button></div>}
  </article>)}{error && <p className="streetlight-error" role="alert">{error}</p>}</div>
}

function PhotoEvidenceVerification({ complaint, onRefresh }) {
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(true)
  const [action, setAction] = useState('')
  const [note, setNote] = useState('')
  const [source, setSource] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    setLoading(true); setError('')
    api.getPhotoVerification(complaint.id)
      .then((data) => { if (active) setResult(data) })
      .catch((e) => { if (active) setError(e.message || 'Photo verification could not be loaded.') })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [complaint.id])
  const save = async (event) => {
    event.preventDefault()
    setSaving(true); setError('')
    try {
      const updated = await api.reviewPhotoVerification(complaint.id, { action, note, independent_source: source })
      setResult(updated); setAction(''); setNote(''); setSource('')
      await onRefresh()
    } catch (e) { setError(e.message || 'Photo evidence review could not be saved.') }
    finally { setSaving(false) }
  }
  const labelClass = (label) => label === 'Inconsistent metadata' || label.includes('rejected') ? 'verification-label warning' : label === 'Verified by independent source' ? 'verification-label verified' : label === 'Additional evidence required' ? 'verification-label action-needed' : 'verification-label neutral'
  return <section className="photo-verification-panel" aria-label="Photo evidence verification">
    <header><div><span className="photo-panel-eyebrow">PHOTO EVIDENCE VERIFICATION</span><h3>Metadata &amp; integrity review</h3></div>{result && <span className={labelClass(result.reliability_label)}>{result.reliability_label}</span>}</header>
    {loading ? <p role="status">Checking stored photo and metadata…</p> : error && !result ? <p className="streetlight-error" role="alert">{error}</p> : result && <>
      <p className="photo-verification-caveat">Metadata is supporting evidence, not proof. EXIF can be edited; GPS values do not authenticate where a photo was taken. Missing metadata is not evidence of fraud.</p>
      <div className="photo-verification-grid">
        <article><h4>EXIF metadata</h4><p><b>Availability:</b> {result.metadata_availability === 'unavailable' ? 'Metadata unavailable' : result.metadata_availability === 'incomplete' ? 'Incomplete metadata' : 'Metadata available – unverified'}</p><p><b>Capture time:</b> {result.metadata.datetime_original || result.metadata.create_date || 'Unavailable'}</p><p><b>Camera:</b> {[result.metadata.camera_make, result.metadata.camera_model].filter(Boolean).join(' ') || 'Unavailable'}</p><p><b>EXIF GPS:</b> {result.metadata.gps.latitude != null && result.metadata.gps.longitude != null ? `${Number(result.metadata.gps.latitude).toFixed(6)}, ${Number(result.metadata.gps.longitude).toFixed(6)}` : 'Unavailable or incomplete'}</p>{result.missing_metadata.length > 0 && <p><b>Missing fields:</b> {result.missing_metadata.join(', ').replaceAll('_', ' ')}</p>}</article>
        <article><h4>GPS comparison</h4><p><b>Report pin:</b> {validPoint(complaint.latitude, complaint.longitude) ? `${Number(complaint.latitude).toFixed(6)}, ${Number(complaint.longitude).toFixed(6)}` : 'Unavailable'}</p><p><b>Comparison:</b> {result.location_comparison.status === 'close' ? 'Match range (within 100 m)' : result.location_comparison.status === 'differ' ? 'Locations differ' : 'Cannot be verified'}</p>{result.location_comparison.distance_meters != null && <p><b>Distance:</b> {result.location_comparison.distance_meters} m</p>}<p>{result.location_comparison.comparison} This comparison does not verify GPS authenticity.</p></article>
        <article><h4>Timestamp comparison</h4><p><b>Report submitted:</b> {displayDate(complaint.created_at)}</p><p><b>EXIF comparison:</b> {result.timestamp_comparison.status === 'within_range' ? 'No large discrepancy detected' : result.timestamp_comparison.status === 'inconsistent' ? 'Inconsistent with submission time or between EXIF date fields' : result.timestamp_comparison.status === 'future' ? 'Unusually far in the future' : 'Cannot be verified'}</p>{result.timestamp_comparison.difference_hours != null && <p><b>Capture vs submission:</b> {result.timestamp_comparison.difference_hours} hours</p>}{result.timestamp_comparison.exif_fields_difference_hours != null && <p><b>DateTimeOriginal vs CreateDate:</b> {result.timestamp_comparison.exif_fields_difference_hours} hours</p>}<p>{result.timestamp_comparison.limitations}</p></article>
        <article><h4>Image integrity</h4><p><b>Status:</b> {result.integrity.status === 'matches' ? 'Stored file matches upload-time hash' : result.integrity.status === 'changed_since_upload' ? 'File differs from upload-time hash' : 'Unavailable (no upload-time baseline)'}</p>{result.integrity.stored_sha256 && <p className="photo-hash"><b>Upload SHA-256:</b> {result.integrity.stored_sha256}</p>}{result.integrity.status === 'changed_since_upload' && <p className="photo-hash"><b>Current SHA-256:</b> {result.integrity.current_sha256}</p>}<p>{result.integrity.explanation}</p></article>
      </div>
      {result.admin_status && <p className="photo-admin-review-state"><b>Admin evidence outcome:</b> {result.reliability_label}{result.independent_source ? ` · Source: ${result.independent_source}` : ''}{result.admin_note ? ` · ${result.admin_note}` : ''}</p>}
      <div className="photo-verification-limitations"><b>Limitations:</b> {result.limitation}</div>
      <div className="photo-review-actions"><h4>Evidence decision</h4><div><button type="button" onClick={() => setAction('accept_independent')}>Accept with independent source</button><button type="button" onClick={() => setAction('reject')}>Reject evidence</button><button type="button" onClick={() => setAction('request_more')}>Request additional evidence</button><button type="button" onClick={() => setAction('inconclusive')}>Mark inconclusive</button><button type="button" onClick={() => setAction('note')}>Add note</button></div>
        {action && <form onSubmit={save}><h5>{action === 'accept_independent' ? 'Independent verification source' : action === 'request_more' ? 'Evidence needed from the user' : action === 'reject' ? 'Reason for rejecting photo evidence' : action === 'inconclusive' ? 'Why the evidence is inconclusive' : 'Verification note'}</h5>{action === 'accept_independent' && <input required maxLength="500" placeholder="Name the independent record, agency, or source" value={source} onChange={(e) => setSource(e.target.value)} />}<textarea required={action !== 'accept_independent' || !source.trim()} maxLength="2000" rows="3" placeholder={action === 'accept_independent' ? 'Optional review note' : 'Record the evidence and reason for this action'} value={note} onChange={(e) => setNote(e.target.value)} /><div><button disabled={saving || (action !== 'accept_independent' && !note.trim()) || (action === 'accept_independent' && !source.trim())}>{saving ? 'Saving…' : 'Save evidence decision'}</button><button type="button" onClick={() => setAction('')}>Cancel</button></div></form>}
      </div>
      {error && <p className="streetlight-error" role="alert">{error}</p>}
      <p className="photo-status-reminder">Photo evidence decisions are recorded separately. Metadata findings alone do not accept or reject the report; the administrator decides based on the complete report and independent evidence.</p>
    </>}
  </section>
}

function ReportAnalytics({ reports }) {
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const filtered = reports.filter((report) => {
    const date = new Date(report.created_at)
    return (!from || date >= new Date(`${from}T00:00:00`)) && (!to || date <= new Date(`${to}T23:59:59.999`))
  })
  const statuses = [
    { key: 'pending', label: 'Pending review', color: '#ef9b32' },
    { key: 'confirmed_fault', label: 'Accepted', color: '#28a36a' },
    { key: 'rejected', label: 'Rejected', color: '#dd5360' },
    { key: 'more_evidence_required', label: 'Evidence required', color: '#4387e5' },
    { key: 'other', label: 'Other statuses', color: '#9aa9bd' },
  ]
  const statusCounts = statuses.map((entry) => ({ ...entry, count: entry.key === 'other' ? filtered.filter((r) => !['pending', 'confirmed_fault', 'rejected', 'more_evidence_required'].includes(r.status)).length : filtered.filter((r) => r.status === entry.key).length }))
  const categories = Object.entries(filtered.reduce((counts, report) => { const key = report.category || 'other'; counts[key] = (counts[key] || 0) + 1; return counts }, {})).sort((a, b) => b[1] - a[1])
  const monthBuckets = filtered.reduce((counts, report) => { const date = new Date(report.created_at); const key = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`; counts[key] = (counts[key] || 0) + 1; return counts }, {})
  const series = Object.entries(monthBuckets).sort(([a], [b]) => a.localeCompare(b)).slice(-12)
  const max = Math.max(1, ...series.map(([, count]) => count))
  const points = series.map(([month, count], index) => `${series.length < 2 ? 280 : 30 + index * (500 / (series.length - 1))},${175 - (count / max) * 145}`).join(' ')
  const donutTotal = statusCounts.reduce((total, entry) => total + entry.count, 0)
  let angle = 0
  const segments = statusCounts.map((entry) => { const start = angle; angle += donutTotal ? entry.count / donutTotal * 360 : 0; return `${entry.color} ${start}deg ${angle}deg` }).join(', ')
  return <section className="analytics-section" aria-label="Report analytics">
    <div className="analytics-header"><div><span>PERFORMANCE</span><h2>Reports at a glance</h2><p>Charts summarize the report records currently available to this admin account.</p></div><div className="analytics-dates"><label>From<input aria-label="Analytics start date" type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></label><label>To<input aria-label="Analytics end date" type="date" value={to} onChange={(e) => setTo(e.target.value)} /></label><button onClick={() => { setFrom(''); setTo('') }}>Clear dates</button></div></div>
    <div className="analytics-cards">
      <article className="analytics-card analytics-line-card"><h3>Monthly report activity</h3><p>{filtered.length} reports in selected range</p>{series.length ? <><svg viewBox="0 0 560 220" role="img" aria-label="Line chart of report submissions by month"><path d="M30 30V180H535" fill="none" stroke="#e4ebf2" strokeWidth="1"/><polyline points={points} fill="none" stroke="#5965d8" strokeWidth="3" strokeLinejoin="round" strokeLinecap="round"/>{series.map(([month, count], index) => { const x = series.length < 2 ? 280 : 30 + index * (500 / (series.length - 1)); const y = 175 - (count / max) * 145; return <g key={month}><circle cx={x} cy={y} r="4" fill="#5965d8"/><text x={x} y="204" textAnchor="middle">{month.slice(2)}</text><title>{month}: {count} reports</title></g> })}</svg></> : <p className="analytics-empty">No reports in this date range.</p>}</article>
      <article className="analytics-card analytics-donut-card"><h3>Reports by status</h3><p>Current status of reports in range</p><div className="analytics-donut-wrap"><div className="analytics-donut" style={{ background: donutTotal ? `conic-gradient(${segments})` : '#e9eef4' }}><span>{donutTotal}<small>reports</small></span></div><div className="analytics-legend">{statusCounts.map((entry) => <span key={entry.key}><i style={{ background: entry.color }} />{entry.label}<b>{entry.count}</b></span>)}</div></div></article>
      <article className="analytics-card analytics-category-card"><h3>Reports by category</h3><p>Category distribution in range</p>{categories.length ? categories.slice(0, 8).map(([name, count]) => <div className="category-bar" key={name}><span>{name.replaceAll('_', ' ')}</span><div><i style={{ width: `${Math.max(4, count / Math.max(...categories.map((item) => item[1])) * 100)}%` }} /></div><b>{count}</b></div>) : <p className="analytics-empty">No reports in this date range.</p>}</article>
    </div>
  </section>
}

function AdminUsers({ users, query, loading, error }) {
  const filteredUsers = users.filter((entry) => [entry.id, entry.name, entry.email, entry.role].join(' ').toLowerCase().includes(query.trim().toLowerCase()))
  return <section className="streetlight-card users-management"><div className="streetlight-card-head"><div><h2>User management</h2><p>Registered accounts from the application database.</p></div><span>{filteredUsers.length} users</span></div>{error ? <p className="streetlight-error" role="alert">{error}</p> : loading ? <p className="streetlight-empty" role="status">Loading users…</p> : filteredUsers.length ? <div className="streetlight-table-wrap"><table className="streetlight-table"><thead><tr><th>User ID</th><th>Name</th><th>Email</th><th>Role</th><th>Joined</th></tr></thead><tbody>{filteredUsers.map((entry) => <tr key={entry.id}><td>#{entry.id}</td><td>{entry.name}</td><td>{entry.email}</td><td>{entry.role}</td><td>{displayDate(entry.created_at)}</td></tr>)}</tbody></table></div> : <p className="streetlight-empty">No user accounts match this search.</p>}</section>
}

export default function AdminStreetlightVerification() {
  const routeLocation = useLocation()
  const { logout, user } = useAuth()
  const [view, setView] = useState('dashboard')
  const [reports, setReports] = useState([])
  const [users, setUsers] = useState([])
  const [usersLoading, setUsersLoading] = useState(false)
  const [usersError, setUsersError] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [query, setQuery] = useState('')
  const [status, setStatus] = useState('')
  const [categoryFilter, setCategoryFilter] = useState('')
  const [priorityFilter, setPriorityFilter] = useState('')
  const [sortOrder, setSortOrder] = useState('newest')
  const [sortColumn, setSortColumn] = useState('created_at')
  const [page, setPage] = useState(1)
  const pageSize = 10
  const [notificationsOpen, setNotificationsOpen] = useState(false)
  const [readNotificationIds, setReadNotificationIds] = useState(() => {
    try { return JSON.parse(localStorage.getItem('adminReadNotifications') || '[]') } catch { return [] }
  })
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [selectedId, setSelectedId] = useState(null)
  const [action, setAction] = useState('')
  const [note, setNote] = useState('')
  const [team, setTeam] = useState('')
  const [visualAssessment, setVisualAssessment] = useState('')
  const [confirmed, setConfirmed] = useState(false)
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')

  const refresh = useCallback(async (showLoading = true) => {
    if (showLoading) setLoading(true)
    try {
      const all = await api.getAdminComplaints()
      setReports(all)
      setError('')
    } catch (e) { setError(e.message || 'Unable to load streetlight reports.') }
    finally { if (showLoading) setLoading(false) }
  }, [])
  useEffect(() => { refresh() }, [refresh])
  useEffect(() => {
    const interval = window.setInterval(() => refresh(false), 30000)
    const onFocus = () => refresh(false)
    window.addEventListener('focus', onFocus)
    return () => { window.clearInterval(interval); window.removeEventListener('focus', onFocus) }
  }, [refresh])
  useEffect(() => {
    if (view !== 'users') return
    setUsersLoading(true); setUsersError('')
    api.getAdminUsers().then(setUsers).catch((e) => setUsersError(e.message || 'Unable to load users.')).finally(() => setUsersLoading(false))
  }, [view])
  useEffect(() => { setPage(1) }, [query, status, categoryFilter, priorityFilter, dateFrom, dateTo, view])
  useEffect(() => {
    if (routeLocation.hash === '#dashboard') setView('dashboard')
    if (["#analysis", "#map", "#analytics"].includes(routeLocation.hash)) setView('city')
    if (routeLocation.hash === '#complaints') setView('all')
  }, [routeLocation.hash])

  const sectionReports = reports.filter((report) => {
    if (view === 'streetlight') return report.category === 'streetlight'
    if (view === 'pothole') return report.category === 'pothole'
    if (view === 'other') return !['streetlight', 'pothole'].includes(report.category)
    if (view === 'assigned') return Boolean(report.assigned_team)
    return true
  })
  const summary = useMemo(() => ({
    total: sectionReports.length,
    pending: sectionReports.filter((r) => ['pending', 'in_progress', 'field_inspection_required'].includes(r.status)).length,
    confirmed: sectionReports.filter((r) => r.status === 'confirmed_fault').length,
    rejected: sectionReports.filter((r) => r.status === 'rejected').length,
    evidence: sectionReports.filter((r) => r.status === 'more_evidence_required').length,
  }), [sectionReports])
  const recentPeriodDelta = (predicate) => {
    const now = Date.now()
    const current = reports.filter((item) => { const created = new Date(item.created_at).getTime(); return created >= now - 30 * 86400000 && predicate(item) }).length
    const previous = reports.filter((item) => { const created = new Date(item.created_at).getTime(); return created >= now - 60 * 86400000 && created < now - 30 * 86400000 && predicate(item) }).length
    return previous > 0 ? `${current >= previous ? '+' : ''}${Math.round((current - previous) / previous * 100)}% vs prior 30 days` : ''
  }
  const filtered = useMemo(() => reports.filter((item) => {
    const statusViews = { pending: ['pending', 'in_progress', 'field_inspection_required'], accepted: ['confirmed_fault'], rejected: ['rejected'], evidence: ['more_evidence_required'] }
    const statusMatch = !statusViews[view] || statusViews[view].includes(item.status)
    const categoryMatch = view === 'dashboard' || view === 'all' || view === 'activity' || view === 'users' || view === 'evidence_verification' || view === 'assigned' || (view === 'streetlight' && item.category === 'streetlight') || (view === 'pothole' && item.category === 'pothole') || (view === 'other' && !['streetlight', 'pothole'].includes(item.category))
    const assignedMatch = view !== 'assigned' || Boolean(item.assigned_team)
    if (!categoryMatch || !assignedMatch || !statusMatch || (view === 'evidence_verification' && !item.image_path)) return false
    const text = [item.id, item.title, item.description, item.address, item.submitter_name, item.submitter_email].filter(Boolean).join(' ').toLowerCase()
    const submitted = new Date(item.created_at)
    return (!query || text.includes(query.trim().toLowerCase()))
      && (!status || item.status === status)
      && (!categoryFilter || item.category === categoryFilter)
      && (!priorityFilter || item.priority === priorityFilter)
      && (!dateFrom || submitted >= new Date(`${dateFrom}T00:00:00`))
      && (!dateTo || submitted < new Date(`${dateTo}T23:59:59.999`))
  }).sort((a, b) => {
    const left = a[sortColumn] ?? ''
    const right = b[sortColumn] ?? ''
    const comparison = sortColumn === 'created_at' ? new Date(left) - new Date(right) : String(left).localeCompare(String(right), undefined, { numeric: true, sensitivity: 'base' })
    return comparison * (sortOrder === 'oldest' ? 1 : -1)
  }), [reports, query, status, categoryFilter, priorityFilter, dateFrom, dateTo, view, sortOrder, sortColumn])
  const paginated = filtered.slice((page - 1) * pageSize, page * pageSize)
  const recentActivity = reports.flatMap((report) => (report.status_history || []).map((event) => ({ ...event, reportId: report.id, title: report.title }))).sort((a, b) => new Date(b.changed_at) - new Date(a.changed_at)).slice(0, 50)
  const notifications = reports.flatMap((report) => [
    ...((report.status === 'pending' ? [{ id: `pending-${report.id}`, complaintId: report.id, title: `New report #${report.id}`, detail: report.title, date: report.created_at }] : [])),
    ...((report.status === 'more_evidence_required' ? [{ id: `request-${report.id}`, complaintId: report.id, title: `Evidence requested for #${report.id}`, detail: report.title, date: report.status_history?.filter((e) => e.event_type === 'more_evidence_requested' || e.event_type === 'photo_evidence_requested').at(-1)?.changed_at || report.updated_at }] : [])),
    ...(report.status_history || []).filter((event) => ['fault_confirmed', 'report_rejected'].includes(event.event_type) && Date.now() - new Date(event.changed_at).getTime() < 7 * 86400000).map((event) => ({ id: `decision-${event.id}`, complaintId: report.id, title: event.event_type === 'fault_confirmed' ? `Report #${report.id} accepted` : `Report #${report.id} rejected`, detail: report.title, date: event.changed_at })),
    ...(report.evidence_items || []).filter((evidence) => !evidence.reviewed_at).map((evidence) => ({ id: `evidence-${evidence.id}`, complaintId: report.id, title: `New evidence for #${report.id}`, detail: evidence.original_filename, date: evidence.submitted_at })),
  ]).sort((a, b) => new Date(b.date) - new Date(a.date))
  const unreadNotifications = notifications.filter((item) => !readNotificationIds.includes(item.id))
  const selected = reports.find((r) => r.id === selectedId) || null
  const openReport = (id) => {
    setSelectedId(id)
    if (view === 'dashboard') setView('all')
    api.trackAdminReportView(id).catch((e) => setError(e.message || 'Could not record report access.'))
  }

  const goToDashboard = () => {
    setView('dashboard')
    setQuery('')
    setStatus('')
    setCategoryFilter('')
    setPriorityFilter('')
    setSortColumn('created_at')
    setSortOrder('newest')
    setDateFrom('')
    setDateTo('')
    setSelectedId(null)
    setAction('')
    setNote('')
    setTeam('')
    setConfirmed(false)
    setMessage('')
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  const chooseAction = (next) => { setAction(next); setNote(''); setTeam(''); setConfirmed(false); setMessage('') }
  const submitAction = async (event) => {
    event.preventDefault()
    if (!selected) return
    if (['confirm_fault', 'reject'].includes(action) && !confirmed) return
    if (action === 'confirm_fault' && !window.confirm(`Accept report #${selected.id}? This decision will be added to its activity history.`)) return
    if (action === 'reject' && !window.confirm(`Reject report #${selected.id}? The reason will be saved to its activity history.`)) return
    const actionNote = action === 'confirm_fault' && !note.trim() ? 'Accepted after administrator review.' : note.trim()
    const payload = { verification_action: action, event_note: actionNote, admin_notes: actionNote }
    if (action === 'request_inspection') payload.assigned_team = team.trim()
    if (action === 'confirm_fault') payload.status = 'confirmed_fault'
    if (action === 'request_inspection') payload.status = 'field_inspection_required'
    if (action === 'request_evidence') payload.status = 'more_evidence_required'
    if (action === 'reject') payload.status = 'rejected'
    if (action === 'mark_resolved') payload.status = 'resolved'
    if (action === 'visual_assessment') payload.event_note = `${visualAssessment}: ${note.trim()}`
    setSaving(true); setError(''); setMessage('')
    try {
      const updated = await api.updateComplaint(selected.id, payload)
      setReports((current) => current.map((r) => r.id === updated.id ? updated : r))
      setAction(''); setNote(''); setTeam(''); setConfirmed(false)
      setMessage('Decision saved and report status updated.')
    } catch (e) { setError(e.message || 'Could not save the review action.') }
    finally { setSaving(false) }
  }

  const capture = dateValue(selected?.photo_datetime_original || selected?.photo_create_date)
  const submitted = selected?.created_at ? new Date(selected.created_at) : null
  const timeReview = capture && submitted
    ? (Math.abs(capture.getTime() - submitted.getTime()) > 24 * 60 * 60 * 1000 ? 'Difference over 24 hours; review the source and timezone.' : 'No discrepancy over 24 hours detected; EXIF timezone is unavailable.')
    : 'Unable to determine from available timestamps.'
  const exifGps = selected && validPoint(selected.photo_gps_latitude, selected.photo_gps_longitude)
  const reportedGps = selected && validPoint(selected.latitude, selected.longitude)
  const deviceGps = selected && validPoint(selected.device_gps_latitude, selected.device_gps_longitude)

  return <div className="streetlight-shell">
    <aside className="streetlight-sidebar"><Link to="/admin#dashboard" className="streetlight-brand"><img className="streetlight-logo-mark" src="/images/urban-eye-logo-mark.png" alt="Urban Eye location and city logo" /><b>Urban <i>Eye</i></b><small>See It. Report It. Improve It.</small></Link>
      <nav aria-label="Admin navigation">
        {[['dashboard', 'Dashboard'], ['all', 'All Reports'], ['pending', 'Pending Reports'], ['accepted', 'Accepted Reports'], ['rejected', 'Rejected Reports'], ['evidence', 'More Evidence Required'], ['evidence_verification', 'Evidence Verification'], ['users', 'User Management'], ['city', 'Analytics & Reports'], ['activity', 'Activity History']].map(([key, label]) => <button key={key} className={view === key ? 'active' : ''} onClick={() => { if (key === 'dashboard') goToDashboard(); else { setStatus(''); setCategoryFilter(''); setPriorityFilter(''); setView(key) } }}><AdminNavGlyph name={key} />{label}{key === 'pending' && summary.pending > 0 && <small>{summary.pending}</small>}{key === 'evidence' && summary.evidence > 0 && <small>{summary.evidence}</small>}</button>)}
        <button className={['streetlight', 'pothole', 'other', 'assigned'].includes(view) ? 'active' : ''} onClick={() => setView('streetlight')}>Streetlight Verification</button><button onClick={() => setView('pothole')}>Pothole Verification</button><button onClick={() => setView('other')}>Other Civic Issues</button><button onClick={() => setView('assigned')}>Assigned Teams</button><Link to="/profile">Settings</Link><button onClick={logout}><AdminNavGlyph name="logout" />Logout</button>
      </nav>
    <div className="streetlight-sidebar-footer"><svg viewBox="0 0 420 120" aria-hidden="true"><path d="M5 110h410M25 110V67h24v43m15 0V35h30v75m14 0V57h27v53m16 0V18h35v92m17 0V50h30v60m15 0V31h39v79m18 0V60h30v50m17 0V43h32v67m16 0V72h23v38" fill="none" stroke="currentColor" stroke-width="3"/></svg><p>Cleaner Cities<br/>Safer Communities<br/>A Better Tomorrow</p></div></aside>
    <main className="streetlight-main">
      <header className="streetlight-topbar"><div><small>ADMIN CONSOLE</small><h1>{view === 'dashboard' ? 'Report Management' : view === 'city' ? 'Analytics & Reports' : view === 'all' ? 'All Reports' : view === 'pending' ? 'Pending Reports' : view === 'accepted' ? 'Accepted Reports' : view === 'rejected' ? 'Rejected Reports' : view === 'evidence' ? 'More Evidence Required' : view === 'evidence_verification' ? 'Evidence Verification' : view === 'users' ? 'User Management' : view === 'activity' ? 'Activity History' : view === 'pothole' ? 'Pothole Verification' : view === 'other' ? 'Other Civic Issues' : view === 'assigned' ? 'Assigned Teams' : 'Streetlight Verification'}</h1></div><div className="streetlight-top-actions"><input aria-label="Search reports" placeholder="Search reports or locations" value={query} onChange={(e) => setQuery(e.target.value)} /><button className="notification-trigger" aria-label={`Notifications, ${unreadNotifications.length} unread`} aria-expanded={notificationsOpen} onClick={() => { const next = !notificationsOpen; setNotificationsOpen(next); if (next) { const ids = notifications.map((item) => item.id); setReadNotificationIds(ids); localStorage.setItem('adminReadNotifications', JSON.stringify(ids)) } }}><svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4"/></svg><span>Notifications</span>{unreadNotifications.length > 0 && <i>{unreadNotifications.length}</i>}</button><span className="streetlight-admin-name">{user?.name || "Administrator"}</span><button className="streetlight-refresh" onClick={refresh} disabled={loading}>Refresh</button></div></header>
      {notificationsOpen && <div className="notification-popover"><div><b>Notifications</b><button onClick={() => setNotificationsOpen(false)} aria-label="Close notifications">×</button></div>{notifications.length ? notifications.slice(0, 8).map((item) => <button key={item.id} onClick={() => { openReport(item.complaintId); setNotificationsOpen(false) }}><strong>{item.title}</strong><span>{item.detail}</span><small>{displayDate(item.date)}</small></button>) : <p>You’re all caught up. No pending reports or new evidence.</p>}</div>}
      {view === 'city' ? (
        <div className="streetlight-content admin-overview-content"><Suspense fallback={<div className="streetlight-empty">Loading city overview...</div>}><ExistingAdminAnalysis embedded /></Suspense></div>
      ) : (
      <section className="streetlight-content">
        {view === 'dashboard' ? <div className="report-welcome"><div><span>URBAN EYE · ADMIN CONSOLE</span><h2>Welcome Back, {user?.name || 'Administrator'}!</h2><p>Monitor, review and manage submitted reports.</p></div><button onClick={() => setView('all')}>View all reports <b>?</b></button></div> : <p className="streetlight-intro">Review citizen reports with supporting metadata and the complete activity trail. All totals come from live report records.</p>}
        {view !== 'users' && view !== 'activity' && <div className="streetlight-stats" id="streetlight-summary" aria-label="Report summary">{[['Total Reports', summary.total, 'total', '?'], ['Pending Review', summary.pending, 'pending', '?'], ['Accepted Reports', summary.confirmed, 'accepted', '?'], ['Rejected Reports', summary.rejected, 'rejected', '×'], ['More Evidence Required', summary.evidence, 'evidence', '?']].map(([label, value, tone, icon]) => <article className={`report-stat-${tone}`} key={label}><span className="stat-icon" aria-hidden="true">{icon}</span><span>{label}</span><strong>{value}</strong><small>{(tone === 'total' ? recentPeriodDelta(() => true) : '') || (tone === 'pending' ? 'Awaiting review' : tone === 'evidence' ? 'User response requested' : tone === 'accepted' ? 'Approved reports' : tone === 'rejected' ? 'Closed after review' : 'Current record count')}</small></article>)}</div>}
        {view === 'dashboard' && <ReportAnalytics reports={reports} />}
        {view === 'users' ? <AdminUsers users={users} query={query} loading={usersLoading} error={usersError} /> : view === 'activity' ? <section className="streetlight-card global-activity"><div className="streetlight-card-head"><div><h2>Activity history</h2><p>Latest persisted report and evidence events.</p></div><span>{recentActivity.length} events</span></div>{recentActivity.length ? <ol className="global-activity-list">{recentActivity.filter((event) => !query || [event.reportId, event.title, event.event_type, event.actor_name, event.note].join(' ').toLowerCase().includes(query.toLowerCase())).map((event) => <li key={`${event.reportId}-${event.id}`}><i aria-hidden="true"/><div><b>{actionLabels[event.event_type] || statusLabels[event.status] || event.status}</b><span>Report #{event.reportId} · {event.title}</span><small>{event.actor_name || 'System / actor unavailable'} · {displayDate(event.changed_at)}</small>{event.note && <p>{event.note}</p>}</div></li>)}</ol> : <p className="streetlight-empty">No report history is available yet.</p>}</section> : <>
        <section className="streetlight-card">
          <div className="streetlight-card-head"><div><h2>{view === 'dashboard' ? 'Recent reports' : view === 'pending' ? 'Reports awaiting review' : view === 'accepted' ? 'Accepted reports' : view === 'rejected' ? 'Rejected reports' : view === 'evidence' ? 'Reports needing evidence' : view === 'evidence_verification' ? 'Reports with photo evidence' : view === 'all' ? 'All reports' : view === 'pothole' ? 'Pothole reports' : view === 'other' ? 'Other civic reports' : view === 'assigned' ? 'Assigned reports' : 'Streetlight reports'}</h2><p>Report records and statuses are loaded from the application database.</p></div><span>{filtered.length} reports</span></div>
          <div className="streetlight-filters"><input aria-label="Search reports" placeholder="Search ID, title, submitter or location" value={query} onChange={(e) => setQuery(e.target.value)} /><select aria-label="Filter status" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All statuses</option>{Object.entries(statusLabels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select><select aria-label="Filter category" value={categoryFilter} onChange={(e) => setCategoryFilter(e.target.value)}><option value="">All categories</option>{['streetlight', 'pothole', 'garbage', 'water_leakage', 'damaged_road', 'drainage', 'traffic_signal', 'other'].map((c) => <option key={c} value={c}>{c.replaceAll('_', ' ')}</option>)}</select><select aria-label="Filter priority" value={priorityFilter} onChange={(e) => setPriorityFilter(e.target.value)}><option value="">All priorities</option>{['high', 'medium', 'low'].map((p) => <option key={p} value={p}>{p}</option>)}</select><select aria-label="Sort submission date" value={sortOrder} onChange={(e) => { setSortColumn('created_at'); setSortOrder(e.target.value) }}><option value="newest">Newest first</option><option value="oldest">Oldest first</option></select><label>From<input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} /></label><label>To<input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} /></label></div>
          {error && <p className="streetlight-error" role="alert">{error}</p>}{message && <p className="streetlight-success" role="status">{message}</p>}
          {loading ? <p className="streetlight-empty" role="status">Loading reports…</p> : filtered.length === 0 ? <p className="streetlight-empty">No reports match those filters.</p> : <><div className="streetlight-table-wrap"><table className="streetlight-table"><thead><tr>{[['id', 'Report ID'], ['title', 'Report title'], ['submitter_name', 'Submitted by'], ['created_at', 'Submission date'], ['category', 'Category'], ['address', 'Location'], ['status', 'Status'], ['priority', 'Priority']].map(([key, label]) => <th key={key}><button className="table-sort" onClick={() => { setSortColumn(key); setSortOrder((old) => sortColumn === key ? old === 'oldest' ? 'newest' : 'oldest' : key === 'created_at' ? 'newest' : 'oldest') }}>{label}{sortColumn === key ? sortOrder === 'oldest' ? ' ?' : ' ?' : ''}</button></th>)}<th>Actions</th></tr></thead><tbody>{paginated.map((item) => <tr key={item.id} onClick={() => openReport(item.id)}><td>#{item.id}</td><td><b>{item.title}</b><small>{item.description}</small></td><td>{item.submitter_name || `User #${item.user_id}`}<small>{item.submitter_email || ''}</small></td><td>{displayDate(item.created_at)}</td><td><span className="report-category">{item.category?.replaceAll('_', ' ')}</span></td><td>{item.address || 'Location unavailable'}{validPoint(item.latitude, item.longitude) && <small>{Number(item.latitude).toFixed(4)}, {Number(item.longitude).toFixed(4)}</small>}</td><td><span className={`streetlight-status status-${item.status}`}><span aria-hidden="true">{item.status === 'confirmed_fault' || item.status === 'resolved' ? '?' : item.status === 'rejected' ? '×' : item.status === 'more_evidence_required' ? '?' : '?'}</span> {statusLabels[item.status] || item.status}</span></td><td><span className={`report-priority priority-${item.priority}`}>{item.priority}</span></td><td><button onClick={(e) => { e.stopPropagation(); openReport(item.id) }}>View report</button></td></tr>)}</tbody></table></div><div className="table-pagination"><span>Showing {Math.min(filtered.length, (page - 1) * pageSize + 1)}–{Math.min(filtered.length, page * pageSize)} of {filtered.length}</span><div><button disabled={page <= 1} onClick={() => setPage((value) => Math.max(1, value - 1))}>Previous</button><span>Page {page} of {Math.max(1, Math.ceil(filtered.length / pageSize))}</span><button disabled={page >= Math.ceil(filtered.length / pageSize)} onClick={() => setPage((value) => value + 1)}>Next</button></div></div></>}
        </section>
        {selected && <section className="streetlight-detail streetlight-card" aria-label={`Verification details for report ${selected.id}`}>
          <div className="streetlight-card-head"><div><h2>Report #{selected.id} · Evidence review</h2><p>{statusLabels[selected.status] || selected.status}</p></div><button onClick={() => { setSelectedId(null); setAction('') }}>Close</button></div>
          <div className="streetlight-detail-grid">
            <div><h3>Citizen report</h3><p><b>Title:</b> {selected.title}</p><p><b>Description:</b> {selected.description}</p><p><b>Submitted by:</b> {selected.submitter_name || `User #${selected.user_id}`} · {selected.submitter_email || ''}</p><p><b>Reported location:</b> {selected.address || 'Unavailable'}</p><p><b>Reported coordinates:</b> {reportedGps ? `${Number(selected.latitude).toFixed(6)}, ${Number(selected.longitude).toFixed(6)}` : 'Unavailable'}</p><p><b>Server submission time:</b> {displayDate(selected.created_at)}</p><p><b>Status:</b> {statusLabels[selected.status] || selected.status}</p>{selected.assigned_team && <p><b>Assigned team (manual entry):</b> {selected.assigned_team}</p>}</div>
            <div><h3>Original photo evidence</h3>{selected.image_path ? <><SecureMediaLink path={selected.image_path}><SecureMedia className="streetlight-evidence" path={selected.image_path} alt={`Original citizen photo for report ${selected.id}`} onError={(event) => { event.currentTarget.hidden = true; event.currentTarget.parentElement.nextElementSibling.hidden = false }} /></SecureMediaLink><p hidden>Photo evidence is unavailable.</p></> : <p>No photo was attached.</p>}{selected.video_path ? <div className="streetlight-video-evidence"><h4>Original video evidence</h4><SecureMedia path={selected.video_path} as="video" controls playsInline preload="metadata" aria-label={`Original citizen video for report ${selected.id}`} onError={(event) => { event.currentTarget.hidden = true; event.currentTarget.nextElementSibling.hidden = false }} /><p hidden>Video evidence is unavailable.</p><p>{selected.video_width && selected.video_height ? `${selected.video_width} x ${selected.video_height} px` : 'Resolution unavailable'}{selected.video_duration_seconds ? ` · ${Math.floor(selected.video_duration_seconds / 60)}:${String(Math.floor(selected.video_duration_seconds % 60)).padStart(2, '0')}` : ''}</p></div> : <p>No video was attached.</p>}<p><b>Picker source:</b> {selected.photo_source === 'camera_picker' ? 'Camera picker (self-reported)' : selected.photo_source === 'gallery' ? 'Gallery picker (self-reported)' : 'Unavailable'}</p><p><b>DateTimeOriginal:</b> {selected.photo_datetime_original || 'Metadata unavailable'}</p><p><b>CreateDate:</b> {selected.photo_create_date || 'Metadata unavailable'}</p><p><b>Device:</b> {[selected.photo_make, selected.photo_model].filter(Boolean).join(' ') || 'Metadata unavailable'}</p></div>
            <div><h3>Timestamp review</h3><p><b>Photo capture time:</b> {selected.photo_datetime_original || selected.photo_create_date || 'Unavailable'}</p><p><b>Backend submission time:</b> {displayDate(selected.created_at)}</p><p><b>Review:</b> {timeReview}</p><p className="streetlight-disclaimer">Photo metadata provides supporting evidence only and does not independently prove when or where the photo was taken. EXIF may be missing, modified, or incorrect.</p></div>
            <div><h3>Location evidence</h3><p><b>Citizen-selected report location:</b> {reportedGps ? `${Number(selected.latitude).toFixed(6)}, ${Number(selected.longitude).toFixed(6)}` : 'Unavailable'}</p><p><b>Device GPS via app permission:</b> {deviceGps ? `${Number(selected.device_gps_latitude).toFixed(6)}, ${Number(selected.device_gps_longitude).toFixed(6)}` : 'Unavailable'}</p><p><b>Image EXIF GPS:</b> {exifGps ? `${Number(selected.photo_gps_latitude).toFixed(6)}, ${Number(selected.photo_gps_longitude).toFixed(6)}` : 'Unavailable'}</p>{reportedGps && exifGps && <p><b>Reported to image GPS distance:</b> {distanceMeters(Number(selected.latitude), Number(selected.longitude), Number(selected.photo_gps_latitude), Number(selected.photo_gps_longitude)).toFixed(0)} m</p>}{deviceGps && exifGps && <p><b>App GPS to image GPS distance:</b> {distanceMeters(Number(selected.device_gps_latitude), Number(selected.device_gps_longitude), Number(selected.photo_gps_latitude), Number(selected.photo_gps_longitude)).toFixed(0)} m</p>}{!deviceGps && !exifGps && <p>Location could not be verified automatically.</p>}</div>
            <div><h3>Manual visual assessment</h3><p>No automated visual fault model is available. Review the source photo manually; an unlit appearance does not establish an electrical fault.</p><label>Assessment<select value={visualAssessment} onChange={(e) => setVisualAssessment(e.target.value)}><option value="">Choose assessment</option><option>Appears unlit</option><option>Appears illuminated</option><option>Inconclusive</option><option>Manual review required</option></select></label><button className="secondary-action" disabled={!visualAssessment} onClick={() => { setAction('visual_assessment'); setNote('Visual assessment selected in the review form below.') }}>Record assessment</button></div>
            <div><h3>Evidence summary</h3><p>Photo metadata: {selected.photo_datetime_original || selected.photo_create_date || exifGps ? 'Available' : 'Unavailable'}</p><p>Timestamp consistency: {timeReview}</p><p>Location evidence: {exifGps || deviceGps ? 'Available for review' : 'Unavailable'}</p><p>Visual assessment: {selected.status_history?.find((h) => h.event_type === 'visual_assessment')?.note || 'Not assessed'}</p><p className="streetlight-disclaimer">These are separate evidence checks, not a certainty score. Metadata does not prove the fault.</p></div>
          </div>
          <PhotoEvidenceVerification complaint={selected} onRefresh={refresh} />
          <div className="streetlight-evidence-section"><h3>Evidence &amp; communication</h3><p>New uploads are linked to this report and remain available with earlier requests.</p><EvidenceReviewList complaintId={selected.id} items={selected.evidence_items} onReviewed={refresh} />{selected.status_history?.filter((event) => event.public_message).map((event) => <p className="public-evidence-message" key={`public-${event.id}`}><b>{displayDate(event.changed_at)} · {event.actor_name || 'Administrator'}:</b> {event.public_message}</p>)}</div>
          <div className="streetlight-actions"><h3>Administrator decision</h3><div className="streetlight-action-buttons"><button className="decision-accept" onClick={() => chooseAction('confirm_fault')}>Accept Report</button><button onClick={() => chooseAction('request_inspection')}>Request Field Inspection</button><button className="decision-evidence" onClick={() => chooseAction('request_evidence')}>Request More Evidence</button><button className="decision-reject" onClick={() => chooseAction('reject')}>Reject Report</button><button onClick={() => chooseAction('metadata_checked')}>Record Metadata Review</button><button onClick={() => chooseAction('mark_resolved')}>Mark Resolved</button></div>
            {action && <form onSubmit={submitAction} className="streetlight-action-form"><h4>{action === 'confirm_fault' ? 'Accept report' : action === 'request_evidence' ? 'Request additional evidence' : action === 'reject' ? 'Reject report' : actionLabels[action] || action.replaceAll('_', ' ')}</h4>{action === 'request_inspection' && <label>Inspection team or inspector (enter actual assignment)<input required maxLength="120" value={team} onChange={(e) => setTeam(e.target.value)} placeholder="Team name or inspector" /></label>}<label>{action === 'reject' ? 'Rejection reason (required)' : action === 'request_evidence' ? 'What evidence should the user provide? (visible to the user)' : action === 'request_inspection' ? 'Inspection instructions' : action === 'confirm_fault' ? 'Admin comment (optional)' : 'Verification note'}<textarea required={action !== 'confirm_fault' && action !== 'metadata_checked'} maxLength="2000" value={note} onChange={(e) => setNote(e.target.value)} rows="3" placeholder={action === 'request_evidence' ? 'Specify the requested photos, documents, or details.' : 'Add a review comment'} /></label>{['confirm_fault', 'reject'].includes(action) && <label className="streetlight-confirm"><input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} /> I reviewed the evidence and confirm this decision.</label>}<div><button className="primary-action" disabled={saving || (action !== 'confirm_fault' && action !== 'metadata_checked' && !note.trim()) || (['confirm_fault', 'reject'].includes(action) && !confirmed) || (action === 'request_inspection' && !team.trim())}>{saving ? 'Saving…' : action === 'confirm_fault' ? 'Accept report' : 'Save decision'}</button><button type="button" onClick={() => setAction('')}>Cancel</button></div></form>}
          </div>
          <div className="streetlight-history"><h3>Verification history</h3>{selected.status_history?.length ? <ol>{[...selected.status_history].sort((a, b) => new Date(a.changed_at) - new Date(b.changed_at)).map((event) => <li key={event.id}><b>{actionLabels[event.event_type] || statusLabels[event.status] || event.status}</b><time>{displayDate(event.changed_at)}</time><span>{event.actor_name || 'System / actor unavailable'}{event.actor_user_id ? ` · user #${event.actor_user_id}` : ''}</span>{event.note && <p>{event.note}</p>}</li>)}</ol> : <p>No persisted history is available for this report yet.</p>}</div>
        </section>}
        <p className="streetlight-footnote">Review workflow only. Image picker source and EXIF are not tamper-proof. Confirmations require human review; missing metadata alone does not justify rejection. Field inspection, electrical testing, or maintenance records may be needed to verify a fault.</p>
        </>}
      </section>
      )}
    </main>
  </div>
}










