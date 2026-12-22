import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import * as exifr from 'exifr'
import { useAuth } from '../context/AuthContext'
import { api } from '../services/api'
import GeospatialWorkspace from './GeospatialWorkspace'
import ClassificationIntegration from './ClassificationIntegration'
import GeographicRiskWorkspace from './GeographicRiskWorkspace'
import WaterLeakVerification from '../components/WaterLeakVerification'
import AdminSmsPanel from '../components/AdminSmsPanel'
import WasteVerificationPanel from '../components/WasteVerificationPanel'
import PotholeFieldAssessment from '../components/PotholeFieldAssessment'
import SmsSetupWizard from './SmsSetupWizard'
import AdminInvestigationControls from '../components/AdminInvestigationControls'
import MapView from '../components/MapView'
import { SecureMedia, SecureMediaLink } from '../components/SecureMedia'
import './AdminPremiumDashboard.css'

const STATUS = {
  pending: 'Pending review', in_progress: 'In progress', confirmed_fault: 'Accepted',
  field_inspection_required: 'Field inspection', more_evidence_required: 'More evidence',
  resolved: 'Resolved', rejected: 'Rejected',
}
const ACTION = {
  report_submitted: 'New report submitted', evidence_resubmitted: 'Evidence uploaded',
  evidence_reviewed: 'Evidence reviewed', fault_confirmed: 'Report accepted',
  report_rejected: 'Report rejected', more_evidence_requested: 'More evidence requested',
  photo_evidence_requested: 'More evidence requested', issue_resolved: 'Report resolved',
  inspection_requested: 'Field inspection requested', status_changed: 'Status updated',
  admin_note: 'Admin comment added', admin_opened_report: 'Report viewed',
  waste_verification: 'Waste verification stage recorded',
  satellite_analysis_performed: 'Satellite analysis completed',
  priority_changed: 'Report priority changed',
}
const NAV = [
  ['dashboard', 'Overview', 'grid'], ['all', 'All reports', 'file'], ['pending', 'Pending reports', 'clock'],
  ['accepted', 'Accepted reports', 'check'], ['rejected', 'Rejected reports', 'x'],
  ['evidence', 'More evidence required', 'image'], ['verification', 'Evidence verification', 'shield'],
  ['geospatial', 'Satellite change detection', 'globe'],
  ['riskmap', 'Geographic heatmap', 'pin'],
  ['classification', 'AI classification', 'spark'],
  ['users', 'User management', 'users'], ['analytics', 'Analytics', 'chart'], ['activity', 'Activity history', 'activity'], ['settings', 'Settings', 'grid'],
]
const STATUS_SET = {
  pending: ['pending', 'in_progress', 'field_inspection_required'], accepted: ['confirmed_fault', 'resolved'],
  rejected: ['rejected'], evidence: ['more_evidence_required'],
}

function Icon({ name, size = 18 }) {
  const paths = {
    grid: <><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></>,
    file: <><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M8 13h8M8 17h8"/></>,
    clock: <><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></>,
    check: <><circle cx="12" cy="12" r="9"/><path d="m8 12 2.5 2.5L16 9"/></>,
    x: <><circle cx="12" cy="12" r="9"/><path d="m9 9 6 6m0-6-6 6"/></>,
    image: <><rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m21 15-5-5L5 21"/></>,
    shield: <><path d="M12 22s8-4 8-11V5l-8-3-8 3v6c0 7 8 11 8 11"/><path d="m9 12 2 2 4-4"/></>,
    users: <><path d="M16 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="10" cy="7" r="4"/><path d="M20 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/></>,
    chart: <><path d="M3 3v18h18M18 17V9m-5 8V5m-5 12v-5"/></>,
    activity: <><path d="M22 12h-4l-3 9L9 3l-3 9H2"/></>,
    search: <><circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/></>,
    bell: <><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4"/></>,
    menu: <><path d="M4 6h16M4 12h16M4 18h16"/></>,
    arrow: <><path d="M5 12h14m-7-7 7 7-7 7"/></>,
    pin: <><path d="M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.5"/></>,
    globe: <><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a15 15 0 0 1 0 18M12 3a15 15 0 0 0 0 18"/></>,
    spark: <><path d="m12 3 1.9 5.8L20 11l-6.1 2.2L12 19l-1.9-5.8L4 11l6.1-2.2L12 3Z"/><path d="m19 14 1 2.5 2 1-2 1-1 2.5-1-2.5-2-1 2-1 1-2.5Z"/></>,
    calendar: <><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 11h18"/></>,
    logout: <><path d="M10 17l5-5-5-5m5 5H3m9-9h8v18h-8"/></>,
    external: <><path d="M14 3h7v7m0-7-10 10"/><path d="M19 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h6"/></>,
  }
  return <svg className="apd-icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name] || paths.grid}</svg>
}

const dateText = (raw, options = {}) => raw ? new Date(raw).toLocaleString(undefined, options) : 'Unavailable'
const norm = (value) => String(value || '').replaceAll('_', ' ')
const validGps = (lat, lon) => lat !== null && lat !== undefined && lon !== null && lon !== undefined && Number.isFinite(Number(lat)) && Number.isFinite(Number(lon))
const distanceMeters = (aLat, aLon, bLat, bLon) => {
  const rad = (n) => n * Math.PI / 180
  const dLat = rad(bLat - aLat), dLon = rad(bLon - aLon)
  const x = Math.sin(dLat / 2) ** 2 + Math.cos(rad(aLat)) * Math.cos(rad(bLat)) * Math.sin(dLon / 2) ** 2
  return 6371000 * 2 * Math.atan2(Math.sqrt(x), Math.sqrt(1 - x))
}

