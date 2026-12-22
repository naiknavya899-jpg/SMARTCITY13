import { useEffect, useRef, useState } from 'react'
import StatusBadge from './StatusBadge'
import PriorityBadge from './PriorityBadge'
import MapView from './MapView'
import { api } from '../services/api'
import WaterLeakVerification from './WaterLeakVerification'
import { SecureMedia, SecureMediaLink } from './SecureMedia'
import './ComplaintCard.css'

function AdminActions({ complaint, onUpdate, onSelect }) {
  const [notes, setNotes] = useState(complaint.admin_notes || '')
  const [team, setTeam] = useState(complaint.assigned_team || '')
  const [reviewed, setReviewed] = useState(false)
  const [points, setPoints] = useState([])
  const imageRef = useRef(null)
  useEffect(() => { setNotes(complaint.admin_notes || ''); setTeam(complaint.assigned_team || '') }, [complaint.id, complaint.admin_notes, complaint.assigned_team])
  const markPoint = (event) => {
    const image = imageRef.current
    if (!image) return
    const box = event.currentTarget.getBoundingClientRect()
    setPoints((current) => [...current, [
      Math.round((event.clientX - box.left) / box.width * image.naturalWidth),
      Math.round((event.clientY - box.top) / box.height * image.naturalHeight),
    ]])
  }
  const saveOutline = () => {
    if (points.length < 3) return
    const width = Math.max(...points.map((p) => p[0])) - Math.min(...points.map((p) => p[0]))
    const height = Math.max(...points.map((p) => p[1])) - Math.min(...points.map((p) => p[1]))
    const entry = 'Pothole boundary marked in source-image pixels: ' + width + ' × ' + height + ' px. Points: ' + points.map((p) => p.join(',')).join('; ')
    onUpdate?.(complaint.id, { admin_notes: [notes, entry].filter(Boolean).join('\n') })
  }
  return (
    <div className="admin-review-tools" id="assignment">
      <button className="btn btn-outline" onClick={() => onSelect?.(complaint)}>Show issue on map</button>
      <label>Municipal team <input value={team} maxLength="120" onChange={(e) => setTeam(e.target.value)} placeholder="Team name" /></label>
      <button className="btn btn-outline" onClick={() => onUpdate?.(complaint.id, { assigned_team: team })}>Save team assignment</button>
      {complaint.category === 'pothole' && complaint.image_path && <div className="admin-pothole-annotation" id="pothole">
        <b>Pothole outline · source image pixels</b>
        <div className="admin-annotation-frame" onClick={markPoint}>
          <SecureMedia ref={imageRef} path={complaint.image_path} alt="Click around the pothole boundary" />
          <svg viewBox={'0 0 ' + (imageRef.current?.naturalWidth || 1) + ' ' + (imageRef.current?.naturalHeight || 1)} preserveAspectRatio="none"><polygon points={points.map((point) => point.join(',')).join(' ')} /></svg>
        </div>
        <small>Mark three or more points, then save. Physical dimensions require image scale calibration and are unavailable here.</small>
        <button className="btn btn-outline" onClick={() => setPoints([])}>Clear outline</button>
        <button className="btn btn-outline" disabled={points.length < 3} onClick={saveOutline}>Save pixel annotation</button>
      </div>}
      <label>Admin review note <textarea value={notes} maxLength="2000" rows="3" onChange={(e) => setNotes(e.target.value)} placeholder="Record decision or missing evidence" /></label>
      <label className="admin-review-confirm"><input type="checkbox" checked={reviewed} onChange={(e) => setReviewed(e.target.checked)} /> I reviewed the available evidence.</label>
      <div className="admin-review-buttons">
        {complaint.category === 'water_leakage' ? <small>Use the staged Water Leakage Verification workflow below to record physical checks and confirm this report.</small> : <button disabled={!reviewed || !notes.trim()} onClick={() => onUpdate?.(complaint.id, { verification_action: 'confirm_fault', status: 'confirmed_fault', event_note: notes.trim(), admin_notes: notes.trim() })}>Confirm issue</button>}
        <button disabled={!notes.trim()} onClick={() => onUpdate?.(complaint.id, { admin_notes: notes.trim() })}>Request more evidence</button>
        {complaint.category !== 'water_leakage' && <button disabled={!notes.trim()} onClick={() => onUpdate?.(complaint.id, { status: 'rejected', admin_notes: notes.trim() })}>Reject report</button>}
      </div>
      <small>Confirmation sets the report to In Progress. Evidence requests are saved as private admin notes and are not sent to citizens; assignments do not dispatch teams.</small>
    </div>
  )
}

