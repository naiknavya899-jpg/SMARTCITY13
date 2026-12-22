import { useEffect, useMemo, useState } from 'react'
import { api } from '../services/api'
import MapView from './MapView'
import './WasteVerificationPanel.css'

const STAGES = [
  ['suspected_dumping', 'Suspected dumping'],
  ['evidence_under_review', 'Evidence under review'],
  ['field_inspection_required', 'Field inspection required'],
  ['inspection_completed', 'Inspection completed'],
  ['illegal_dumping_confirmed', 'Illegal dumping confirmed'],
  ['not_confirmed', 'Not confirmed'],
  ['investigation_closed', 'Investigation closed'],
]

function stageFrom(event) {
  const value = event.note?.match(/^Stage: ([^\r\n]+)/)?.[1]
  return STAGES.find(([key]) => key === value)?.[1] || value?.replaceAll('_', ' ') || 'Verification update'
}

export default function WasteVerificationPanel({ report, onSaved }) {
  const events = useMemo(() => (report.status_history || []).filter((item) => item.event_type === 'waste_verification'), [report.status_history])
  const latestStage = events.length ? events[events.length - 1].note?.match(/^Stage: ([^\r\n]+)/)?.[1] : ''
  const [stage, setStage] = useState(latestStage || 'suspected_dumping')
  const [findings, setFindings] = useState('')
  const [confirmed, setConfirmed] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [boundaries, setBoundaries] = useState([])
  const [coordinates, setCoordinates] = useState('')
  const [boundaryNotes, setBoundaryNotes] = useState('')
  useEffect(() => { api.getWasteBoundaries(report.id).then(setBoundaries).catch((e) => setError(e.message || 'Could not load site boundaries.')) }, [report.id])
  const saveBoundary = async (event) => {
    event.preventDefault(); setBusy(true); setError('')
    try {
      const points = coordinates.split(/\r?\n/).map((line) => line.trim()).filter(Boolean).map((line) => line.split(',').map(Number))
      if (points.some((point) => point.length !== 2 || point.some((value) => !Number.isFinite(value)))) throw new Error('Enter one longitude, latitude pair per line.')
      await api.addWasteBoundary(report.id, { coordinates: points, notes: boundaryNotes })
      setCoordinates(''); setBoundaryNotes(''); setBoundaries(await api.getWasteBoundaries(report.id)); await onSaved?.()
    } catch (e) { setError(e.message || 'Could not save site boundary.') } finally { setBusy(false) }
  }
  const submit = async (event) => {
    event.preventDefault()
    if ((stage === 'illegal_dumping_confirmed' || stage === 'investigation_closed') && !confirmed) return
    setBusy(true); setError('')
    try {
      await api.addWasteVerification(report.id, { stage, findings })
      setFindings(''); setConfirmed(false)
      await onSaved()
    } catch (requestError) { setError(requestError.message || 'Could not save the waste verification stage.') }
    finally { setBusy(false) }
  }
  return <section className="apd-detail-section waste-verification-panel">
    <h3>Illegal waste dump verification</h3>
    <p className="waste-verification-note">Satellite imagery and image classification are screening context only. An administrator must record field inspection findings before confirming a dumping allegation.</p>
    <div className="waste-summary"><span><small>Suspected location</small><b>{report.address || 'Not provided'}{report.latitude != null && report.longitude != null ? ` · ${Number(report.latitude).toFixed(5)}, ${Number(report.longitude).toFixed(5)}` : ''}</b></span><span><small>Report category suggestion</small><b>{report.category || 'Not provided'}{report.ai_confidence == null ? ' · Confidence not provided' : ` · ${(Number(report.ai_confidence) * 100).toFixed(1)}% heuristic confidence`}</b></span><span><small>Report evidence</small><b>{(report.evidence_items?.length || 0) + (report.image_path ? 1 : 0)} file(s); inspect the evidence gallery above</b></span></div>
    <section className="waste-boundary-history"><h4>Manually delineated dump-site boundaries</h4><p>Click the map to add boundary vertices, or enter WGS84 coordinate pairs as longitude, latitude, one per line. Area and perimeter are approximate spherical calculations; they do not estimate waste volume or mass.</p><MapView center={[Number(report.latitude) || 12.88, Number(report.longitude) || 74.84]} zoom={17} height="280px" markers={report.latitude != null && report.longitude != null ? [{ id: `waste-${report.id}`, lat: Number(report.latitude), lng: Number(report.longitude), popup: `Report #${report.id}` }] : []} geoJsonLayers={boundaries.map((item) => ({ id: item.id, data: item.boundary_geojson }))} onMapClick={(lat, lon) => setCoordinates((value) => `${value}${value ? '\n' : ''}${lon.toFixed(6)}, ${lat.toFixed(6)}`)}/>{boundaries.map((item) => <article key={item.id}><b>Approx. {Number(item.area_m2).toFixed(1)} m² · perimeter {Number(item.perimeter_m).toFixed(1)} m</b><span>{new Date(item.created_at).toLocaleString()} · Manual map delineation</span><p>{item.notes}</p></article>)}<form onSubmit={saveBoundary}><label>Boundary vertices (longitude, latitude per line)<textarea value={coordinates} onChange={(e) => setCoordinates(e.target.value)} placeholder={'74.84010, 12.88010\n74.84030, 12.88010\n74.84020, 12.88030'} required/></label><label>Delineation source / notes<input value={boundaryNotes} onChange={(e) => setBoundaryNotes(e.target.value)} minLength={3} required placeholder="Digitized from the report map using the field boundary"/></label><button disabled={busy}>{busy ? 'Saving…' : 'Save manually delineated boundary'}</button></form></section>
    <form className="waste-verification-form" onSubmit={submit}>
      <label>Verification stage<select value={stage} onChange={(event) => { setStage(event.target.value); setConfirmed(false) }}>{STAGES.map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
      <label>Inspection findings / admin verification comments<textarea value={findings} onChange={(event) => setFindings(event.target.value)} minLength={3} maxLength={2000} required placeholder="Record what was observed and which evidence was reviewed."/></label>
      {(stage === 'illegal_dumping_confirmed' || stage === 'investigation_closed') && <label className="waste-confirm"><input type="checkbox" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)}/> I reviewed the report evidence and confirm this verification decision.</label>}
      {error && <p role="alert" className="waste-verification-error">{error}</p>}
      <button disabled={busy || findings.trim().length < 3 || ((stage === 'illegal_dumping_confirmed' || stage === 'investigation_closed') && !confirmed)}>{busy ? 'Saving…' : 'Save verification stage'}</button>
    </form>
    <div className="waste-verification-history"><h4>Investigation history</h4>{events.length ? <ol>{[...events].reverse().map((item) => <li key={item.id}><b>{stageFrom(item)}</b><span>{item.actor_name || 'Administrator'} · {new Date(item.changed_at).toLocaleString()}</span><p>{item.note?.split('\n').slice(1).join(' ').replace(/^Findings: /, '') || 'Not provided'}</p></li>)}</ol> : <p>No waste verification stages have been recorded. Current stage: Suspected dumping.</p>}</div>
  </section>
}