function LineChart({ reports }) {
  const [range, setRange] = useState('30')
  const series = useMemo(() => {
    const days = range === '90' ? 90 : 30
    const start = new Date(); start.setHours(0, 0, 0, 0); start.setDate(start.getDate() - days + 1)
    const buckets = Array.from({ length: days }, (_, index) => {
      const date = new Date(start); date.setDate(start.getDate() + index)
      return { date, count: 0 }
    })
    reports.forEach((report) => {
      const created = new Date(report.created_at); const index = Math.floor((created - start) / 86400000)
      if (index >= 0 && index < buckets.length) buckets[index].count += 1
    })
    const step = range === '90' ? 6 : 2
    return buckets.filter((_, i) => i % step === 0 || i === buckets.length - 1)
  }, [reports, range])
  const max = Math.max(1, ...series.map((item) => item.count))
  const points = series.map((item, index) => `${28 + index * (544 / Math.max(1, series.length - 1))},${147 - item.count / max * 112}`).join(' ')
  return <section className="apd-card apd-line-card">
    <div className="apd-card-heading"><div><h2>Report volume</h2><p>New reports submitted over time</p></div><select aria-label="Report volume date range" value={range} onChange={(event) => setRange(event.target.value)}><option value="30">Last 30 days</option><option value="90">Last 90 days</option></select></div>
    <div className="apd-chart-legend"><i/> Reports submitted <b>{reports.length}</b></div>
    <svg className="apd-line-chart" viewBox="0 0 600 190" role="img" aria-label={`Daily report submissions over the last ${range} days`}>
      {[35, 72, 109, 147].map((y) => <g key={y}><path d={`M28 ${y}H572`} stroke="#edf0f6"/><text x="18" y={y + 3} textAnchor="end">{Math.round((147 - y) / 112 * max)}</text></g>)}
      <polygon points={`28,147 ${points} 572,147`} fill="url(#apdArea)"/><defs><linearGradient id="apdArea" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#6d62df" stopOpacity=".22"/><stop offset="1" stopColor="#6d62df" stopOpacity="0"/></linearGradient></defs>
      <polyline points={points} fill="none" stroke="#6659d9" strokeWidth="3" strokeLinejoin="round" strokeLinecap="round"/>
      {series.filter((_, i) => i % Math.max(1, Math.floor(series.length / 8)) === 0 || i === series.length - 1).map((item) => { const index = series.indexOf(item); const x = 28 + index * (544 / Math.max(1, series.length - 1)); const y = 147 - item.count / max * 112; return <g key={item.date.toISOString()}><circle cx={x} cy={y} r="4" fill="#fff" stroke="#6659d9" strokeWidth="2.5"><title>{item.date.toLocaleDateString()}: {item.count} reports</title></circle><text x={x} y="178" textAnchor="middle">{item.date.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}</text></g> })}
    </svg>
  </section>
}

function StatusChart({ reports }) {
  const items = [
    ['Pending', reports.filter((r) => STATUS_SET.pending.includes(r.status)).length, '#F59E0B'],
    ['Accepted', reports.filter((r) => STATUS_SET.accepted.includes(r.status)).length, '#16A34A'],
    ['Rejected', reports.filter((r) => r.status === 'rejected').length, '#DC2626'],
    ['Evidence needed', reports.filter((r) => r.status === 'more_evidence_required').length, '#7C3AED'],
  ]
  const total = items.reduce((sum, item) => sum + item[1], 0)
  let offset = 0
  const gradient = items.map(([, count, color]) => { const start = offset; offset += total ? count / total * 100 : 0; return `${color} ${start}% ${offset}%` }).join(', ')
  return <section className="apd-card apd-donut-card">
    <div className="apd-card-heading"><div><h2>Reports by status</h2><p>Live distribution of all reports</p></div><span className="apd-period-pill">All time</span></div>
    <div className="apd-donut-layout"><div className="apd-donut" style={{ background: total ? `conic-gradient(${gradient})` : '#edf0f6' }}><div><strong>{total}</strong><small>Total</small></div></div><div className="apd-legend">{items.map(([label, count, color]) => <div key={label}><i style={{ background: color }}/><span>{label}</span><b>{count}</b></div>)}</div></div>
  </section>
}

function CategoryChart({ reports }) {
  const categories = Object.entries(reports.reduce((counts, report) => { const key = report.category || 'other'; counts[key] = (counts[key] || 0) + 1; return counts }, {})).sort((a, b) => b[1] - a[1]).slice(0, 6)
  const max = Math.max(1, ...categories.map(([, count]) => count))
  return <section className="apd-card apd-category-card"><div className="apd-card-heading"><div><h2>Reports by category</h2><p>Most common issue types</p></div></div>{categories.length ? <div className="apd-category-list">{categories.map(([category, count], index) => <div className="apd-category-row" key={category}><div><span>{norm(category)}</span><b>{count}</b></div><div className="apd-bar"><i style={{ width: `${count / max * 100}%`, '--bar-hue': `${238 + index * 14}` }}/></div></div>)}</div> : <Empty icon="chart" title="No categories yet" text="Category totals will appear when reports are submitted."/>}</section>
}

function Empty({ icon = 'file', title, text }) {
  return <div className="apd-empty"><span><Icon name={icon} size={22}/></span><b>{title}</b><p>{text}</p></div>
}

function StatusBadge({ status }) {
  const tone = STATUS_SET.accepted.includes(status) ? 'accepted' : status === 'rejected' ? 'rejected' : status === 'more_evidence_required' ? 'evidence' : 'pending'
  return <span className={`apd-status apd-status-${tone}`}><i/>{STATUS[status] || norm(status)}</span>
}