function ComplaintEvidence({ complaint }) {
  const [photoAvailable, setPhotoAvailable] = useState(Boolean(complaint.image_path))
  const [videoAvailable, setVideoAvailable] = useState(Boolean(complaint.video_path))
  return (photoAvailable || videoAvailable || (!complaint.image_path && !complaint.video_path)) ? (
    <section className="complaint-evidence" aria-label="Complaint evidence">
      <h4>Submitted evidence</h4>
      {photoAvailable && <div><SecureMediaLink path={complaint.image_path}><SecureMedia path={complaint.image_path} alt={`Full evidence photo for complaint ${complaint.id}`} onError={() => setPhotoAvailable(false)} /></SecureMediaLink><p>Photo · {complaint.image_width && complaint.image_height ? `${complaint.image_width} × ${complaint.image_height} px` : 'resolution unavailable'}</p></div>}
      {videoAvailable && <div><SecureMedia path={complaint.video_path} as="video" controls playsInline preload="metadata" aria-label={`Evidence video for complaint ${complaint.id}`} onError={() => setVideoAvailable(false)} /><p>Video · {complaint.video_width && complaint.video_height ? `${complaint.video_width} × ${complaint.video_height} px` : 'resolution unavailable'}{complaint.video_duration_seconds ? ` · ${Math.floor(complaint.video_duration_seconds / 60)}:${String(Math.floor(complaint.video_duration_seconds % 60)).padStart(2, '0')}` : ''}</p></div>}
      {!photoAvailable && !videoAvailable && <p>Evidence is unavailable.</p>}
    </section>
  ) : <p className="complaint-evidence-unavailable">Evidence is unavailable.</p>
}

function PotholeAnalysisDetails({ complaint }) {
  const [reportError, setReportError] = useState('')
  const result = complaint.pothole_result
  if (!result) return null
  const totalPixelArea = result.total_area_px2 ?? (result.detections || []).reduce((sum, item) => sum + (Number(item.area_px2) || 0), 0)
  const totalCalibratedArea = result.total_area_cm2 ?? ((result.detections || []).every((item) => item.area_cm2 != null)
    ? (result.detections || []).reduce((sum, item) => sum + Number(item.area_cm2), 0) : null)
  const detectionUrl = complaint.pothole_detection_path || ''
  const downloadReport = async () => {
    setReportError('')
    try {
      const blob = await api.downloadPotholeReport(complaint.pothole_analysis_id)
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `pothole-issue-${complaint.id}-report.pdf`
      link.click()
      URL.revokeObjectURL(url)
    } catch (error) { setReportError(error.message || 'Could not download the pothole report.') }
  }
  return <section className="complaint-pothole-details" aria-label="Saved pothole AI analysis">
    <div className="complaint-pothole-heading"><div><h4>Pothole AI inspection</h4><p>{result.count} detected · Total area: {totalCalibratedArea != null ? `${totalCalibratedArea} cm²` : `${totalPixelArea} px²`} · {result.measurement_mode === 'calibrated' ? 'calibrated estimate' : 'pixel estimate only'}</p></div>{complaint.pothole_analysis_id && <button type="button" className="btn btn-outline" onClick={downloadReport}>Download PDF report</button>}</div>
    <div className="complaint-pothole-images">
      {complaint.image_path && <figure><SecureMedia path={complaint.image_path} alt="Original issue photo" /><figcaption>Original uploaded photo</figcaption></figure>}
      {detectionUrl && <figure><SecureMedia path={detectionUrl} alt="Original issue photo annotated with pothole detections" /><figcaption>AI detections on the same photo</figcaption></figure>}
    </div>
    {result.detections?.length > 0 ? <div className="complaint-pothole-table-wrap"><table className="complaint-pothole-table"><thead><tr><th>ID</th><th>Confidence</th><th>Area</th><th>Length × width</th><th>Bounding box</th><th>Severity basis</th><th>Depth</th></tr></thead><tbody>{result.detections.map((item) => <tr key={item.id}><td>{item.id}</td><td>{(item.confidence * 100).toFixed(1)}%</td><td>{item.area_cm2 != null ? `${item.area_cm2} cm² · ${item.area_px2} px²` : `${item.area_px2} px²`}</td><td>{item.length_cm != null ? `${item.length_cm} × ${item.width_cm} cm` : `${item.length_px} × ${item.width_px} px`}</td><td>{item.bbox_width_px ?? item.bbox?.[2] - item.bbox?.[0]} × {item.bbox_height_px ?? item.bbox?.[3] - item.bbox?.[1]} px</td><td>{item.severity}{item.severity_basis === 'pixel_area_px2' || !item.severity_basis ? ' · pixel estimate' : ' · calibrated'}</td><td>Not measurable from a single 2D photograph.</td></tr>)}</tbody></table></div> : <p>No potholes were detected in the uploaded photo.</p>}
    {result.location && <p>Inspection GPS: {Number(result.location.latitude).toFixed(6)}, {Number(result.location.longitude).toFixed(6)}</p>}
    {reportError && <p className="error-msg" role="alert">{reportError}</p>}
  </section>
}