function EvidenceItem({ item, complaintId }) {
  const [reviewed, setReviewed] = useState(Boolean(item.reviewed_at))
  const [note, setNote] = useState(item.review_note || '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [metadata, setMetadata] = useState(null)
  useEffect(() => {
    if (item.media_type !== 'image') return undefined
    let active = true
    const imageUrl = `/api/media/file?path=${encodeURIComponent(String(item.file_path).replace(/^\/?uploads\//, ''))}`
    const token = localStorage.getItem('token')
    fetch(imageUrl, { headers: token ? { Authorization: `Bearer ${token}` } : {} }).then((response) => response.ok ? response.arrayBuffer() : Promise.reject(new Error('Evidence image unavailable')))
      .then((buffer) => exifr.parse(buffer, { pick: ['DateTimeOriginal', 'CreateDate', 'latitude', 'longitude', 'Make', 'Model'] }))
      .then((value) => { if (active) setMetadata(value || {}) })
      .catch(() => { if (active) setMetadata({}) })
    return () => { active = false }
  }, [item.file_path, item.media_type])
  return <div className="apd-evidence-review-item">
    <SecureMediaLink path={item.file_path} className="apd-evidence-file">{item.media_type === 'image' ? <SecureMedia path={item.file_path} alt={item.original_filename}/> : item.media_type === 'video' ? <SecureMedia path={item.file_path} as="video" controls preload="metadata"/> : <span className="apd-file-placeholder">PDF</span>}<span>{item.original_filename} · {dateText(item.submitted_at, { year: 'numeric', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}<Icon name="external" size={13}/></span></SecureMediaLink>
    <small className="apd-evidence-origin">Uploaded by {item.uploader_role === 'admin' ? 'administrator' : item.uploader_name || 'report submitter'}{item.uploader_name ? ` (${item.uploader_name})` : ''}</small>
    {item.duplicate_of && <small className="apd-evidence-duplicate" role="status">Duplicate file contents match {item.duplicate_of}; this is a review indicator, not an authenticity decision.</small>}
    {item.sha256_current && <small className="apd-evidence-hash">Current file SHA-256: {item.sha256_current}</small>}
    {item.media_type === 'image' && metadata && <small className="apd-evidence-exif">EXIF: {metadata.DateTimeOriginal || metadata.CreateDate || 'date not provided'} · GPS {Number.isFinite(metadata.latitude) && Number.isFinite(metadata.longitude) ? `${metadata.latitude.toFixed(5)}, ${metadata.longitude.toFixed(5)}` : 'not provided'} · {[metadata.Make, metadata.Model].filter(Boolean).join(' ') || 'camera not provided'}; supporting metadata only.</small>}
    {reviewed ? <small className="apd-evidence-reviewed">Reviewed{note ? ` · ${note}` : ''}</small> : <form onSubmit={async (event) => { event.preventDefault(); setBusy(true); setError(''); try { await api.reviewComplaintEvidence(complaintId, item.id, note); setReviewed(true) } catch (err) { setError(err.message || 'Could not save evidence review.') } finally { setBusy(false) } }} className="apd-evidence-review-form"><input aria-label={`Review note for ${item.original_filename}`} value={note} onChange={(event) => setNote(event.target.value)} maxLength="1000" placeholder="Optional review note"/><button disabled={busy}>{busy ? 'Saving…' : 'Mark reviewed'}</button>{error && <small role="alert">{error}</small>}</form>}
  </div>
}

function PotholeDetectionEvidence({ report }) {
  if (!report.pothole_detection_path) return null
  const imageUrl = report.pothole_detection_path
  const detections = report.pothole_result?.detections || []
  const confidences = detections.map((item) => Number(item.confidence)).filter(Number.isFinite)
  const highestConfidence = confidences.length ? Math.max(...confidences) : null
  return <SecureMediaLink path={imageUrl} className="apd-evidence-file apd-evidence-detection">
    <SecureMedia path={imageUrl} alt={`Annotated pothole detection evidence for report ${report.id}`}/>
    <span>Detection result · original photo annotated <Icon name="external" size={13}/></span>
    {highestConfidence !== null && <small>Highest model confidence · {(highestConfidence * 100).toFixed(1)}%</small>}
  </SecureMediaLink>
}

function AdminEvidenceUpload({ reportId, onUploaded }) {
  const [file, setFile] = useState(null)
  const [description, setDescription] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const submit = async (event) => {
    event.preventDefault()
    if (!file) return
    setBusy(true); setError(''); setNotice('')
    try {
      await api.uploadAdminEvidence(reportId, file, description)
      setFile(null); setDescription(''); event.currentTarget.reset()
      await onUploaded()
      setNotice('Investigation evidence uploaded and recorded in the report history.')
    } catch (requestError) { setError(requestError.message || 'Evidence upload failed.') }
    finally { setBusy(false) }
  }
  return <form className="apd-admin-evidence-form" onSubmit={submit}>
    <label>Upload investigation evidence<input type="file" accept="image/jpeg,image/png,image/webp,image/tiff,image/heic,image/heif,video/mp4,application/pdf,.jpg,.jpeg,.png,.webp,.tif,.tiff,.heic,.heif,.mp4,.pdf" onChange={(event) => setFile(event.target.files?.[0] || null)} required/></label>
    <label>Evidence note<input value={description} onChange={(event) => setDescription(event.target.value)} maxLength={1000} placeholder="Inspection photo, field note, or supporting document"/></label>
    <button disabled={busy || !file}>{busy ? 'Uploading…' : 'Add evidence to report'}</button>
    {error && <small role="alert">{error}</small>}{notice && <small role="status">{notice}</small>}
  </form>
}

function ReportTable({ reports, onOpen, onNavigate, compact = false }) {
  return <section className="apd-card apd-reports-card">
    <div className="apd-card-heading"><div><h2>{compact ? 'Recent reports' : 'Reports'}</h2><p>{compact ? 'The latest submissions from your community' : `${reports.length} reports match your current filters`}</p></div>{compact && <button className="apd-text-button" onClick={() => onNavigate('all')}>View all reports <Icon name="arrow" size={15}/></button>}</div>
    {reports.length ? <div className="apd-table-scroll"><table className="apd-table"><thead><tr><th>Report</th><th>Submitted by</th><th>Category</th><th>Location</th><th>Submitted</th><th>Status</th><th>Priority</th><th/></tr></thead><tbody>{reports.map((report) => <tr key={report.id} onClick={() => onOpen(report)}><td><div className="apd-report-title"><span className="apd-report-thumb">{report.image_path ? <SecureMedia path={report.image_path} alt=""/> : <Icon name="file" size={17}/>}</span><span><b>#{report.id} · {report.title}</b><small>{(report.description || '').slice(0, 70)}{report.description?.length > 70 ? '…' : ''}</small></span></div></td><td><b className="apd-plain-name">{report.submitter_name || `User #${report.user_id}`}</b><small className="apd-muted-line">{report.submitter_email || 'Citizen'}</small></td><td><span className="apd-category-tag">{norm(report.category)}</span></td><td><span className="apd-location"><Icon name="pin" size={14}/>{report.address || 'Location unavailable'}</span></td><td>{dateText(report.created_at, { month: 'short', day: 'numeric', year: 'numeric' })}</td><td><StatusBadge status={report.status}/></td><td><span className={`apd-priority apd-priority-${report.priority}`}>{report.priority || '—'}</span></td><td><button className="apd-row-action" aria-label={`View report ${report.id}`} onClick={(event) => { event.stopPropagation(); onOpen(report) }}><Icon name="arrow" size={16}/></button></td></tr>)}</tbody></table></div> : <Empty title="No reports found" text="Try adjusting the filters or search terms."/>}
  </section>
}

function ReportDrawer({ report, onClose, onRefresh, onOpenSatellite }) {
  const [photoReview, setPhotoReview] = useState(null)
  const [decision, setDecision] = useState('')
  const [comment, setComment] = useState('')
  const [confirm, setConfirm] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [pdfBusy, setPdfBusy] = useState(false)
  const [pdfError, setPdfError] = useState('')
  useEffect(() => {
    let active = true
    api.getPhotoVerification(report.id).then((data) => { if (active) setPhotoReview(data) }).catch(() => { if (active) setPhotoReview(null) })
    return () => { active = false }
  }, [report.id])
  useEffect(() => { setDecision(''); setComment(''); setConfirm(false); setError('') }, [report.id])
  const gpsReport = validGps(report.latitude, report.longitude)
  const gpsExif = validGps(report.photo_gps_latitude, report.photo_gps_longitude)
  const gpsDevice = validGps(report.device_gps_latitude, report.device_gps_longitude)
  const capture = report.photo_datetime_original || report.photo_create_date
  const distance = gpsReport && gpsExif ? distanceMeters(Number(report.latitude), Number(report.longitude), Number(report.photo_gps_latitude), Number(report.photo_gps_longitude)) : null
  const downloadPdf = async () => {
    setPdfBusy(true); setPdfError('')
    try { await api.downloadAdminReport(report.id) }
    catch (requestError) { setPdfError(requestError.message || 'Could not generate the PDF.') }
    finally { setPdfBusy(false) }
  }
  const handleDecision = async (event) => {
    event.preventDefault()
    if (!decision || !comment.trim() || !confirm) return
    const body = decision === 'accept'
      ? { verification_action: 'confirm_fault', status: 'confirmed_fault', event_note: comment.trim(), admin_notes: comment.trim() }
      : decision === 'reject'
        ? { verification_action: 'reject', status: 'rejected', event_note: comment.trim(), admin_notes: comment.trim() }
        : { verification_action: 'request_evidence', status: 'more_evidence_required', event_note: comment.trim(), admin_notes: comment.trim() }
    setBusy(true); setError('')
    try { await api.updateComplaint(report.id, body); await onRefresh(); onClose() }
    catch (err) { setError(err.message || 'Could not save this decision.') }
    finally { setBusy(false) }
  }
  return <div className="apd-drawer-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
    <aside className="apd-drawer" role="dialog" aria-modal="true" aria-labelledby="apd-drawer-title">
      <header className="apd-drawer-header"><div><span className="apd-eyebrow">REPORT DETAILS AND VERIFICATION</span><h2 id="apd-drawer-title">Report #{report.id}</h2></div><button className="apd-back-button" onClick={onClose}><Icon name="arrow" size={15}/> Back to reports</button></header>
      <div className="apd-drawer-content"><div className="apd-detail-title"><div><h3>{report.title || 'Not provided'}</h3><p>{report.description || 'Not provided'}</p></div><StatusBadge status={report.status}/></div>
        <div className="apd-detail-grid"><div><small>Submitted by</small><b>{report.submitter_name || `User #${report.user_id}`}</b><span>{report.submitter_email || 'Not provided'} · Mobile {report.submitter_phone_masked || 'Not provided'}</span></div><div><small>Category · Priority</small><b>{norm(report.category) || 'Not provided'} · {report.priority || 'Not provided'}</b><span>{report.department || 'Not provided'} · Incident type: Not provided</span></div><div><small>Incident address and selected map location</small><b>{report.address || 'Not provided'}</b><span>{gpsReport ? `${Number(report.latitude).toFixed(6)}, ${Number(report.longitude).toFixed(6)}` : 'Not provided'}</span></div><div><small>Report ID · Submitted · Updated</small><b>#{report.id} · {dateText(report.created_at)}</b><span>Last updated: {dateText(report.updated_at)} · User incident date/time: Not provided</span></div><div><small>Original report image</small><b>{report.image_path ? `${report.image_width || 'Unknown'} × ${report.image_height || 'unknown'} px` : 'Not provided'}</b><span>Source: {report.photo_source || 'Not provided'} · File: {report.photo_original_filename || report.image_path?.split(/[\\/]/).pop() || 'Not provided'}</span></div><div><small>Original report video</small><b>{report.video_path ? `${report.video_width || 'Unknown'} × ${report.video_height || 'unknown'} px` : 'Not provided'}</b><span>Duration: {report.video_duration_seconds ? `${report.video_duration_seconds} seconds` : 'Not provided'} · File: {report.video_path || 'Not provided'}</span></div><div><small>Classification suggestion</small><b>{report.category || 'Not provided'}</b><span>{report.ai_confidence === null || report.ai_confidence === undefined ? 'Confidence not provided' : `${(Number(report.ai_confidence) * 100).toFixed(1)}% heuristic suggestion; not verification`}</span></div><div><small>Additional submission fields</small><b>Not provided</b><span>No separate incident type, incident date, or custom form fields are stored for this report.</span></div></div>
        {gpsReport && <section className="apd-detail-section"><h3><Icon name="pin" size={17}/> Selected report location</h3><MapView center={[Number(report.latitude), Number(report.longitude)]} zoom={15} height="260px" markers={[{ id: `report-${report.id}`, lat: Number(report.latitude), lng: Number(report.longitude), popup: `Report #${report.id}: ${report.title}` }]}/></section>}
        <button className="apd-text-button apd-satellite-link" onClick={downloadPdf} disabled={pdfBusy}><Icon name="file" size={16}/> {pdfBusy ? 'Generating review PDF?' : 'Download review PDF'}</button>
        {pdfError && <p className="apd-inline-error" role="alert">{pdfError}</p>}
        {gpsReport && <button className="apd-text-button apd-satellite-link" onClick={() => onOpenSatellite(report)}><Icon name="globe" size={16}/> Compare satellite observations at this report location</button>}
        <section className="apd-detail-section"><h3><Icon name="image" size={17}/> Submitted evidence</h3><p className="apd-exif-notice">Original user uploads are shown separately from later evidence. Metadata and hashes help compare files but do not prove authenticity.</p><div className="apd-evidence-grid">{report.image_path ? <SecureMediaLink path={report.image_path} className="apd-evidence-file"><SecureMedia path={report.image_path} alt={`Original evidence for ${report.title}`}/><span>Original user photo <Icon name="external" size={13}/></span></SecureMediaLink> : <p className="apd-no-evidence">Original photo: Not provided</p>}<PotholeDetectionEvidence report={report}/>{report.video_path && <SecureMediaLink path={report.video_path} className="apd-evidence-file"><SecureMedia path={report.video_path} as="video" controls preload="metadata"/><span>Original user video <Icon name="external" size={13}/></span></SecureMediaLink>}{(report.evidence_items || []).map((item) => <EvidenceItem key={item.id} item={item} complaintId={report.id}/>)}</div><div className="apd-original-metadata"><b>Original photo metadata</b><span>Source: {report.photo_source || 'Not provided'} · Capture time: {capture || 'Not provided'}</span><span>EXIF GPS: {gpsExif ? `${report.photo_gps_latitude}, ${report.photo_gps_longitude}` : 'Not provided'} · Device GPS: {gpsDevice ? `${report.device_gps_latitude}, ${report.device_gps_longitude}` : 'Not provided'}</span><span>Camera: {[report.photo_make, report.photo_model].filter(Boolean).join(' ') || 'Not provided'} · SHA-256 at upload: {report.photo_sha256 || 'Not provided'}</span><span>Current original file SHA-256: {report.original_file_sha256_current || 'Unavailable'}</span><span>EXIF is supporting metadata only; file hashes cannot establish whether content was changed before upload.</span></div><AdminEvidenceUpload reportId={report.id} onUploaded={onRefresh}/></section>
        <section className="apd-detail-section"><h3><Icon name="shield" size={17}/> Evidence verification</h3><p className="apd-exif-notice">EXIF metadata can be missing, changed, or incorrect. Treat it as supporting information only; it does not prove when or where a photo was taken.</p><div className="apd-verification-grid"><div><small>Photo capture time (EXIF)</small><b>{capture || 'Unavailable'}</b><span>Submitted to server: {dateText(report.created_at)}</span></div><div><small>Location comparison</small><b>{distance === null ? 'Cannot be verified' : `${Math.round(distance)} m between report pin and EXIF GPS`}</b><span>Report pin: {gpsReport ? `${Number(report.latitude).toFixed(5)}, ${Number(report.longitude).toFixed(5)}` : 'Unavailable'} · EXIF: {gpsExif ? `${Number(report.photo_gps_latitude).toFixed(5)}, ${Number(report.photo_gps_longitude).toFixed(5)}` : 'Unavailable'}</span></div><div><small>Device location</small><b>{gpsDevice ? `${Number(report.device_gps_latitude).toFixed(5)}, ${Number(report.device_gps_longitude).toFixed(5)}` : 'Unavailable'}</b><span>Collected with user permission</span></div><div><small>Image integrity</small><b>{photoReview?.integrity?.status === 'matches' ? 'Stored file matches upload hash' : photoReview?.integrity?.status === 'changed_since_upload' ? 'File differs from upload hash' : report.photo_sha256 ? 'Upload hash recorded' : 'Hash baseline unavailable'}</b><span className="apd-hash">{photoReview?.integrity?.stored_sha256 || report.photo_sha256 || 'No SHA-256 available'}</span></div><div><small>EXIF camera</small><b>{[report.photo_make, report.photo_model].filter(Boolean).join(' ') || 'Unavailable'}</b><span>{photoReview?.metadata_availability || 'Metadata is unverified'}</span></div><div><small>Photo evidence decision</small><b>{photoReview?.reliability_label || 'Not independently verified'}</b><span>{photoReview?.admin_note || report.photo_evidence_note || 'No evidence review note'}</span></div></div></section>
        {report.category === 'water_leakage' && <WaterLeakVerification complaint={report}/>}
        {report.category === 'pothole' && <PotholeFieldAssessment report={report}/>}
        {(report.category === 'garbage' || report.category === 'illegal_dumping' || report.category === 'waste_dumping' || /illegal dump|waste dump|waste dumping/i.test(`${report.title} ${report.description}`)) && <WasteVerificationPanel report={report} onSaved={onRefresh}/>}
        <AdminInvestigationControls report={report} onSaved={onRefresh}/>
        <AdminSmsPanel report={report}/>
        <section className="apd-detail-section"><h3><Icon name="activity" size={17}/> Report history</h3>{report.status_history?.length ? <ol className="apd-history">{[...report.status_history].sort((a, b) => new Date(b.changed_at) - new Date(a.changed_at)).map((event) => <li key={event.id}><i/><div><b>{ACTION[event.event_type] || STATUS[event.status] || norm(event.event_type || event.status)}</b><span>{event.actor_name || 'System'} · {dateText(event.changed_at)}</span>{event.note && <p>{event.note}</p>}</div></li>)}</ol> : <p className="apd-no-evidence">No previous admin comments or history.</p>}</section>
        {decision ? <form className="apd-decision-form" onSubmit={handleDecision}><h3>{decision === 'accept' ? 'Accept this report' : decision === 'reject' ? 'Reject this report' : 'Request more evidence'}</h3><label>Admin comment{decision !== 'accept' && ' · required'}<textarea maxLength="2000" required value={comment} onChange={(event) => setComment(event.target.value)} placeholder={decision === 'evidence' ? 'Tell the citizen what additional evidence to provide.' : 'Add a clear note to the report history.'}/></label><label className="apd-confirm-check"><input type="checkbox" checked={confirm} onChange={(event) => setConfirm(event.target.checked)}/> I reviewed the report and confirm this action.</label>{error && <p className="apd-inline-error" role="alert">{error}</p>}<div className="apd-decision-actions"><button disabled={busy || !comment.trim() || !confirm}>{busy ? 'Saving…' : 'Confirm action'}</button><button type="button" onClick={() => setDecision('')}>Cancel</button></div></form> : <div className="apd-actions">{report.category !== 'water_leakage' && <button className="apd-accept" onClick={() => setDecision('accept')}><Icon name="check" size={16}/> Accept report</button>}{report.category === 'water_leakage' && <p className="apd-exif-notice">Water leakage reports can only be confirmed in the staged verification panel above.</p>}<button className="apd-evidence-action" onClick={() => setDecision('evidence')}><Icon name="image" size={16}/> Request more evidence</button><button className="apd-reject" onClick={() => setDecision('reject')}><Icon name="x" size={16}/> Reject report</button></div>}
      </div>
    </aside>
  </div>
}

export default function AdminPremiumDashboard({ onNavigate, initialReportId = '' }) {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const [reports, setReports] = useState([])
  const [users, setUsers] = useState([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [query, setQuery] = useState('')
  const [selected, setSelected] = useState(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailError, setDetailError] = useState('')
  const [active, setActive] = useState('dashboard')
  const [geoReportId, setGeoReportId] = useState('')
  const [mobileOpen, setMobileOpen] = useState(false)
  const [profileOpen, setProfileOpen] = useState(false)
  const [notificationsOpen, setNotificationsOpen] = useState(false)
  const [readNotifications, setReadNotifications] = useState(() => { try { return JSON.parse(localStorage.getItem('adminReadNotifications') || '[]') } catch { return [] } })
  const [sort, setSort] = useState('newest')
  const [tableStatus, setTableStatus] = useState('')
  const [tableCategory, setTableCategory] = useState('')
  const [page, setPage] = useState(1)
  const [toast, setToast] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const refresh = useCallback(async (silent = false) => {
    if (!silent) setLoading(true)
    try { setReports(await api.getAdminComplaints()); setLoadError('') }
    catch (error) { setLoadError(error.message || 'Unable to load reports.') }
    finally { if (!silent) setLoading(false) }
  }, [])
  useEffect(() => { refresh() }, [refresh])
  useEffect(() => {
    if (!initialReportId) {
      setSelected(null)
      setDetailError('')
      setDetailLoading(false)
      return undefined
    }
    let active = true
    setSelected(null)
    setDetailError('')
    setDetailLoading(true)
    api.getAdminComplaint(initialReportId).then(async (report) => {
      if (!active) return
      setSelected(report)
      try { await api.trackAdminReportView(report.id) } catch { /* Keep report details available if view logging fails. */ }
    }).catch((error) => {
      if (active) setDetailError(error.message || 'Could not load this report.')
    }).finally(() => { if (active) setDetailLoading(false) })
    return () => { active = false }
  }, [initialReportId])
  useEffect(() => { const timer = window.setInterval(() => refresh(true), 30000); return () => window.clearInterval(timer) }, [refresh])
  useEffect(() => { if (active !== 'users') return; api.getAdminUsers().then(setUsers).catch((error) => setLoadError(error.message || 'Unable to load users.')) }, [active])
  useEffect(() => { if (!toast) return; const timer = window.setTimeout(() => setToast(''), 3200); return () => window.clearTimeout(timer) }, [toast])
  useEffect(() => { setPage(1) }, [active, query, tableStatus, tableCategory])

  const metrics = useMemo(() => {
    const counts = {
      total: reports.length,
      pending: reports.filter((r) => STATUS_SET.pending.includes(r.status)).length,
      accepted: reports.filter((r) => STATUS_SET.accepted.includes(r.status)).length,
      rejected: reports.filter((r) => r.status === 'rejected').length,
      evidence: reports.filter((r) => r.status === 'more_evidence_required').length,
    }
    const now = Date.now(); const currentStart = now - 30 * 86400000; const previousStart = now - 60 * 86400000
    const trend = (predicate) => {
      const current = reports.filter((r) => new Date(r.created_at).getTime() >= currentStart && predicate(r)).length
      const previous = reports.filter((r) => { const date = new Date(r.created_at).getTime(); return date >= previousStart && date < currentStart && predicate(r) }).length
      if (previous === 0) return current ? 'New activity' : 'No change'
      const delta = Math.round((current - previous) / previous * 100)
      return `${delta > 0 ? '+' : ''}${delta}% vs prior 30 days`
    }
    return [
      ['Total reports', counts.total, 'All community submissions', trend(() => true), 'file', 'blue'],
      ['Pending reports', counts.pending, 'Awaiting a review decision', trend((r) => STATUS_SET.pending.includes(r.status)), 'clock', 'orange'],
      ['Accepted reports', counts.accepted, 'Accepted or resolved', trend((r) => STATUS_SET.accepted.includes(r.status)), 'check', 'green'],
      ['Rejected reports', counts.rejected, 'Closed after review', trend((r) => r.status === 'rejected'), 'x', 'red'],
      ['More evidence required', counts.evidence, 'Waiting for citizen response', trend((r) => r.status === 'more_evidence_required'), 'image', 'purple'],
    ]
  }, [reports])
  const notifications = useMemo(() => reports.flatMap((report) => [
    ...(report.status === 'pending' ? [{ id: `new-${report.id}`, report, title: `New report #${report.id}`, detail: report.title, date: report.created_at }] : []),
    ...(report.status === 'more_evidence_required' ? [{ id: `evidence-${report.id}`, report, title: `Evidence requested · #${report.id}`, detail: report.title, date: report.updated_at || report.created_at }] : []),
    ...(report.evidence_items || []).filter((item) => !item.reviewed_at).map((item) => ({ id: `upload-${item.id}`, report, title: `New evidence · #${report.id}`, detail: item.original_filename, date: item.submitted_at })),
  ]).sort((a, b) => new Date(b.date) - new Date(a.date)).slice(0, 30), [reports])
  const unread = notifications.filter((item) => !readNotifications.includes(item.id)).length
  const filtered = useMemo(() => {
    const from = dateFrom ? new Date(`${dateFrom}T00:00:00`) : null
    const to = dateTo ? new Date(`${dateTo}T23:59:59.999`) : null
    return reports.filter((report) => {
      const text = [report.id, report.title, report.description, report.submitter_name, report.submitter_email, report.address, report.category].join(' ').toLowerCase()
      const statusOk = active === 'pending' ? STATUS_SET.pending.includes(report.status) : active === 'accepted' ? STATUS_SET.accepted.includes(report.status) : active === 'rejected' ? report.status === 'rejected' : active === 'evidence' ? report.status === 'more_evidence_required' : active === 'verification' ? Boolean(report.image_path || report.evidence_items?.length) : true
      return statusOk && (!query || text.includes(query.trim().toLowerCase())) && (!tableStatus || report.status === tableStatus) && (!tableCategory || report.category === tableCategory) && (!from || new Date(report.created_at) >= from) && (!to || new Date(report.created_at) <= to)
    }).sort((a, b) => sort === 'newest' ? new Date(b.created_at) - new Date(a.created_at) : new Date(a.created_at) - new Date(b.created_at))
  }, [reports, active, query, tableStatus, tableCategory, sort, dateFrom, dateTo])
  const displayed = active === 'dashboard' ? [...reports].sort((a, b) => new Date(b.created_at) - new Date(a.created_at)).slice(0, 6) : filtered.slice((page - 1) * 10, page * 10)
  const activity = reports.flatMap((report) => (report.status_history || []).map((event) => ({ ...event, report }))).sort((a, b) => new Date(b.changed_at) - new Date(a.changed_at)).slice(0, 40)
  const visibleActivity = activity.filter((event) => !query || [event.report.id, event.report.title, event.actor_name, event.event_type, event.note].join(' ').toLowerCase().includes(query.toLowerCase()))
  const analyticsReports = reports.filter((report) => (!dateFrom || new Date(report.created_at) >= new Date(`${dateFrom}T00:00:00`)) && (!dateTo || new Date(report.created_at) <= new Date(`${dateTo}T23:59:59.999`)))
  const openReport = (report) => navigate(`/admin/reports/${report.id}`)
  const closeReport = () => { setSelected(null); setDetailError(''); navigate('/admin') }
  const refreshSelectedReport = async () => {
    await refresh(true)
    if (initialReportId) setSelected(await api.getAdminComplaint(initialReportId))
    setToast('Report details and activity history refreshed.')
  }
  const markRead = () => { const ids = notifications.map((item) => item.id); setReadNotifications(ids); localStorage.setItem('adminReadNotifications', JSON.stringify(ids)) }
  const navClick = (key) => { setActive(key); setMobileOpen(false); setTableStatus(''); setTableCategory(''); setDateFrom(''); setDateTo(''); if (['city', 'streetlight', 'pothole', 'other', 'assigned'].includes(key)) onNavigate?.(key) }
  const title = active === 'sms-configuration' ? 'SMS Configuration' : NAV.find(([key]) => key === active)?.[1] || 'Overview'
  const initial = (user?.name || 'A').trim().slice(0, 1).toUpperCase()

  return <div className="apd-shell">
    {mobileOpen && <button className="apd-mobile-backdrop" onClick={() => setMobileOpen(false)} aria-label="Close navigation"/>}
    <aside className={`apd-sidebar${mobileOpen ? ' is-open' : ''}`}>
      <a className="apd-brand" href="/admin" onClick={(event) => { event.preventDefault(); navClick('dashboard') }}><span className="apd-brand-mark"><img src="/images/urban-eye-logo-mark.png" alt=""/></span><span><b>Urban<span>Eye</span></b><small>REPORT INTELLIGENCE</small></span></a>
      <div className="apd-workspace"><span className="apd-workspace-dot"/> City Administration <span className="apd-workspace-chevron">⌄</span></div>
      <div className="apd-nav-label">WORKSPACE</div>
      <nav className="apd-nav" aria-label="Admin navigation">{NAV.slice(0, 7).map(([key, label, icon]) => <button key={key} className={active === key ? 'is-active' : ''} onClick={() => navClick(key)}><Icon name={icon}/><span>{label}</span>{key === 'pending' && metrics[1][1] > 0 && <i className="apd-nav-count">{metrics[1][1]}</i>}</button>)}
        <div className="apd-nav-label">MANAGE</div>{NAV.slice(7).map(([key, label, icon]) => <button key={key} className={active === key ? 'is-active' : ''} onClick={() => navClick(key)}><Icon name={icon}/><span>{label}</span></button>)}
        <button onClick={() => navClick('city')}><Icon name="pin"/><span>City overview</span></button>
        <button onClick={() => navClick('streetlight')}><Icon name="shield"/><span>Streetlight review</span></button>
        <button onClick={() => navClick('pothole')}><Icon name="image"/><span>Pothole review</span></button>
        <button onClick={() => navClick('other')}><Icon name="file"/><span>Other civic reports</span></button>
        <button onClick={() => navClick('assigned')}><Icon name="users"/><span>Assigned teams</span></button>
      </nav>
      <div className="apd-sidebar-bottom"><div className="apd-sidebar-callout"><span>✦</span><b>Cleaner cities,<br/>better together.</b><small>Every report moves us forward.</small></div><button className="apd-logout" onClick={logout}><Icon name="logout"/> Sign out</button><div className="apd-sidebar-version">URBAN EYE ADMIN <span>v1.0</span></div></div>
    </aside>
    <main className="apd-main">
      <header className="apd-topbar"><button className="apd-menu-toggle" onClick={() => setMobileOpen(true)} aria-label="Open navigation"><Icon name="menu"/></button><div className="apd-breadcrumb">Workspace <span>/</span> <b>{title}</b></div><label className="apd-global-search"><Icon name="search" size={17}/><input aria-label="Search reports" placeholder="Search reports, people, locations…" value={query} onChange={(event) => setQuery(event.target.value)}/><kbd>⌘ K</kbd></label><div className="apd-top-actions"><button className={`apd-icon-button apd-bell${notificationsOpen ? ' selected' : ''}`} onClick={() => { setNotificationsOpen((value) => !value); setProfileOpen(false) }} aria-label={`Notifications, ${unread} unread`}><Icon name="bell"/>{unread > 0 && <i>{unread > 9 ? '9+' : unread}</i>}</button>{notificationsOpen && <div className="apd-popover apd-notifications"><div className="apd-popover-heading"><span><b>Notifications</b><small>{unread} unread updates</small></span><button onClick={markRead}>Mark all read</button></div>{notifications.length ? notifications.slice(0, 8).map((item) => <button className="apd-notification-item" key={item.id} onClick={() => { setNotificationsOpen(false); setActive('all'); openReport(item.report) }}><i className={readNotifications.includes(item.id) ? 'is-read' : ''}/><span><b>{item.title}</b><small>{item.detail}</small><time>{dateText(item.date, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}</time></span></button>) : <Empty icon="bell" title="You're all caught up" text="New reports and evidence will show here."/>}</div>}
        <button className="apd-profile-button" onClick={() => { setProfileOpen((value) => !value); setNotificationsOpen(false) }} aria-expanded={profileOpen}><span className="apd-avatar">{user?.profile_image_path ? <SecureMedia path={user.profile_image_path} alt=""/> : initial}</span><span className="apd-profile-copy"><b>{user?.name || 'Administrator'}</b><small>Administrator</small></span><span className="apd-chevron">⌄</span></button>{profileOpen && <div className="apd-popover apd-profile-menu"><b>{user?.name || 'Administrator'}</b><small>{user?.email}</small><button onClick={() => navigate('/profile')}>Account settings</button><button onClick={logout}>Sign out</button></div>}</div>
      </header>
      <div className="apd-content">
        <section className="apd-welcome"><div className="apd-welcome-copy"><span className="apd-welcome-kicker">{new Date().toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' }).toUpperCase()}</span><h1>Welcome back, <em>{user?.name?.split(' ')[0] || 'Administrator'}</em> <span>✦</span></h1><p>Monitor and manage all submitted reports from one place.</p><div className="apd-welcome-footer"><span className="apd-live-dot"/>Live city operations <span className="apd-welcome-divider"/> Your overview is up to date</div></div><div className="apd-welcome-art" aria-hidden="true"><div className="apd-orbit apd-orbit-one"/><div className="apd-orbit apd-orbit-two"/><span className="apd-art-star">✦</span><span className="apd-art-building building-one"/><span className="apd-art-building building-two"/><span className="apd-art-building building-three"/><span className="apd-art-building building-four"/><span className="apd-art-ground"/></div></section>
        {loadError && <div className="apd-error" role="alert"><b>We couldn't refresh dashboard data.</b> {loadError}<button onClick={() => refresh()}>Try again</button></div>}
        {active === 'dashboard' && <>
          <div className="apd-section-heading"><div><span className="apd-eyebrow">CITY SNAPSHOT</span><h2>Report overview</h2></div><button className="apd-refresh" onClick={() => refresh()} disabled={loading}><span className={loading ? 'apd-spin' : ''}>↻</span> Refresh data</button></div>
          <div className="apd-stat-grid">{metrics.map(([label, value, description, trend, icon, tone]) => <article className={`apd-stat apd-stat-${tone}`} key={label}><div className="apd-stat-top"><span className="apd-stat-icon"><Icon name={icon}/></span><span className="apd-stat-trend">{trend}</span></div><strong>{loading ? <i className="apd-skeleton"/> : value.toLocaleString()}</strong><b>{label}</b><small>{description}</small></article>)}</div>
          <div className="apd-analytics-grid"><LineChart reports={analyticsReports}/><StatusChart reports={analyticsReports}/><CategoryChart reports={analyticsReports}/></div>
          <ReportTable reports={displayed} onOpen={openReport} onNavigate={navClick} compact/>
          <section className="apd-bottom-grid"><div className="apd-card apd-monthly-card"><div className="apd-card-heading"><div><h2>Monthly activity</h2><p>Reports submitted in the past 6 months</p></div></div><MonthlyChart reports={reports}/></div><ActivityList events={activity.slice(0, 5)} onOpen={openReport} onNavigate={navClick}/></section>
        </>}
        {['all', 'pending', 'accepted', 'rejected', 'evidence', 'verification'].includes(active) && <><div className="apd-section-heading"><div><span className="apd-eyebrow">REPORT MANAGEMENT</span><h2>{title}</h2></div><span className="apd-result-count">{filtered.length} matching reports</span></div><div className="apd-filter-bar"><label><Icon name="search" size={16}/><input placeholder="Search reports and locations" value={query} onChange={(event) => setQuery(event.target.value)}/></label><select aria-label="Filter by status" value={tableStatus} onChange={(event) => setTableStatus(event.target.value)}><option value="">All statuses</option>{Object.entries(STATUS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select><select aria-label="Filter by category" value={tableCategory} onChange={(event) => setTableCategory(event.target.value)}><option value="">All categories</option>{[...new Set(reports.map((r) => r.category).filter(Boolean))].sort().map((category) => <option key={category} value={category}>{norm(category)}</option>)}</select><select aria-label="Sort reports" value={sort} onChange={(event) => setSort(event.target.value)}><option value="newest">Newest first</option><option value="oldest">Oldest first</option></select><label className="apd-date-filter"><Icon name="calendar" size={15}/><input aria-label="Filter from date" type="date" value={dateFrom} onChange={(event) => setDateFrom(event.target.value)}/></label><label className="apd-date-filter"><span>to</span><input aria-label="Filter to date" type="date" value={dateTo} onChange={(event) => setDateTo(event.target.value)}/></label></div><ReportTable reports={displayed} onOpen={openReport} onNavigate={navClick}/><div className="apd-pagination"><span>Showing {Math.min(filtered.length, (page - 1) * 10 + 1)}–{Math.min(filtered.length, page * 10)} of {filtered.length}</span><div><button disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>Previous</button><span>Page {page} of {Math.max(1, Math.ceil(filtered.length / 10))}</span><button disabled={page >= Math.ceil(filtered.length / 10)} onClick={() => setPage((p) => p + 1)}>Next</button></div></div></>}
        {active === 'analytics' && <><div className="apd-section-heading"><div><span className="apd-eyebrow">PERFORMANCE</span><h2>Analytics</h2></div><div className="apd-analytics-dates"><label>From <input type="date" value={dateFrom} onChange={(event) => setDateFrom(event.target.value)}/></label><label>To <input type="date" value={dateTo} onChange={(event) => setDateTo(event.target.value)}/></label><button onClick={() => { setDateFrom(''); setDateTo('') }}>Reset range</button></div></div><div className="apd-analytics-grid"><LineChart reports={analyticsReports}/><StatusChart reports={analyticsReports}/><CategoryChart reports={analyticsReports}/></div><section className="apd-card apd-monthly-card"><div className="apd-card-heading"><div><h2>Monthly activity</h2><p>Submissions based on report creation timestamps</p></div></div><MonthlyChart reports={reports}/></section></>}
        {active === 'geospatial' && <GeospatialWorkspace reports={reports} initialReportId={geoReportId} onOpenReport={openReport}/>}
        {active === 'riskmap' && <GeographicRiskWorkspace reports={reports} onOpen={openReport}/>}
        {active === 'classification' && <ClassificationIntegration/>}
        {active === 'activity' && <><div className="apd-section-heading"><div><span className="apd-eyebrow">AUDIT TRAIL</span><h2>Activity history</h2></div><span className="apd-result-count">{visibleActivity.length} events</span></div><ActivityList events={visibleActivity} onOpen={openReport} full/></>}
        {active === 'users' && <><div className="apd-section-heading"><div><span className="apd-eyebrow">PEOPLE</span><h2>User management</h2></div><span className="apd-result-count">{users.length} registered accounts</span></div><section className="apd-card apd-reports-card"><div className="apd-card-heading"><div><h2>Application users</h2><p>Accounts and roles from the application database</p></div></div>{users.length ? <div className="apd-table-scroll"><table className="apd-table"><thead><tr><th>User</th><th>Email</th><th>Role</th><th>Joined</th></tr></thead><tbody>{users.filter((person) => !query || [person.name, person.email, person.role].join(' ').toLowerCase().includes(query.toLowerCase())).map((person) => <tr key={person.id}><td><b>{person.name}</b></td><td>{person.email}</td><td><span className="apd-category-tag">{person.role}</span></td><td>{dateText(person.created_at, { month: 'short', day: 'numeric', year: 'numeric' })}</td></tr>)}</tbody></table></div> : <Empty icon="users" title="No user accounts found" text="User records will appear here."/>}</section></>}
        {active === 'settings' && <><div className="apd-section-heading"><div><span className="apd-eyebrow">ADMIN PREFERENCES</span><h2>Settings</h2></div></div><section className="apd-card apd-reports-card"><div className="apd-card-heading"><div><h2>Notification services</h2><p>Configure how opted-in users receive report updates.</p></div></div><button className="apd-text-button" onClick={() => navClick('sms-configuration')}><Icon name="bell" size={16}/> SMS Configuration <Icon name="arrow" size={15}/></button></section></>}
        {active === 'sms-configuration' && <SmsSetupWizard/>}
        {toast && <div className="apd-toast" role="status"><Icon name="check" size={17}/>{toast}</div>}
      </div>
    </main>
    {detailLoading && <div className="apd-detail-loading" role="status">Loading report #{initialReportId}...</div>}
    {detailError && <div className="apd-detail-load-error" role="alert"><b>Report details unavailable</b><span>{detailError}</span><button onClick={closeReport}>Back to reports</button></div>}
    {selected && <ReportDrawer report={selected} onClose={closeReport} onOpenSatellite={(report) => { setGeoReportId(String(report.id)); closeReport(); navClick('geospatial') }} onRefresh={refreshSelectedReport}/>}
  </div>
}

function MonthlyChart({ reports }) {
  const months = useMemo(() => Array.from({ length: 6 }, (_, index) => { const date = new Date(); date.setDate(1); date.setMonth(date.getMonth() - (5 - index)); const key = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`; return { key, label: date.toLocaleDateString(undefined, { month: 'short' }), count: reports.filter((r) => String(r.created_at || '').slice(0, 7) === key).length } }), [reports])
  const max = Math.max(1, ...months.map((month) => month.count))
  return <div className="apd-month-bars">{months.map((month) => <div key={month.key}><div className="apd-month-track"><i style={{ height: `${Math.max(5, month.count / max * 100)}%` }} title={`${month.count} reports`}/></div><b>{month.count}</b><small>{month.label}</small></div>)}</div>
}

function ActivityList({ events, onOpen, onNavigate, full = false }) {
  return <section className="apd-card apd-activity-card"><div className="apd-card-heading"><div><h2>Recent activity</h2><p>Persisted report and evidence events</p></div>{!full && <button className="apd-text-button" onClick={() => onNavigate('activity')}>View history <Icon name="arrow" size={15}/></button>}</div>{events.length ? <ol className="apd-activity-list">{events.map((event) => <li key={`${event.report.id}-${event.id}`}><span className="apd-activity-dot"/><div><b>{ACTION[event.event_type] || STATUS[event.status] || norm(event.event_type || event.status)}</b><button onClick={() => onOpen(event.report)}>Report #{event.report.id} · {event.report.title}</button><small>{event.actor_name || 'System'} · {dateText(event.changed_at, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}</small>{event.note && full && <p>{event.note}</p>}</div></li>)}</ol> : <Empty icon="activity" title="No activity yet" text="Updates will appear here as reports are reviewed."/>}</section>
}