export default function ComplaintCard({ complaint, admin = false, onUpdate, onSelect, initiallyOpen = false }) {
  const [detailsOpen, setDetailsOpen] = useState(initiallyOpen)
  const [earthEngineLayer, setEarthEngineLayer] = useState({ loading: false, available: false })
  useEffect(() => setDetailsOpen(initiallyOpen), [initiallyOpen])
  const formatCategory = (cat) => cat?.replace(/_/g, ' ') || 'other'
  const hasLocation = complaint.latitude != null && complaint.longitude != null
    && Number.isFinite(Number(complaint.latitude)) && Number.isFinite(Number(complaint.longitude))
    && Number(complaint.latitude) >= -90 && Number(complaint.latitude) <= 90
    && Number(complaint.longitude) >= -180 && Number(complaint.longitude) <= 180
  const coordinates = hasLocation ? `${Number(complaint.latitude)},${Number(complaint.longitude)}` : ''
  const isWaterLeak = complaint.category === 'water_leakage'

  useEffect(() => {
    if (!detailsOpen || !admin || !isWaterLeak || !hasLocation) {
      setEarthEngineLayer({ loading: false, available: false })
      return undefined
    }
    let active = true
    setEarthEngineLayer({ loading: true, available: false })
    api.getGeeOverlay(Number(complaint.latitude), Number(complaint.longitude))
      .then((result) => { if (active) setEarthEngineLayer({ loading: false, ...result }) })
      .catch((error) => {
        if (active) setEarthEngineLayer({ loading: false, available: false, message: error.message })
      })
    return () => { active = false }
  }, [detailsOpen, admin, isWaterLeak, hasLocation, complaint.latitude, complaint.longitude])

  return (
    <div className="card complaint-item" id={`complaint-${complaint.id}`}>
      {complaint.image_path && (
        <SecureMedia path={complaint.image_path} alt={complaint.title} onError={(event) => { event.currentTarget.hidden = true }} />
      )}
      <div style={{ flex: 1 }}>
        <h3 style={{ marginBottom: '0.25rem' }}>{complaint.title}</h3>
        <div className="complaint-meta">
          <StatusBadge status={complaint.status} />
          <PriorityBadge priority={complaint.priority} />
          <span>Category: {formatCategory(complaint.category)}</span>
          <span>Dept: {complaint.department}</span>
          <span>Submitted: {new Date(complaint.created_at).toLocaleString()}</span>
        </div>

        <button
          type="button"
          className="complaint-expand-button"
          aria-expanded={detailsOpen}
          aria-controls={`complaint-details-${complaint.id}`}
          onClick={() => setDetailsOpen((open) => !open)}
        >
          {detailsOpen ? 'Hide problem details' : 'View problem details'}
          <span aria-hidden="true">{detailsOpen ? '−' : '+'}</span>
        </button>

        {detailsOpen && <div id={`complaint-details-${complaint.id}`} className="complaint-expanded-details">
          <p className="complaint-description">{complaint.description || 'No description provided.'}</p>
          <ComplaintEvidence complaint={complaint} />
          <PotholeAnalysisDetails complaint={complaint} />
          <div className="complaint-meta complaint-meta-extra">
            {complaint.ai_confidence != null && <span>Rule-based suggestion score · not AI confidence: {(complaint.ai_confidence * 100).toFixed(0)}%</span>}
            <span>Last updated: {new Date(complaint.updated_at || complaint.created_at).toLocaleString()}</span>
          </div>
          <div style={{ marginTop: '0.5rem', color: 'var(--muted)' }}>
            <p>Complaint #{complaint.id} Â· {formatCategory(complaint.category)} Â· {complaint.status.replace(/_/g, ' ')}</p>
            {complaint.address && <p>Address: {complaint.address}</p>}
            {hasLocation ? (
              <>
                <p>Coordinates: {Number(complaint.latitude).toFixed(6)}, {Number(complaint.longitude).toFixed(6)}</p>
                {detailsOpen && (
                  <>
                    <MapView
                      center={[Number(complaint.latitude), Number(complaint.longitude)]}
                      zoom={isWaterLeak && earthEngineLayer.available ? earthEngineLayer.satellite_max_zoom : 15}
                      maxZoom={earthEngineLayer.available ? earthEngineLayer.satellite_max_zoom : 19}
                      satelliteMaxZoom={earthEngineLayer.available ? earthEngineLayer.satellite_max_zoom : 14}
                      satelliteTileUrl={isWaterLeak && earthEngineLayer.available ? earthEngineLayer.tile_url : ''}
                      waterTileUrl={isWaterLeak && earthEngineLayer.available ? earthEngineLayer.water_tile_url : ''}
                      height="280px"
                      markers={[{
                        id: `complaint-${complaint.id}`,
                        lat: Number(complaint.latitude),
                        lng: Number(complaint.longitude),
                        popup: `Complaint #${complaint.id} Â· ${formatCategory(complaint.category)} Â· ${complaint.status.replace(/_/g, ' ')}`,
                      }]}
                    />
                    <a href={`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(coordinates)}`} target="_blank" rel="noreferrer">
                      View on Map
                    </a>
                    {admin && isWaterLeak && <p className="complaint-earth-engine-status" role="status">
                      {earthEngineLayer.loading
                        ? 'Loading Earth Engine satellite imagery at this report location…'
                        : earthEngineLayer.available
                          ? `Earth Engine satellite imagery · ${earthEngineLayer.start_date} to ${earthEngineLayer.end_date}. Cyan shows possible surface water (${earthEngineLayer.water_resolution_m} m pixels); verify suspected leaks in the field.`
                          : `Earth Engine imagery unavailable. ${earthEngineLayer.message || 'Showing the standard map.'}`}
                    </p>}
                  </>
                )}
              </>
            ) : <p>Location not available</p>}
          </div>

        {admin && (
          <div style={{ marginTop: '1rem', display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
            <select
              value={complaint.status}
              onChange={(e) => onUpdate?.(complaint.id, { status: e.target.value })}
            >
              <option value="pending">Pending</option>
              <option value="in_progress">In Progress</option>
              <option value="resolved">Resolved</option>
              {complaint.status === 'rejected' && <option value="rejected" disabled>Rejected (existing record)</option>}
            </select>
            <select
              value={complaint.priority}
              onChange={(e) => onUpdate?.(complaint.id, { priority: e.target.value })}
            >
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </select>
          </div>
        )}

        {admin && <AdminActions complaint={complaint} onUpdate={onUpdate} onSelect={onSelect} />}
        {admin && isWaterLeak && <WaterLeakVerification complaint={complaint} satellite={earthEngineLayer} />}

        {complaint.status_history?.length > 0 && (
          <details className="complaint-history">
            <summary>Status history</summary>
            <ul>
              {complaint.pothole_result && <li><span>Pothole AI inspection · {complaint.pothole_result.count} detection(s) · {new Date(complaint.pothole_result.created_at).toLocaleString()}</span></li>}
              {complaint.status_history.map((h) => (
                <li key={h.id}>
                  <StatusBadge status={h.status} /> — {new Date(h.changed_at).toLocaleString()}{admin && h.note ? ' · ' + h.note : ''}
                </li>
              ))}
            </ul>
          </details>
        )}
        </div>}
      </div>
    </div>
  )
}





